"""Rascunhos privados de preenchimento, separados da fila fiscal."""
import json
from datetime import UTC, datetime
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, ConfigDict, Field, JsonValue, field_validator
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session, defer

from ...core import auditoria
from ...core.modelos import Empresa, RascunhoEmissao, SolicitacaoEmissao, Usuario
from ...emissor import fila
from ...emissor.payload import PedidoEmissao
from ..deps import empresa_autorizada, exige_papel, get_db, ip_de, usuario_atual

router = APIRouter(prefix="/rascunhos-emissao", tags=["rascunhos de emissão"])
CAMPOS = {
    "p": dict, "comEndereco": bool, "tomadorOnde": str, "comIntermediario": bool,
    "interm": dict, "intermOnde": str, "intermComEndereco": bool, "destOnde": str,
    "destComEndereco": bool, "servicoId": str, "comExt": dict, "exig": dict,
    "bmAtivo": str, "bm": dict, "reemb": list, "comObra": bool, "obraModo": str,
    "obra": dict, "deducaoModo": str, "docs": list, "subst": (dict, type(None)),
    "ibscbs": (dict, type(None)),
}


class DadosRascunho(BaseModel):
    model_config = ConfigDict(extra="forbid")
    empresa_id: int = Field(gt=0)
    titulo: str = Field(min_length=1, max_length=100)
    formato: Literal[1] = 1
    conteudo: dict[str, JsonValue]

    @field_validator("titulo", mode="before")
    @classmethod
    def limpar_titulo(cls, valor):
        return valor.strip() if isinstance(valor, str) else valor

    @field_validator("conteudo")
    @classmethod
    def validar_conteudo(cls, valor):
        if "p" not in valor or any(k not in CAMPOS or not isinstance(v, CAMPOS[k]) for k, v in valor.items()):
            raise ValueError("Formato de formulário inválido")
        def conferir(obj, profundidade=0):
            if profundidade > 16:
                raise ValueError("Formulário excede a profundidade permitida")
            if isinstance(obj, dict):
                if any(k in {"__proto__", "constructor", "prototype"} for k in obj):
                    raise ValueError("Campo de formulário não permitido")
                for item in obj.values():
                    conferir(item, profundidade+1)
            elif isinstance(obj, list):
                if len(obj) > 500:
                    raise ValueError("Uma lista do formulário excede 500 itens")
                for item in obj:
                    conferir(item, profundidade+1)
        conferir(valor)
        if len(json.dumps(valor, ensure_ascii=False, allow_nan=False).encode()) > 131072:
            raise ValueError("O rascunho excede 128 KB")
        return valor


class NovoRascunho(DadosRascunho):
    chave_cliente: UUID


class SalvarRascunho(DadosRascunho):
    revisao: int = Field(ge=1)


class Revisao(BaseModel):
    model_config = ConfigDict(extra="forbid")
    revisao: int = Field(ge=1)


class EncaminharRascunho(Revisao):
    pedido: PedidoEmissao


def _consulta(u: Usuario):
    q = select(RascunhoEmissao).where(RascunhoEmissao.usuario_id == u.id)
    if u.empresa_id is not None:
        q = q.where(RascunhoEmissao.empresa_id == u.empresa_id)
    return q


def _obter(db, u, ident, *, lock=False):
    q = _consulta(u).where(RascunhoEmissao.id == ident)
    r = db.scalar(q.with_for_update() if lock else q)
    if r is None:
        raise HTTPException(404, "Rascunho não encontrado")
    return r


def _serializar(r, empresa, completo=True):
    dado = {"id":r.id, "empresa_id":r.empresa_id, "empresa":empresa.razao_social,
            "titulo":r.titulo, "formato":r.formato, "revisao":r.revisao,
            "criado_em":r.criado_em, "atualizado_em":r.atualizado_em,
            "solicitacao_id":r.solicitacao_id,
            "estado":"encaminhado" if r.solicitacao_id else ("arquivado" if r.arquivado_em else "rascunho")}
    if completo:
        dado["conteudo"] = r.conteudo
    return dado


def _conferir_revisao(r, revisao, *, arquivado=False):
    if r.solicitacao_id:
        raise HTTPException(409, f"Este rascunho já foi encaminhado na solicitação #{r.solicitacao_id}.")
    if r.revisao != revisao:
        raise HTTPException(409, "O rascunho mudou em outra aba. Seu preenchimento foi mantido; reabra a versão salva antes de sobrescrever.")
    if r.arquivado_em and not arquivado:
        raise HTTPException(409, "Rascunho arquivado. Restaure antes de continuar.")


def _auditar(db, request, u, r, acao):
    auditoria.registrar(db, f"rascunho.{acao}", usuario_id=u.id, empresa_id=r.empresa_id,
                        entidade="rascunho_emissao", entidade_id=r.id,
                        depois={"revisao":r.revisao,"solicitacao_id":r.solicitacao_id},
                        ip=ip_de(request), commit=False)


