"""Tarefas de fundo: disparo de sincronização/reindex/health-check, polling de
progresso e cancelamento cooperativo. Substitui /sync/{id}/progresso,
/reindexar/progresso e /sync/cancelar do buscador."""
from datetime import date, datetime, time, timedelta
from typing import Literal
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from pydantic import BaseModel, Field, StrictInt
from sqlalchemy import Text, cast, func, or_, select, text
from sqlalchemy.orm import Session

from ...core import auditoria, recuperacao_sync, tarefas
from ...core.modelos import Empresa, Tarefa, Usuario
from ..deps import empresa_autorizada, get_db, ip_de, usuario_atual

router = APIRouter(tags=["tarefas"])


def _escopo_tarefas(consulta, usuario: Usuario):
    if usuario.empresa_id is None:
        return consulta
    eid = usuario.empresa_id
    return consulta.where(or_(
        Tarefa.parametros.contains({"empresa_id": eid}),
        Tarefa.parametros.contains({"empresa_ids": [eid]}),
        Tarefa.resultado.contains({"empresa_id": eid}),
        Tarefa.resultado.contains({"empresas": [{"empresa_id": eid}]}),
    ))


def _autorizar_tarefa(db: Session, tarefa: Tarefa, usuario: Usuario, *, cancelar=False):
    if usuario.empresa_id is None:
        return
    visivel = db.scalar(_escopo_tarefas(select(Tarefa.id).where(Tarefa.id == tarefa.id), usuario))
    if visivel is None:
        raise HTTPException(403, "Tarefa fora do seu escopo")
    parametros = tarefa.parametros or {}
    propria = parametros.get("empresa_id") == usuario.empresa_id or (
        parametros.get("empresa_ids") == [usuario.empresa_id])
    if cancelar and not propria:
        raise HTTPException(403, "A interrupção desta tarefa envolve outras empresas")


def _serializar_visivel(tarefa: Tarefa, usuario: Usuario) -> dict:
    saida = tarefas.serializar(tarefa)
    if usuario.empresa_id is None or (tarefa.parametros or {}).get("empresa_id") == usuario.empresa_id:
        return saida
    resultado = dict(tarefa.resultado or {})
    empresas = resultado.get("empresas")
    if isinstance(empresas, list):
        empresas = [r for r in empresas if isinstance(r, dict) and r.get("empresa_id") == usuario.empresa_id]
        resultado = {"empresas": empresas, "total_novas": sum(r.get("novas", 0) or 0 for r in empresas),
                     "falhas": sum(r.get("sucesso") is False for r in empresas),
                     "aguardando": sum(bool(r.get("aguardando")) for r in empresas)}
    saida["resultado"] = resultado
    saida["parametros"] = {"empresa_ids": [usuario.empresa_id]}
    saida["progresso"] = {"fase": "Processamento da empresa na carteira.", "total_empresas": 1}
    saida["erro"] = None
    saida["resumo"] = tarefas.resumo_resultado(tarefa.status, resultado, progresso=saida["progresso"])
    return saida


def _criar(db: Session, request: Request, u: Usuario, tipo: str, parametros: dict | None) -> dict:
    try:
        t = tarefas.criar(db, tipo, parametros, criado_por=u.id)
    except tarefas.TarefaEmAndamento as e:
        raise HTTPException(status.HTTP_409_CONFLICT,
                            f"Já existe {e.tarefa.tipo} #{e.tarefa.id} em andamento — aguarde concluir "
                            f"ou cancele em /api/tarefas/{e.tarefa.id}/cancelar") from e
    auditoria.registrar(db, f"tarefa_{tipo}", usuario_id=u.id, entidade="tarefa", entidade_id=t.id,
                        empresa_id=(parametros or {}).get("empresa_id"), depois=parametros, ip=ip_de(request))
    return {"iniciado": True, "tarefa_id": t.id, "progresso": f"/api/tarefas/{t.id}"}


@router.post("/sync", status_code=status.HTTP_202_ACCEPTED)
def sync_carteira(request: Request, db: Session = Depends(get_db), u: Usuario = Depends(usuario_atual)):
    """Sincroniza todas as empresas com sincronização ativa (em segundo plano)."""
    if u.empresa_id is not None:
        return _criar(db, request, u, "sync_empresa", {"empresa_id": u.empresa_id})
    return _criar(db, request, u, "sync_carteira", {})


@router.post("/sync/{empresa_id}", status_code=status.HTTP_202_ACCEPTED)
def sync_empresa(empresa_id: int, request: Request, db: Session = Depends(get_db),
                 u: Usuario = Depends(usuario_atual)):
    e = db.get(Empresa, empresa_id)
    if e is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Empresa não encontrada")
    empresa_autorizada(u, e.id)
    return _criar(db, request, u, "sync_empresa", {"empresa_id": e.id})


@router.post("/reindexar", status_code=status.HTTP_202_ACCEPTED)
def reindexar(request: Request, db: Session = Depends(get_db), u: Usuario = Depends(usuario_atual)):
    """Reconstrói o índice a partir dos XMLs do storage (sem tocar o ADN)."""
    if u.empresa_id is not None:
        raise HTTPException(403, "Reconstrução da carteira restrita à equipe interna")
    return _criar(db, request, u, "reindex", {})


