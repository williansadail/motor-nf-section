"""Sincronização automática da carteira conforme `configuracoes.agendamento`
(modo desativado | intervalo | horarios). Relê a configuração a cada 60 s —
a troca no painel vale sem reiniciar. Quando é hora, apenas ENFILEIRA uma
tarefa `sync_carteira` (o executor de tarefas faz o resto); se já houver
sync/reindex ativa, pula."""
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

from apscheduler.schedulers.blocking import BlockingScheduler

from plataforma.core import configuracoes, tarefas
from plataforma.core.db import session_scope
from plataforma.core.logging import get_logger

log = get_logger("worker.sincronizacao")
FUSO = ZoneInfo("America/Sao_Paulo")


def esta_na_hora(cfg: dict, ultima: datetime | None, agora: datetime) -> bool:
    modo = cfg.get("modo", "intervalo")
    if modo == "desativado":
        return False
    if modo == "intervalo":
        minutos = max(5, int(cfg.get("intervalo_minutos", 60)))
        return ultima is None or agora - ultima >= timedelta(minutes=minutos)
    if modo == "horarios":
        local = agora.astimezone(FUSO)
        for h in cfg.get("horarios") or []:
            try:
                hh, mm = str(h).strip().split(":")
                alvo = local.replace(hour=int(hh), minute=int(mm), second=0, microsecond=0)
            except (ValueError, AttributeError):
                continue
            # passou do horário hoje e ainda não rodou depois dele
            if local >= alvo and (ultima is None or ultima.astimezone(FUSO) < alvo):
                return True
    return False


def verificar() -> None:
    agora = datetime.now(UTC)
    with session_scope() as db:
        cfg = configuracoes.ler(db, "agendamento") or {}
        estado = configuracoes.ler(db, "sync_auto_estado") or {}
        ultima = datetime.fromisoformat(estado["ultima_execucao"]) if estado.get("ultima_execucao") else None
        if not esta_na_hora(cfg, ultima, agora):
            return
        try:
            t = tarefas.criar(db, "sync_carteira", {"origem": "agendamento"}, commit=False)
        except tarefas.TarefaEmAndamento:
            log.info("sync_auto.pulada_por_tarefa_ativa")
            return
        configuracoes.gravar(db, "sync_auto_estado", {"ultima_execucao": agora.isoformat(),
                                                      "tarefa_id": t.id}, commit=False)
        log.info("sync_auto.enfileirada", tarefa_id=t.id, modo=cfg.get("modo"))


def registrar(scheduler: BlockingScheduler) -> None:
    scheduler.add_job(verificar, "interval", seconds=60, id="sync_auto", max_instances=1, coalesce=True)
