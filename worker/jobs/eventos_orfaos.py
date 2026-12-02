"""Eventos órfãos: eventos `pendente` há mais de 1 h cuja nota nunca chegou
pelo DFe. A cada 30 min tenta `GET /NFSe/{chave}` no ADN com o certificado da
empresa; 404 persistente por 7 dias → `ignorado` (a nota não é nossa ou não
existe). Usa o mesmo cliente do coletor (mTLS via memfd)."""
from datetime import UTC, datetime, timedelta

from apscheduler.schedulers.blocking import BlockingScheduler
from sqlalchemy import select

from plataforma.buscador import ciclo_vida
from plataforma.core import cofre
from plataforma.core.db import session_scope
from plataforma.core.logging import get_logger
from plataforma.core.modelos import Empresa, EventoNfse
from plataforma.fiscal import chave as chave_mod
from plataforma.fiscal.adn_client import AdnError, cliente_adn

log = get_logger("worker.eventos_orfaos")
IDADE_MINIMA = timedelta(hours=1)
DESISTIR_APOS = timedelta(days=7)


def _empresa_do_evento(db, ev: EventoNfse) -> Empresa | None:
    if ev.empresa_id:
        return db.get(Empresa, ev.empresa_id)
    doc = chave_mod.decompor(ev.chave_acesso).documento
    return db.scalar(select(Empresa).where(Empresa.cnpj == doc))


def processar(fabrica_adn=None) -> dict:
    fabrica = fabrica_adn or (lambda pfx, senha, cnpj: cliente_adn(pfx, senha, cnpj_consulta=cnpj))
    agora = datetime.now(UTC)
    stats = {"consultados": 0, "indexadas": 0, "ignorados": 0, "erros": 0}
    with session_scope() as db:
        pendentes = list(db.scalars(select(EventoNfse).where(
            EventoNfse.status == "pendente", EventoNfse.data_recepcao < agora - IDADE_MINIMA)
            .order_by(EventoNfse.id).limit(200)))
        por_empresa: dict[int | None, list[EventoNfse]] = {}
        for ev in pendentes:
            e = _empresa_do_evento(db, ev)
            por_empresa.setdefault(e.id if e else None, []).append(ev)
        for eid, evs in por_empresa.items():
            e = db.get(Empresa, eid) if eid else None
            if e is None or e.certificado is None:
                for ev in evs:
                    if agora - ev.data_recepcao > DESISTIR_APOS:
                        ev.status, ev.aplicado_em = "ignorado", agora
                        stats["ignorados"] += 1
                continue
            try:
                pfx, senha = cofre.ler_certificado(e.certificado.vault_ref)
                cnpj_consulta = e.cnpj if e.modo_acesso == "procuracao_escritorio" else None
                with fabrica(pfx, senha, cnpj_consulta) as adn:
                    for ev in evs:
                        stats["consultados"] += 1
                        try:
                            xml = adn.nfse_por_chave(ev.chave_acesso)
                        except AdnError as ex:
                            stats["erros"] += 1
                            log.warning("eventos_orfaos.consulta_falhou", chave=ev.chave_acesso, erro=str(ex)[:200])
                            continue
                        if xml:
                            ciclo_vida.indexar_nota(db, e, xml, origem="adn_chave")
                            stats["indexadas"] += 1
                        elif agora - ev.data_recepcao > DESISTIR_APOS:
                            ev.status, ev.aplicado_em = "ignorado", agora
                            stats["ignorados"] += 1
                db.commit()
            except Exception as ex:  # noqa: BLE001
                db.rollback()
                stats["erros"] += 1
                log.warning("eventos_orfaos.empresa_falhou", empresa_id=eid, erro=str(ex)[:200])
    if any(stats.values()):
        log.info("eventos_orfaos.ciclo", **stats)
    return stats


def registrar(scheduler: BlockingScheduler) -> None:
    scheduler.add_job(processar, "interval", minutes=30, id="eventos_orfaos", max_instances=1, coalesce=True)
