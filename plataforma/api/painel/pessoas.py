"""Cadastro de pessoas da empresa emitente (tomadores, intermediários,
destinatários, fornecedores): listar, sugerir para os seletores da emissão,
criar, editar, desativar/reativar e importar do histórico."""
from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from pydantic import Field, field_validator
from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ...core import auditoria
from ...core.modelos import PAPEIS_PESSOA, Empresa, Pessoa, Usuario
from ...emissor import pessoas as pessoas_mod
from ...emissor.payload import Tomador
from ..deps import empresa_autorizada, exige_papel, get_db, ip_de, usuario_atual
from .tarefas import _criar as _criar_tarefa

router = APIRouter(prefix="/pessoas", tags=["pessoas"])

CAMPOS_EDITAVEIS = ("nome", "nome_fantasia", "inscricao_municipal", "email", "telefone", "observacoes",
                    *pessoas_mod.CAMPOS_ENDERECO, *PAPEIS_PESSOA)


class PessoaIn(Tomador):
    """Mesmas regras de identificação e endereço do payload da emissão, mais os
    papéis e campos só do cadastro. Quem só tem `cNaoNIF` não é cadastrável."""
    nome_fantasia: str | None = Field(default=None, max_length=300)
    observacoes: str | None = Field(default=None, max_length=2000)
    tomador: bool = False
    intermediario: bool = False
    destinatario: bool = False
    fornecedor: bool = False

    @field_validator("motivo_sem_nif")
    @classmethod
    def _sem_nif(cls, v):
        if v is not None:
            raise ValueError("o cadastro exige CPF/CNPJ ou NIF; pessoa sem NIF é informada só na nota")
        return v


def _obter(db: Session, pessoa_id: int, u: Usuario) -> Pessoa:
    p = db.get(Pessoa, pessoa_id)
    if p is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Pessoa não encontrada")
    empresa_autorizada(u, p.empresa_id)
    return p


def _empresa(db: Session, empresa_id: int, u: Usuario) -> Empresa:
    e = db.get(Empresa, empresa_id)
    if e is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Empresa não encontrada")
    empresa_autorizada(u, e.id)
    return e


def _filtro_texto(q: str):
    termo = q.strip()
    digitos = "".join(ch for ch in termo if ch.isdigit())
    cond = [Pessoa.nome.ilike(f"%{termo}%"), Pessoa.nome_fantasia.ilike(f"%{termo}%"),
            Pessoa.nif.ilike(f"%{termo}%")]
    if digitos:
        cond.append(Pessoa.documento.like(f"{digitos}%"))
    return or_(*cond)


def _aplicar(p: Pessoa, dados: PessoaIn) -> None:
    p.documento = dados.documento
    p.nif = dados.nif
    p.chave = pessoas_mod.chave_de(dados.documento, dados.nif)
    for k in ("nome", "nome_fantasia", "inscricao_municipal", "email", "telefone", "observacoes", *PAPEIS_PESSOA):
        setattr(p, k, getattr(dados, k))
    for k in pessoas_mod.CAMPOS_ENDERECO:
        setattr(p, k, getattr(dados.endereco, k) if dados.endereco is not None else None)


def _chave_livre(db: Session, empresa_id: int, chave: str, exceto: int | None = None) -> None:
    q = select(Pessoa.id).where(Pessoa.empresa_id == empresa_id, Pessoa.chave == chave)
    if exceto is not None:
        q = q.where(Pessoa.id != exceto)
    if db.scalar(q):
        raise HTTPException(status.HTTP_409_CONFLICT, "Já existe uma pessoa com esse CPF/CNPJ/NIF nesta empresa")


@router.get("")
def listar(empresa_id: int = Query(...), q: str = Query("", max_length=120), papel: str | None = None,
           ativo: bool | None = True, incluir_inativos: bool = False,
           limite: int = Query(50, ge=1, le=500), offset: int = Query(0, ge=0),
           com_total: bool = False, db: Session = Depends(get_db), u: Usuario = Depends(usuario_atual)):
    _empresa(db, empresa_id, u)
    sel = select(Pessoa).where(Pessoa.empresa_id == empresa_id)
    if ativo is not None and not incluir_inativos:
        sel = sel.where(Pessoa.ativo == ativo)
    if papel:
        if papel not in PAPEIS_PESSOA:
            raise HTTPException(422, f"papel deve ser um de {PAPEIS_PESSOA}")
        sel = sel.where(getattr(Pessoa, papel).is_(True))
    if q.strip():
        sel = sel.where(_filtro_texto(q))
    total = db.scalar(select(func.count()).select_from(sel.subquery())) if com_total else None
    sel = sel.order_by(func.lower(Pessoa.nome), Pessoa.id).limit(limite).offset(offset)
    itens = [pessoas_mod.serializar(p) for p in db.scalars(sel)]
    if com_total:
        return {"total": total or 0, "limite": limite, "offset": offset, "itens": itens}
    return itens


