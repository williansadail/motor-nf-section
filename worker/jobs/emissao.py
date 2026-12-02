"""Jobs de emissão: a cada 5 s processa a fila de solicitações (lease + SKIP
LOCKED, uma por vez por worker) e a cada 60 s reconcilia emissões paradas em
`enviando`/`reconciliando` perguntando ao SEFIN pelo Id da DPS."""
from apscheduler.schedulers.blocking import BlockingScheduler

from plataforma.core.logging import get_logger
from plataforma.emissor import fila

log = get_logger("worker.emissao")


def registrar(scheduler: BlockingScheduler) -> None:
    from ..loop import WORKER_ID

    scheduler.add_job(lambda: fila.executar_pendentes(WORKER_ID), "interval", seconds=5,
                      id="fila_emissao", max_instances=1, coalesce=True)
    scheduler.add_job(lambda: fila.reconciliar_pendentes(WORKER_ID), "interval", seconds=60,
                      id="reconciliacao", max_instances=1, coalesce=True)
