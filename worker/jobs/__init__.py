"""Jobs do processo `worker`. Cada módulo expõe `registrar(scheduler)`."""
from apscheduler.schedulers.blocking import BlockingScheduler

from . import emissao, eventos, eventos_orfaos, sincronizacao, tarefas


def registrar_todos(scheduler: BlockingScheduler) -> None:
    tarefas.registrar(scheduler)
    sincronizacao.registrar(scheduler)
    eventos_orfaos.registrar(scheduler)
    emissao.registrar(scheduler)
    eventos.registrar(scheduler)