@router.post("/doctor", status_code=status.HTTP_202_ACCEPTED)
def doctor(request: Request, empresa_id: int | None = None, db: Session = Depends(get_db),
           u: Usuario = Depends(usuario_atual)):
    """Health-check (certificado, titularidade, handshake mTLS com o ADN)."""
    if empresa_id is not None:
        empresa_autorizada(u, empresa_id)
    elif u.empresa_id is not None:
        empresa_id = u.empresa_id
    return _criar(db, request, u, "doctor", {"empresa_id": empresa_id} if empresa_id else {})


@router.get("/tarefas")
def listar(ativas: bool = False, tipo: str | None = None, limite: int = Query(20, ge=1, le=200),
           offset: int = Query(0, ge=0), com_total: bool = False,
           q: str = Query("", max_length=200),
           status_execucao: Literal["pendente", "executando", "concluida", "erro", "cancelada"] | None = None,
           resultado_sync: Literal["com_falhas"] | None = None,
           criado_de: date | None = None, criado_ate: date | None = None, resumido: bool = False,
           db: Session = Depends(get_db), u: Usuario = Depends(usuario_atual)):
    if criado_de and criado_ate and criado_de > criado_ate:
        raise HTTPException(422, "A data inicial deve ser anterior ou igual à final.")
    consulta = _escopo_tarefas(select(Tarefa), u).order_by(Tarefa.id.desc())
    if ativas:
        consulta = consulta.where(Tarefa.status.in_(tarefas.ATIVAS))
    if tipo:
        consulta = consulta.where(Tarefa.tipo == tipo)
    if status_execucao:
        consulta = consulta.where(Tarefa.status == status_execucao)
    if resultado_sync:
        consulta = consulta.where(Tarefa.tipo.in_(["sync_empresa", "sync_carteira", "sync_selecao"]),
                                  Tarefa.status.not_in([*tarefas.ATIVAS, "cancelada"]), text("""
            ((tarefas.tipo = 'sync_empresa' AND
              (:escopo_tarefa = '' OR tarefas.parametros->>'empresa_id' = :escopo_tarefa) AND
              (tarefas.status = 'erro' OR coalesce(tarefas.erro, '') <> '' OR
               coalesce(tarefas.resultado->'sucesso', tarefas.resultado->'ok') = 'false'::jsonb)
              AND coalesce(nullif(tarefas.erro, ''), tarefas.resultado->>'erro', '') <> 'Cancelado pelo usuário'
              AND coalesce(tarefas.resultado->'cancelado', 'false'::jsonb) <> 'true'::jsonb)
             OR (tarefas.tipo IN ('sync_carteira', 'sync_selecao') AND EXISTS (
               SELECT 1 FROM jsonb_array_elements(CASE WHEN jsonb_typeof(tarefas.resultado->'empresas') = 'array'
                  THEN tarefas.resultado->'empresas' ELSE '[]'::jsonb END) r
               WHERE coalesce(r->'sucesso', r->'ok') = 'false'::jsonb
                 AND (:escopo_tarefa = '' OR r->>'empresa_id' = :escopo_tarefa)
                 AND coalesce(r->>'erro', '') <> 'Cancelado pelo usuário'
                 AND coalesce(r->'cancelado', 'false'::jsonb) <> 'true'::jsonb)))
        """).bindparams(escopo_tarefa=str(u.empresa_id) if u.empresa_id is not None else ""))
    zona = ZoneInfo("America/Sao_Paulo")
    if criado_de:
        consulta = consulta.where(Tarefa.criado_em >= datetime.combine(criado_de, time.min, zona))
    if criado_ate:
        if criado_ate == date.max:
            consulta = consulta.where(Tarefa.criado_em <= datetime.combine(criado_ate, time.max, zona))
        else:
            consulta = consulta.where(Tarefa.criado_em < datetime.combine(criado_ate + timedelta(days=1), time.min, zona))
    termo = q.strip()
    numero = termo.removeprefix("#")
    if u.empresa_id is not None and termo:
        if not (numero.isascii() and numero.isdigit() and len(numero) <= 10):
            raise HTTPException(422, "Para localizar uma tarefa no portal, informe o número dela.")
        consulta = consulta.where(Tarefa.id == int(numero))
    elif termo.startswith("#") and numero.isascii() and numero.isdigit() and len(numero) <= 10:
        consulta = consulta.where(Tarefa.id == int(numero))
    elif termo:
        campos = [Tarefa.erro, cast(Tarefa.progresso, Text), cast(Tarefa.resultado, Text)]
        condicoes = [func.lower(campo).contains(termo.lower(), autoescape=True) for campo in campos]
        if termo.isascii() and termo.isdigit() and len(termo) <= 10:
            condicoes.append(Tarefa.id == int(termo))
        consulta = consulta.where(or_(*condicoes))
    total = db.scalar(select(func.count()).select_from(consulta.order_by(None).subquery())) if com_total else None
    itens = [_serializar_visivel(t, u) for t in db.scalars(consulta.limit(limite).offset(offset))]
    if resumido:
        for item in itens:
            for campo in ("resultado", "progresso", "parametros", "worker_id", "erro"):
                item.pop(campo, None)
    if com_total:
        return {"total": total, "limite": limite, "offset": offset, "itens": itens}
    return itens