@router.get("/sugestoes")
def sugestoes(empresa_id: int = Query(...), q: str = Query("", max_length=120), papel: str | None = None,
              limite: int = Query(8, ge=1, le=30), db: Session = Depends(get_db),
              u: Usuario = Depends(usuario_atual)):
    """Para os seletores da emissão: só ativos; o papel pedido vem primeiro, mas
    não exclui (um tomador conhecido pode ser escolhido como destinatário)."""
    _empresa(db, empresa_id, u)
    sel = select(Pessoa).where(Pessoa.empresa_id == empresa_id, Pessoa.ativo.is_(True))
    if q.strip():
        sel = sel.where(_filtro_texto(q))
    if papel in PAPEIS_PESSOA:
        sel = sel.order_by(getattr(Pessoa, papel).desc(), func.lower(Pessoa.nome))
    else:
        sel = sel.order_by(func.lower(Pessoa.nome))
    return [pessoas_mod.resumo(p) for p in db.scalars(sel.limit(limite))]


@router.post("/importar", status_code=status.HTTP_202_ACCEPTED)
def importar(request: Request, empresa_id: int | None = None, db: Session = Depends(get_db),
             u: Usuario = Depends(exige_papel("admin", "operador"))):
    """Povoa o cadastro a partir dos pedidos de emissão e das notas indexadas (tarefa no worker)."""
    if empresa_id is not None:
        _empresa(db, empresa_id, u)
    elif u.empresa_id is not None:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Informe a sua empresa")
    return _criar_tarefa(db, request, u, "importar_pessoas", {"empresa_id": empresa_id} if empresa_id else {})


@router.get("/{pessoa_id}")
def obter(pessoa_id: int, db: Session = Depends(get_db), u: Usuario = Depends(usuario_atual)):
    return pessoas_mod.serializar(_obter(db, pessoa_id, u))


@router.post("", status_code=status.HTTP_201_CREATED)
def criar(dados: PessoaIn, request: Request, empresa_id: int = Query(...), db: Session = Depends(get_db),
          u: Usuario = Depends(exige_papel("admin", "operador"))):
    e = _empresa(db, empresa_id, u)
    chave = pessoas_mod.chave_de(dados.documento, dados.nif)
    _chave_livre(db, e.id, chave)
    p = Pessoa(empresa_id=e.id, chave=chave, nome=dados.nome, origem="manual")
    _aplicar(p, dados)
    db.add(p)
    try:
        with db.begin_nested():
            db.flush()
    except IntegrityError:
        raise HTTPException(status.HTTP_409_CONFLICT, "Já existe uma pessoa com esse CPF/CNPJ/NIF nesta empresa") from None
    auditoria.registrar(db, "pessoa.criar", usuario_id=u.id, empresa_id=e.id, entidade="pessoa", entidade_id=p.id,
                        depois={"chave": p.chave, "nome": p.nome, "papeis": p.papeis}, ip=ip_de(request))
    return pessoas_mod.serializar(p)


@router.put("/{pessoa_id}")
def editar(pessoa_id: int, dados: PessoaIn, request: Request, db: Session = Depends(get_db),
           u: Usuario = Depends(exige_papel("admin", "operador"))):
    p = _obter(db, pessoa_id, u)
    antes = {k: getattr(p, k) for k in ("chave", "nome", *PAPEIS_PESSOA)}
    chave = pessoas_mod.chave_de(dados.documento, dados.nif)
    _chave_livre(db, p.empresa_id, chave, exceto=p.id)
    _aplicar(p, dados)
    try:
        with db.begin_nested():
            db.flush()
    except IntegrityError:
        raise HTTPException(status.HTTP_409_CONFLICT, "Já existe uma pessoa com esse CPF/CNPJ/NIF nesta empresa") from None
    auditoria.registrar(db, "pessoa.editar", usuario_id=u.id, empresa_id=p.empresa_id, entidade="pessoa",
                        entidade_id=p.id, antes=antes, depois={k: getattr(p, k) for k in antes}, ip=ip_de(request))
    return pessoas_mod.serializar(p)


@router.delete("/{pessoa_id}")
def desativar(pessoa_id: int, request: Request, db: Session = Depends(get_db),
              u: Usuario = Depends(exige_papel("admin", "operador"))):
    """Desativa (some dos seletores); nunca apaga — o histórico de notas aponta para ela."""
    p = _obter(db, pessoa_id, u)
    p.ativo = False
    db.flush()
    auditoria.registrar(db, "pessoa.desativar", usuario_id=u.id, empresa_id=p.empresa_id, entidade="pessoa",
                        entidade_id=p.id, ip=ip_de(request))
    return {"ok": True, "ativo": False}


@router.post("/{pessoa_id}/reativar")
def reativar(pessoa_id: int, request: Request, db: Session = Depends(get_db),
             u: Usuario = Depends(exige_papel("admin", "operador"))):
    p = _obter(db, pessoa_id, u)
    p.ativo = True
    db.flush()
    auditoria.registrar(db, "pessoa.reativar", usuario_id=u.id, empresa_id=p.empresa_id, entidade="pessoa",
                        entidade_id=p.id, ip=ip_de(request))
    return {"ok": True, "ativo": True}
