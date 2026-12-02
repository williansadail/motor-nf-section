"""Coletor NSU — sincronização por empresa com o ADN (RF05–RF09).

Fluxo por empresa:
  1. valida pré-condições (sincronização ativa, e-CNPJ A1 válido)
  2. abre sessão mTLS com o certificado lido do cofre (memfd, nunca em disco)
  3. avança o cursor NSU em lotes de até 50 documentos
  4. cada documento passa por `ciclo_vida.processar_documento` (nota ou evento)
  5. registra LogSync; falha de uma empresa NUNCA interrompe as demais (RNF03)

Progresso e cancelamento cooperativo via `core.tarefas` (tarefa opcional —
o coletor também roda sem tarefa, por script).
"""
from collections.abc import Callable
from datetime import UTC, date, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..core import cofre, tarefas
from ..core.config import get_settings
from ..core.documentos_controlados import tipos_controlados
from ..core.logging import get_logger
from ..core.modelos import Empresa, LogSync, Nfse, NsuCursor, Tarefa
from ..fiscal.adn_client import AdnError, cliente_adn
from . import ciclo_vida

log = get_logger("coletor")

# (pfx, senha, cnpj_consulta) -> context manager que devolve um AdnClient
FabricaAdn = Callable[[bytes, str, str | None], object]


def _fabrica_padrao(pfx: bytes, senha: str, cnpj_consulta: str | None):
    return cliente_adn(pfx, senha, ambiente="producao", cnpj_consulta=cnpj_consulta)


def _agora() -> datetime:
    return datetime.now(UTC)


def sincronizar_empresa(db: Session, empresa: Empresa, tarefa: Tarefa | None = None, *,
                        fabrica_adn: FabricaAdn | None = None) -> LogSync:
    fabrica = fabrica_adn or _fabrica_padrao
    reg = LogSync(empresa_id=empresa.id, tarefa_id=tarefa.id if tarefa else None)
    db.add(reg)
    db.commit()
    log_id = reg.id
    tarefas.atualizar(db, tarefa, empresa=empresa.razao_social, fase="Validando pré-condições…")

    novas = ignoradas = eventos = lote_n = 0
    cancelado = False
    try:
        if "nfse" not in tipos_controlados(db, empresa.id):
            raise RuntimeError("NFS-e não habilitada nos documentos controlados deste emitente")
        cert = empresa.certificado
        if not empresa.ativo:
            raise RuntimeError("Empresa inativa no cadastro")
        if not empresa.sincronizacao_ativa:
            raise RuntimeError("Sincronização inativa para esta empresa")
        if cert is None:
            raise RuntimeError("Empresa sem e-CNPJ A1 no cofre — onboarding pendente")
        if cert.validade < date.today():
            empresa.sincronizacao_ativa = False
            db.commit()
            raise RuntimeError(f"Certificado vencido em {cert.validade} — sincronização pausada")

        tarefas.atualizar(db, tarefa, fase="Lendo certificado do cofre…")
        pfx, senha = cofre.ler_certificado(cert.vault_ref)
        # O ADN exige o destinatário explícito também com certificado próprio.
        cnpj_consulta = empresa.cnpj
        tarefas.atualizar(db, tarefa, fase="Conectando ao Ambiente de Dados Nacional (mTLS)…",
                          detalhe="modo procuração" if empresa.modo_acesso == "procuracao_escritorio"
                          else "certificado da empresa")

        cursor = db.scalar(select(NsuCursor).where(NsuCursor.empresa_id == empresa.id))
        if cursor is None:
            cursor = NsuCursor(empresa_id=empresa.id, ultimo_nsu=0)
            db.add(cursor)
            db.flush()
        ja_indexadas = db.scalar(select(Nfse.id).where(Nfse.empresa_id == empresa.id).limit(1))
        tarefas.atualizar(db, tarefa, detalhe=("duplicatas serão reconhecidas e ignoradas"
                                               if ja_indexadas else "primeira sincronização"))

        with fabrica(pfx, senha, cnpj_consulta) as adn:
            while True:
                if tarefas.cancelamento_solicitado(db, tarefa):
                    cancelado = True
                    break
                lote_n += 1
                tarefas.atualizar(db, tarefa, fase=f"Baixando lote {lote_n} do ADN…",
                                  detalhe=f"a partir do NSU {cursor.ultimo_nsu}", lotes=lote_n,
                                  nsu_atual=cursor.ultimo_nsu)
                docs = adn.distribuir_dfe(cursor.ultimo_nsu)
                if not docs:
                    tarefas.atualizar(db, tarefa, fase="Fim da fila do ADN — nada mais a baixar.")
                    break
                tarefas.atualizar(db, tarefa, fase=f"Processando lote {lote_n} ({len(docs)} documento(s))…")
                for i, doc in enumerate(docs, 1):
                    try:
                        tipo, _obj, novo = ciclo_vida.processar_documento(
                            db, empresa, doc["xml"], origem="dfe", nsu=doc["nsu"])
                    except (ciclo_vida.DocumentoInvalido, ValueError) as e:
                        log.warning("coletor.documento_invalido", empresa_id=empresa.id,
                                    nsu=doc["nsu"], erro=str(e)[:200])
                        tipo, novo = "invalido", False
                    if tipo == "evento":
                        eventos += 1
                    elif tipo == "nota":
                        novas += 1 if novo else 0
                        ignoradas += 0 if novo else 1
                    cursor.ultimo_nsu = max(cursor.ultimo_nsu, doc["nsu"])
                    if i % 10 == 0 or i == len(docs):
                        tarefas.atualizar(db, tarefa, detalhe=f"documento {i}/{len(docs)} · NSU {doc['nsu']}",
                                          nsu_atual=cursor.ultimo_nsu, notas_novas=novas,
                                          ignoradas=ignoradas, eventos=eventos)
                cursor.atualizado_em = _agora()
                db.commit()

        reg = db.get(LogSync, log_id)
        reg.notas_novas, reg.eventos, reg.sucesso = novas, eventos, not cancelado
        if cancelado:
            reg.erro = "Cancelado pelo usuário"
            tarefas.atualizar(db, tarefa, fase=f"Interrompido: {novas} nota(s) nova(s) até aqui — a próxima "
                                               f"sincronização retoma do NSU {cursor.ultimo_nsu}.")
        else:
            tarefas.atualizar(db, tarefa, fase=f"Concluído: {novas} nota(s) nova(s), {eventos} evento(s)"
                                               + (f", {ignoradas} já indexada(s)" if ignoradas else "") + ".")
    except (AdnError, RuntimeError, cofre.CertificadoInvalido, Exception) as e:  # noqa: BLE001
        db.rollback()
        log.warning("coletor.falha", empresa_id=empresa.id, erro=str(e)[:300])
        reg = db.get(LogSync, log_id)
        reg.sucesso, reg.erro, reg.notas_novas, reg.eventos = False, str(e)[:1000], novas, eventos
        tarefas.atualizar(db, tarefa, fase="Falhou", erro=str(e)[:500])
    finally:
        reg = db.get(LogSync, log_id)
        reg.fim = _agora()
        db.commit()
    return reg


