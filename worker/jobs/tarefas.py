"""Executor de `tarefas`: a cada 5 s reivindica a pendente mais antiga
(SKIP LOCKED) e a executa. `max_instances=1` garante uma tarefa por vez por
worker — sincronização e reindex nunca disputam o cursor/índice num mesmo
processo; entre réplicas, o lock de linha resolve."""
from apscheduler.schedulers.blocking import BlockingScheduler
from sqlalchemy import select

from plataforma.buscador import reindex
from plataforma.core import tarefas
from plataforma.core.db import get_sessionmaker
from plataforma.core.logging import get_logger
from plataforma.core.modelos import Empresa, Tarefa
from plataforma.documentos import orquestrador

log = get_logger("worker.tarefas")


def _executar(db, t: Tarefa) -> dict:
    p = t.parametros or {}
    if t.tipo == "sync_empresa":
        e = db.get(Empresa, int(p["empresa_id"]))
        if e is None:
            raise RuntimeError(f"Empresa {p['empresa_id']} não existe")
        return orquestrador.sincronizar_empresa(db, e, t)
    if t.tipo in {"sync_carteira", "sync_selecao"}:
        # Tipo próprio: um worker antigo rejeita a tarefa sem consultar o ADN,
        # em vez de ignorar a seleção e sincronizar a carteira completa.
        if (t.tipo == "sync_selecao" or "empresa_ids" in p) and (
            not isinstance(p.get("empresa_ids"), list) or not p["empresa_ids"]
            or any(type(eid) is not int or eid <= 0 for eid in p["empresa_ids"])
        ):
            raise RuntimeError("Seleção de empresas inválida; nenhuma consulta foi iniciada")
        familias_por_empresa = p.get("familias_por_empresa")
        if familias_por_empresa is not None and (
            not isinstance(familias_por_empresa, dict)
            or any(not isinstance(k, str) or not k.isascii() or not k.isdigit()
                   for k in familias_por_empresa)
        ):
            raise RuntimeError("Seleção de documentos inválida; nenhuma consulta foi iniciada")
        res = orquestrador.sincronizar_carteira(db, t, empresa_ids=p.get("empresa_ids"),
                                               familias_por_empresa=familias_por_empresa)
        return {"empresas": res, "total_novas": sum(r["novas"] or 0 for r in res),
                "total_resumos": sum(r.get("resumos", 0) for r in res),
                "aguardando": sum(bool(r.get("aguardando")) for r in res),
                "pendencias": any(r.get("pendencias") for r in res),
                "falhas": sum(1 for r in res if not r["sucesso"] and not r.get("cancelado"))}
    if t.tipo == "reindex":
        return reindex.reindexar(db, t)
    if t.tipo == "importar_pessoas":
        from plataforma.emissor import pessoas

        return pessoas.importar_historico(db, t, empresa_id=int(p["empresa_id"]) if p.get("empresa_id") else None)
    if t.tipo == "doctor":
        from scripts.doctor import checar_empresa

        ids = [int(p["empresa_id"])] if p.get("empresa_id") else [
            e.id for e in db.scalars(select(Empresa).where(Empresa.ativo))]
        rel = []
        for i, eid in enumerate(ids, 1):
            e = db.get(Empresa, eid)
            tarefas.atualizar(db, t, fase=f"Health-check {i}/{len(ids)}: {e.razao_social}")
            rel.append(checar_empresa(db, e))
            db.commit()
        return {"empresas": rel, "ok": all(r.get("ok") for r in rel)}
    raise RuntimeError(f"tipo de tarefa não suportado: {t.tipo}")


def executar_pendentes(worker_id: str, maximo: int = 1, sessao=None) -> int:
    """Executa até `maximo` tarefas pendentes. Devolve quantas executou.
    `sessao` (testes): usa a sessão dada em vez de abrir/fechar a própria."""
    n = 0
    while n < maximo:
        db = sessao or get_sessionmaker()()
        try:
            t = tarefas.reivindicar(db, worker_id)
            if t is None:
                return n
            n += 1
            log.info("tarefa.inicio", id=t.id, tipo=t.tipo, parametros=t.parametros)
            try:
                resultado = _executar(db, t)
                cancelada = bool(resultado.get("cancelado")) or tarefas.cancelamento_solicitado(db, t)
                fase = resultado.get("fase") if isinstance(resultado, dict) else None
                tarefas.concluir(db, t, resultado=resultado, cancelada=cancelada, fase=fase)
                log.info("tarefa.fim", id=t.id, status=t.status)
            except Exception as e:  # noqa: BLE001
                db.rollback()
                t = db.get(Tarefa, t.id)
                log.exception("tarefa.erro", id=t.id, tipo=t.tipo)
                tarefas.concluir(db, t, erro=str(e)[:1000], fase="Falhou")
        finally:
            if sessao is None:
                db.close()
    return n


def registrar(scheduler: BlockingScheduler) -> None:
    from ..loop import WORKER_ID

    scheduler.add_job(executar_pendentes, "interval", seconds=5, args=[WORKER_ID],
                      id="tarefas", max_instances=1, coalesce=True)