@router.get("")
def listar(empresa_id: int | None = None, q: str = Query("", max_length=100),
           estado: Literal["rascunho", "arquivado", "encaminhado"] = "rascunho",
           limite: int = Query(25, ge=1, le=100), offset: int = Query(0, ge=0),
           db: Session = Depends(get_db), u: Usuario = Depends(usuario_atual)):
    consulta = _consulta(u).options(defer(RascunhoEmissao.conteudo)).join(Empresa).order_by(RascunhoEmissao.atualizado_em.desc(), RascunhoEmissao.id.desc())
    if empresa_id is not None:
        empresa_autorizada(u, empresa_id)
        consulta = consulta.where(RascunhoEmissao.empresa_id == empresa_id)
    if estado == "encaminhado":
        consulta = consulta.where(RascunhoEmissao.solicitacao_id.is_not(None))
    else:
        consulta = consulta.where(RascunhoEmissao.solicitacao_id.is_(None),
                                  RascunhoEmissao.arquivado_em.is_(None) if estado == "rascunho" else RascunhoEmissao.arquivado_em.is_not(None))
    if q.strip():
        consulta = consulta.where(func.lower(RascunhoEmissao.titulo).contains(q.strip().lower(), autoescape=True))
    total = db.scalar(select(func.count()).select_from(consulta.order_by(None).subquery()))
    rows = db.execute(consulta.add_columns(Empresa).limit(limite).offset(offset))
    return {"total":total, "limite":limite, "offset":offset, "itens":[_serializar(r,e,False) for r,e in rows]}


@router.post("", status_code=201)
def criar(dados: NovoRascunho, request: Request, db: Session = Depends(get_db), u: Usuario = Depends(usuario_atual)):
    empresa_autorizada(u, dados.empresa_id)
    e = db.get(Empresa, dados.empresa_id)
    if e is None:
        raise HTTPException(404, "Emitente não encontrado")
    # Chave por sessão de edição: resposta perdida não cria outro rascunho.
    db.execute(text("SELECT pg_advisory_xact_lock(:usuario, 62401)"), {"usuario":u.id})
    r = db.scalar(_consulta(u).where(RascunhoEmissao.chave_cliente == dados.chave_cliente))
    if r:
        if r.empresa_id != dados.empresa_id:
            raise HTTPException(409, "A chave de criação já pertence a outro emitente.")
        return _serializar(r, e)
    r = RascunhoEmissao(usuario_id=u.id, empresa_id=e.id, chave_cliente=dados.chave_cliente,
                         titulo=dados.titulo, conteudo=dados.conteudo, formato=dados.formato)
    db.add(r)
    db.flush()
    _auditar(db, request, u, r, "salvar")
    db.commit()
    return _serializar(r,e)


@router.get("/{ident}")
def obter(ident: int, db: Session = Depends(get_db), u: Usuario = Depends(usuario_atual)):
    r = _obter(db,u,ident)
    return _serializar(r,db.get(Empresa,r.empresa_id))


@router.put("/{ident}")
def salvar(ident: int, dados: SalvarRascunho, request: Request, db: Session = Depends(get_db), u: Usuario = Depends(usuario_atual)):
    r = _obter(db,u,ident,lock=True)
    _conferir_revisao(r,dados.revisao)
    if r.empresa_id != dados.empresa_id:
        raise HTTPException(409, "O emitente do rascunho não pode ser alterado. Salve um novo rascunho para o outro emitente.")
    r.titulo, r.conteudo, r.revisao = dados.titulo, dados.conteudo, r.revisao+1
    _auditar(db, request, u, r, "salvar")
    db.commit()
    return _serializar(r,db.get(Empresa,r.empresa_id))


@router.post("/{ident}/arquivar")
def arquivar(ident: int, dados: Revisao, request: Request, db: Session = Depends(get_db), u: Usuario = Depends(usuario_atual)):
    r = _obter(db,u,ident,lock=True)
    _conferir_revisao(r,dados.revisao,arquivado=True)
    r.arquivado_em, r.revisao = datetime.now(UTC), r.revisao+1
    _auditar(db, request, u, r, "arquivar")
    db.commit()
    return _serializar(r,db.get(Empresa,r.empresa_id))


@router.post("/{ident}/restaurar")
def restaurar(ident: int, dados: Revisao, request: Request, db: Session = Depends(get_db), u: Usuario = Depends(usuario_atual)):
    r = _obter(db,u,ident,lock=True)
    _conferir_revisao(r,dados.revisao,arquivado=True)
    r.arquivado_em, r.revisao = None, r.revisao+1
    _auditar(db, request, u, r, "restaurar")
    db.commit()
    return _serializar(r,db.get(Empresa,r.empresa_id))


@router.post("/{ident}/emitir", status_code=202)
def encaminhar(ident: int, dados: EncaminharRascunho, request: Request, db: Session = Depends(get_db),
               u: Usuario = Depends(exige_papel("admin", "operador"))):
    r = _obter(db,u,ident,lock=True)
    if r.solicitacao_id:
        return fila.serializar(db.get(SolicitacaoEmissao,r.solicitacao_id),None)
    _conferir_revisao(r,dados.revisao)
    pedido = dados.pedido.model_copy(update={"idempotency_key":f"rascunho:{r.chave_cliente}"})
    try:
        sol = fila.enfileirar(db,db.get(Empresa,r.empresa_id),pedido,usuario_id=u.id)
    except fila.EmissaoRecusada as ex:
        raise HTTPException(422,str(ex)) from ex
    r.solicitacao_id, r.revisao = sol.id, r.revisao+1
    _auditar(db, request, u, r, "encaminhar")
    db.commit()
    return fila.serializar(sol,None)
