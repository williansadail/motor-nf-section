"""Processo `worker`: um BlockingScheduler com todos os jobs de fundo e um
heartbeat em banco (worker_heartbeat) que o dashboard e o healthcheck do
Docker consultam. Pode haver mais de uma réplica — todo trabalho é
reivindicado por lock de linha (SKIP LOCKED), nunca por estado em memória."""
import logging
import os
import signal
import socket
from datetime import UTC, datetime, timedelta

from apscheduler.schedulers.blocking import BlockingScheduler
from sqlalchemy import delete
from sqlalchemy.dialects.postgresql import insert

from plataforma.core.config import get_settings
from plataforma.core.db import session_scope
from plataforma.core.logging import configurar, get_logger
from plataforma.core.modelos import WorkerHeartbeat

WORKER_ID = f"{socket.gethostname()}:{os.getpid()}"
HEARTBEAT_SEGUNDOS = 20
log = get_logger("worker")


def heartbeat(scheduler: BlockingScheduler) -> None:
    jobs = [j.id for j in scheduler.get_jobs()]
    with session_scope() as db:
        stmt = insert(WorkerHeartbeat).values(
            worker_id=WORKER_ID, visto_em=datetime.now(UTC),
            versao=get_settings().versao_aplicativo, jobs_ativos={"jobs": jobs})
        db.execute(stmt.on_conflict_do_update(
            index_elements=[WorkerHeartbeat.worker_id],
            set_={"visto_em": stmt.excluded.visto_em, "versao": stmt.excluded.versao,
                  "jobs_ativos": stmt.excluded.jobs_ativos}))
        # containers antigos (rebuild/redeploy) deixam heartbeats órfãos — limpa os de > 1 dia
        db.execute(delete(WorkerHeartbeat).where(
            WorkerHeartbeat.visto_em < datetime.now(UTC) - timedelta(days=1)))


def registrar_jobs(scheduler: BlockingScheduler) -> None:
    """Cada fase acrescenta seus jobs aqui (fila_emissao, sincronizacao,
    reconciliacao, monitor_eventos, eventos_orfaos, outbox, reaper, tarefas)."""
    scheduler.add_job(heartbeat, "interval", seconds=HEARTBEAT_SEGUNDOS, args=[scheduler],
                      id="heartbeat", max_instances=1, coalesce=True)
    try:
        from . import jobs
        jobs.registrar_todos(scheduler)
    except ImportError:
        log.info("worker.sem_jobs_adicionais")


def main() -> None:
    s = get_settings()
    configurar(s.log_nivel)
    logging.getLogger("apscheduler").setLevel(logging.WARNING)   # "Running job…" a cada 5 s é ruído
    s.master_key_bytes()
    s.criar_diretorios()
    scheduler = BlockingScheduler(timezone="America/Sao_Paulo",
                                  job_defaults={"misfire_grace_time": 30})
    registrar_jobs(scheduler)
    heartbeat(scheduler)
    log.info("worker.iniciado", worker_id=WORKER_ID, jobs=[j.id for j in scheduler.get_jobs()])

    def _parar(*_):
        log.info("worker.encerrando", worker_id=WORKER_ID)
        scheduler.shutdown(wait=False)

    for sig in (signal.SIGINT, signal.SIGTERM):
        signal.signal(sig, _parar)
    scheduler.start()


if __name__ == "__main__":
    main()