def sincronizar_carteira(db: Session, tarefa: Tarefa | None = None, *,
                         fabrica_adn: FabricaAdn | None = None, empresa_ids: list[int] | None = None) -> list[dict]:
    """Percorre todas as empresas com sincronização ativa. Falha isolada não
    derruba o lote; cancelamento encerra após a empresa corrente."""
    consulta = select(Empresa).where(Empresa.ativo, Empresa.sincronizacao_ativa)
    if empresa_ids is not None:
        # Uma seleção vazia nunca pode virar uma sincronização da carteira toda.
        consulta = select(Empresa).where(Empresa.id.in_(empresa_ids))
    empresas = list(db.scalars(consulta.order_by(Empresa.razao_social)))
    ausentes = set(empresa_ids or []) - {e.id for e in empresas}
    total = len(empresas) + len(ausentes)
    tarefas.atualizar(db, tarefa, total_empresas=total, fase=f"{total} empresa(s) na fila…")
    resultados: list[dict] = [{"empresa_id": eid, "empresa": f"Empresa #{eid}", "sucesso": False,
                              "novas": 0, "eventos": 0, "erro": "Empresa não encontrada no cadastro"}
                             for eid in sorted(ausentes)]
    for i, e in enumerate(empresas, 1):
        if tarefas.cancelamento_solicitado(db, tarefa):
            break
        tarefas.atualizar(db, tarefa, indice=i, empresa_atual=e.razao_social,
                          fase=f"Sincronizando {i}/{len(empresas)}: {e.razao_social}")
        reg = sincronizar_empresa(db, e, tarefa, fabrica_adn=fabrica_adn)
        resultados.append({"empresa_id": e.id, "empresa": e.razao_social, "cnpj": e.cnpj,
                           "sucesso": reg.sucesso, "novas": reg.notas_novas, "eventos": reg.eventos,
                           "erro": reg.erro})
        tarefas.atualizar(db, tarefa, total_novas=sum(r["novas"] or 0 for r in resultados),
                          falhas=sum(1 for r in resultados if not r["sucesso"]))
    return resultados


def certificados_a_vencer(db: Session, dias: int | None = None) -> list:
    """RF04: certificados vencendo em até `dias` dias (padrão: NFSE_ALERTA_CERT_DIAS)."""
    from ..core.modelos import Certificado

    dias = dias if dias is not None else get_settings().alerta_cert_dias
    hoje = date.today()
    return [c for c in db.scalars(select(Certificado)) if 0 <= (c.validade - hoje).days <= dias]