@router.get("/tarefas/{tarefa_id}")
def obter(tarefa_id: int, db: Session = Depends(get_db), u: Usuario = Depends(usuario_atual)):
    t = db.get(Tarefa, tarefa_id)
    if t is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Tarefa não encontrada")
    _autorizar_tarefa(db, t, u)
    saida = _serializar_visivel(t, u)
    if t.tipo in {"sync_empresa", "sync_carteira", "sync_selecao"} and t.status not in tarefas.ATIVAS:
        saida["recuperacao"] = recuperacao_sync.plano(db, t, u.empresa_id)
    return saida


class RepetirSync(BaseModel):
    empresa_ids: list[StrictInt] = Field(min_length=1, max_length=500)


@router.post("/tarefas/{tarefa_id}/repetir", status_code=status.HTTP_202_ACCEPTED)
def repetir(tarefa_id: int, dados: RepetirSync, request: Request, db: Session = Depends(get_db),
            u: Usuario = Depends(usuario_atual)):
    t = db.scalar(select(Tarefa).where(Tarefa.id == tarefa_id).with_for_update())
    if t is None:
        raise HTTPException(404, "Tarefa não encontrada")
    _autorizar_tarefa(db, t, u)
    ids = sorted(set(dados.empresa_ids))
    for eid in ids:
        empresa_autorizada(u, eid)
    plano = recuperacao_sync.plano(db, t, u.empresa_id)
    selecionadas = [r for r in plano["empresas"] if r["empresa_id"] in ids]
    familias_restantes = {str(r["empresa_id"]): r["documentos_repetir"]
                          for r in selecionadas if "documentos_repetir" in r}
    elegiveis = {r["empresa_id"] for r in plano["empresas"] if r["elegivel"]}
    anteriores = db.scalars(select(Tarefa).where(
        Tarefa.parametros["origem_tarefa_id"].as_integer() == t.id).order_by(Tarefa.id.desc()))
    for anterior in anteriores:
        if sorted(anterior.parametros.get("empresa_ids", [])) == ids:
            if familias_restantes and set(ids) <= elegiveis and (
                anterior.parametros.get("familias_por_empresa") != familias_restantes
            ):
                continue
            return {"iniciado": True, "tarefa_id": anterior.id, "progresso": f"/api/tarefas/{anterior.id}", "existente": True}
    if not set(ids) <= elegiveis:
        raise HTTPException(409, "A seleção contém empresas sem falha elegível ou com cadastro pendente. Atualize o resultado e revise a seleção.")
    parametros = {"empresa_ids": ids, "origem_tarefa_id": t.id}
    if any("documentos_repetir" in r for r in selecionadas):
        from ...core.documentos_controlados import tipos_controlados

        parametros["familias_por_empresa"] = {
            str(r["empresa_id"]): r.get("documentos_repetir", tipos_controlados(db, r["empresa_id"]))
            for r in selecionadas
        }
    try:
        nova = tarefas.criar(db, "sync_selecao", parametros, criado_por=u.id, commit=False)
    except tarefas.TarefaEmAndamento as e:
        raise HTTPException(409, f"A tarefa #{e.tarefa.id} está em andamento. Aguarde concluir ou cancele antes de repetir.") from e
    auditoria.registrar(db, "tarefa_repetir_sync", usuario_id=u.id, entidade="tarefa", entidade_id=nova.id,
                        empresa_id=u.empresa_id, depois=parametros, quantidade=len(ids), ip=ip_de(request), commit=False)
    db.commit()
    return {"iniciado": True, "tarefa_id": nova.id, "progresso": f"/api/tarefas/{nova.id}"}


@router.post("/tarefas/{tarefa_id}/cancelar")
def cancelar(tarefa_id: int, request: Request, db: Session = Depends(get_db),
             u: Usuario = Depends(usuario_atual)):
    t = db.get(Tarefa, tarefa_id)
    if t is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Tarefa não encontrada")
    _autorizar_tarefa(db, t, u, cancelar=True)
    if t.status not in tarefas.ATIVAS:
        raise HTTPException(status.HTTP_409_CONFLICT, f"Tarefa já {t.status}")
    if t.status == "pendente":
        tarefas.concluir(db, t, cancelada=True, fase="Cancelada antes de iniciar")
    else:
        tarefas.solicitar_cancelamento(db, t)
    auditoria.registrar(db, "tarefa_cancelar", usuario_id=u.id, entidade="tarefa", entidade_id=t.id,
                        ip=ip_de(request))
    return {"ok": True, "mensagem": "Cancelamento solicitado — para no próximo lote", **_serializar_visivel(t, u)}
