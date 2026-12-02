"""Jobs de eventos: a cada 5 s processa a fila de pedidos de cancelamento e de
cancelamento por substituição, e a cada 60 s reconcilia os que ficaram sem
desfecho, perguntando ao SEFIN se o evento já existe para (chave, tipo)."""
from apscheduler.schedulers.blocking import BlockingScheduler

from plataforma.core.logging import get_logger
from plataforma.emissor import eventos

log = get_logger("worker.eventos")


def registrar(scheduler: BlockingScheduler) -> None:
    from ..loop import WORKER_ID

    scheduler.add_job(lambda: eventos.executar_pendentes(WORKER_ID), "interval", seconds=5,
                      id="fila_eventos", max_instances=1, coalesce=True)
    scheduler.add_job(eventos.reconciliar_pendentes, "interval", seconds=60,
                      id="reconciliacao_eventos", max_instances=1, coalesce=True)
