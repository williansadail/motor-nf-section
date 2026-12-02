"""Indicadores locais: nenhuma consulta fiscal é disparada pelo dashboard."""
from datetime import UTC, datetime, time, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session, selectinload

from ...core.config import get_settings
from ...core.modelos import (
    CapturaFiscal,
    Certificado,
    CursorFiscal,
    Dfe,
    DfeEmpresa,
    Emissao,
    Empresa,
    EmpresaDocumentosControlados,
    EventoNfse,
    LogSync,
    Nfse,
    SolicitacaoEmissao,
    Usuario,
    WorkerHeartbeat,
)
from ...documentos.politica_nfe import serializar_controle
from ..deps import get_db, usuario_atual

router = APIRouter(tags=["dashboard"])
FUSO = ZoneInfo("America/Sao_Paulo")


@router.get("/status")
def status_geral(db: Session = Depends(get_db), u: Usuario = Depends(usuario_atual)):
    agora = datetime.now(UTC)
    hoje = agora.astimezone(FUSO).date()
    inicio_dia = datetime.combine(hoje, time.min, FUSO)
    inicio_mes = hoje.replace(day=1)
    proximo_mes = (inicio_mes + timedelta(days=32)).replace(day=1)
    s = get_settings()

    def escopo(consulta, coluna):
        return consulta if u.empresa_id is None else consulta.where(coluna == u.empresa_id)

    def contar(consulta):
        return db.scalar(select(func.count()).select_from(consulta.subquery())) or 0

    empresas = escopo(select(Empresa.id).where(Empresa.ativo), Empresa.id)
    empresas_total = contar(empresas)
    empresas_sync = contar(empresas.where(Empresa.sincronizacao_ativa))
    empresas_emitem = contar(empresas.where(Empresa.pode_emitir))
    emitem_producao = contar(empresas.where(
        Empresa.pode_emitir, Empresa.ambiente_emissao == "producao", ~Empresa.emissao_simulada))
    sem_certificado = contar(empresas.where(~select(Certificado.id).where(
        Certificado.empresa_id == Empresa.id).exists()))

    certificados = escopo(select(Certificado.id).join(Empresa).where(Empresa.ativo), Empresa.id)
    certs_vencer = contar(certificados.where(
        Certificado.validade.between(hoje, hoje + timedelta(days=s.alerta_cert_dias))))
    certs_vencidos = contar(certificados.where(Certificado.validade < hoje))
    notas = escopo(select(Nfse.id).where(Nfse.ambiente == "producao"), Nfse.empresa_id)
    notas_mes = select(Nfse).where(
        Nfse.ambiente == "producao", Nfse.data_emissao >= inicio_mes, Nfse.data_emissao < proximo_mes)
    notas_mes = escopo(notas_mes, Nfse.empresa_id).subquery()
    # O papel vem do documento da empresa, independentemente da origem da importação.
    emitidas = notas_mes.c.prestador_cnpj == Empresa.cnpj
    recebidas = notas_mes.c.tomador_doc == Empresa.cnpj
    autorizadas = notas_mes.c.situacao == "autorizada"
    mensal = db.execute(select(
        func.count().filter(autorizadas & emitidas).label("emitidas"),
        func.sum(notas_mes.c.valor_servico).filter(autorizadas & emitidas).label("valor_emitidas"),
        func.sum(notas_mes.c.valor_iss).filter(autorizadas & emitidas).label("iss_emitidas"),
        func.count().filter(autorizadas & recebidas).label("recebidas"),
        func.sum(notas_mes.c.valor_servico).filter(autorizadas & recebidas).label("valor_recebidas"),
        func.count().filter(notas_mes.c.situacao == "cancelada").label("canceladas"),
        func.count().filter(notas_mes.c.situacao == "substituida").label("substituidas"),
    ).select_from(notas_mes).join(Empresa, Empresa.id == notas_mes.c.empresa_id)).one()

    sincronizacoes = escopo(select(LogSync), LogSync.empresa_id).subquery()
    ultima_sync = db.scalar(select(func.max(sincronizacoes.c.fim)))
    ultima_sync_ok = db.scalar(select(func.max(sincronizacoes.c.fim)).where(sincronizacoes.c.sucesso))
    falhas_sync = contar(select(sincronizacoes.c.id).where(
        sincronizacoes.c.fim >= agora - timedelta(hours=24), ~sincronizacoes.c.sucesso))
    ultimas_ok = (select(LogSync.empresa_id, func.max(LogSync.fim).label("fim"))
                  .where(LogSync.sucesso).group_by(LogSync.empresa_id).subquery())
    configuracao_nfse = or_(
        ~select(EmpresaDocumentosControlados.empresa_id).where(
            EmpresaDocumentosControlados.empresa_id == Empresa.id).exists(),
        select(EmpresaDocumentosControlados.empresa_id).where(
            EmpresaDocumentosControlados.empresa_id == Empresa.id,
            EmpresaDocumentosControlados.tipos.contains(["nfse"])).exists())
    atrasadas = contar(empresas.outerjoin(ultimas_ok, ultimas_ok.c.empresa_id == Empresa.id).where(
        Empresa.sincronizacao_ativa, configuracao_nfse,
        or_(ultimas_ok.c.fim.is_(None), ultimas_ok.c.fim < agora - timedelta(hours=24))))
    eventos_pendentes = contar(escopo(select(EventoNfse.id).where(
        EventoNfse.status == "pendente", EventoNfse.data_recepcao < agora - timedelta(hours=24)),
        EventoNfse.empresa_id))

    solicitacoes = escopo(select(SolicitacaoEmissao), SolicitacaoEmissao.empresa_id).subquery()
    em_fila = solicitacoes.c.status.in_(("recebida", "na_fila", "processando"))
    fila = contar(select(solicitacoes.c.id).where(em_fila))
    mais_antiga = db.scalar(select(func.min(solicitacoes.c.criado_em)).where(em_fila))
    erros_fila = contar(select(solicitacoes.c.id).where(solicitacoes.c.status == "erro"))
    emissoes = escopo(select(Emissao).where(Emissao.ambiente == "producao"), Emissao.empresa_id).subquery()
    reconciliando = contar(select(emissoes.c.id).where(emissoes.c.status == "reconciliando"))
    autorizadas_hoje = contar(select(emissoes.c.id).where(
        emissoes.c.status == "autorizada", emissoes.c.atualizado_em >= inicio_dia,
        emissoes.c.atualizado_em <= agora))
    rejeitadas_7d = contar(select(emissoes.c.id).where(
        emissoes.c.status == "rejeitada", emissoes.c.atualizado_em >= agora - timedelta(days=7)))

    # Completude vem das capturas visíveis, nunca do cabeçalho compartilhado de Dfe.
    schema = func.lower(CapturaFiscal.schema)
    completo = or_(schema.startswith("procnfe_", autoescape=True),
                   schema.startswith("nfeproc_", autoescape=True))
    acervo = escopo(select(
        CapturaFiscal.dfe_id, func.bool_or(completo).label("completo"))
        .join(Dfe, Dfe.id == CapturaFiscal.dfe_id)
        .where(CapturaFiscal.status == "processada", CapturaFiscal.familia == "nfe",
               CapturaFiscal.ambiente == "producao", Dfe.ambiente == "producao",
               or_(completo, schema.startswith("resnfe_", autoescape=True)),
               select(DfeEmpresa.id).where(
                   DfeEmpresa.dfe_id == CapturaFiscal.dfe_id,
                   DfeEmpresa.empresa_id == CapturaFiscal.empresa_id).exists()),
        CapturaFiscal.empresa_id).group_by(CapturaFiscal.dfe_id).subquery()
    nfe_total, nfe_completas = db.execute(select(
        func.count(), func.count().filter(acervo.c.completo)).select_from(acervo)).one()
    quarentena = contar(escopo(select(CapturaFiscal.id).where(
        CapturaFiscal.familia == "nfe", CapturaFiscal.ambiente == "producao",
        CapturaFiscal.status == "quarentena"), CapturaFiscal.empresa_id))
    cursores = db.execute(escopo(select(CursorFiscal, Empresa).join(
        Empresa, Empresa.id == CursorFiscal.empresa_id).join(
        EmpresaDocumentosControlados, EmpresaDocumentosControlados.empresa_id == Empresa.id)
        .options(selectinload(Empresa.certificado)).where(
            Empresa.ativo, Empresa.sincronizacao_ativa,
            EmpresaDocumentosControlados.tipos.contains(["nfe"]),
            CursorFiscal.fonte == "sefaz_nfe", CursorFiscal.ambiente == "producao"), Empresa.id))
    controles = [serializar_controle(cursor, empresa) for cursor, empresa in cursores]

    hb = db.scalars(select(WorkerHeartbeat)).all()
    workers_vivos = [w.worker_id for w in hb if agora - w.visto_em < timedelta(seconds=90)]

    return {
        "referencia": {"atualizado_em": agora, "fuso": "America/Sao_Paulo",
                       "inicio_mes": inicio_mes, "fim_mes_exclusivo": proximo_mes,
                       "alerta_cert_dias": s.alerta_cert_dias},
        "empresas": {"total": empresas_total, "sincronizando": empresas_sync,
                     "emitem": empresas_emitem, "em_producao": emitem_producao,
                     "sem_certificado": sem_certificado},
        "mes": {"emitidas": mensal.emitidas, "valor_emitidas": str(mensal.valor_emitidas or Decimal("0.00")),
                "iss_emitidas": str(mensal.iss_emitidas or Decimal("0.00")),
                "recebidas": mensal.recebidas, "valor_recebidas": str(mensal.valor_recebidas or Decimal("0.00")),
                "canceladas": mensal.canceladas, "substituidas": mensal.substituidas},
        "buscador": {"notas_indexadas": contar(notas), "ultima_sync": ultima_sync,
                     "ultima_sync_sucesso": ultima_sync_ok, "falhas_24h": falhas_sync,
                     "empresas_desatualizadas_24h": atrasadas,
                     "eventos_pendentes_24h": eventos_pendentes,
                     "certificados_a_vencer": certs_vencer, "certificados_vencidos": certs_vencidos},
        "emissao": {"na_fila": fila, "mais_antiga_em": mais_antiga,
                    "espera_segundos": max(0, int((agora - mais_antiga).total_seconds())) if mais_antiga else None,
                    "erros": erros_fila, "reconciliando": reconciliando,
                    "autorizadas_hoje": autorizadas_hoje, "rejeitadas_7d": rejeitadas_7d},
        "nfe": {"total": nfe_total, "completas": nfe_completas,
                "somente_resumo": nfe_total - nfe_completas, "quarentena": quarentena,
                "em_espera": sum(c["estado"] == "aguardando" for c in controles),
                "em_revisao": sum(c["estado"] == "revisao" for c in controles)},
        "saude": {"worker_vivo": bool(workers_vivos),
                  "workers": workers_vivos if u.empresa_id is None else [],
                  "versao": s.versao_aplicativo},
    }
