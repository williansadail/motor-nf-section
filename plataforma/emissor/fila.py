"""Fila de emissão — do pedido à NFS-e autorizada.

Canais só INSEREM em `solicitacoes_emissao` (`enfileirar`). O worker reivindica
por lease (`reivindicar`, FOR UPDATE SKIP LOCKED) e executa `processar`:

    numerar → montar DPS → validar XSD → assinar → gravar DPS → enviar ao SEFIN
      ├─ 201            → indexar a NFS-e devolvida (buscador) → `autorizada`
      ├─ 4xx com erros  → `rejeitada` (definitivo; número consumido)
      └─ rede/5xx       → `reconciliando`: NUNCA reenvia às cegas — `reconciliar`
                          pergunta ao SEFIN (GET /dps/{id}) se a DPS foi processada.

Regra de ouro: cada `Emissao` é UMA tentativa com UM número de DPS. O registro
é commitado como `enviando` ANTES do POST; se o processo cair no meio, a
reconciliação periódica resolve pelo Id da DPS. Modo simulado (`Empresa.
emissao_simulada`) para em "DPS assinada e gravada" sem transmitir.
"""
from collections.abc import Callable
from contextlib import AbstractContextManager
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

from sqlalchemy import and_, or_, select
from sqlalchemy.orm import Session

from ..buscador import ciclo_vida
from ..core import cofre, storage
from ..core.config import get_settings
from ..core.db import get_sessionmaker
from ..core.logging import get_logger
from ..core.modelos import Emissao, EmissaoLog, Empresa, SolicitacaoEmissao
from ..fiscal import assinatura, regras, validacao
from ..fiscal import dps as dps_mod
from ..fiscal import evento as evt_mod
from ..fiscal.sefin_client import (
    SefinClient,
    SefinIndisponivel,
    SefinRejeicao,
    cliente_sefin,
)
from . import numeracao, pessoas
from .payload import PedidoEmissao

log = get_logger("emissor.fila")
LEASE_SEGUNDOS = 300
# emissões paradas em `enviando` há mais que isto sem desfecho são reconciliadas
IDADE_RECONCILIACAO = timedelta(seconds=180)
ATIVAS = ("na_fila", "processando")

# (pfx, senha, ambiente) -> context manager que devolve um SefinClient
FabricaSefin = Callable[[bytes, str, str], AbstractContextManager[SefinClient]]


def _fabrica_padrao(pfx: bytes, senha: str, ambiente: str):
    return cliente_sefin(pfx, senha, ambiente=ambiente)


def _agora() -> datetime:
    return datetime.now(UTC)


class EmissaoRecusada(ValueError):
    """Guarda de cadastro: o pedido nem entra na fila."""


# ---------------------------------------------------------------------------
# guardas e montagem
# ---------------------------------------------------------------------------
def prestador_de(e: Empresa) -> dps_mod.Prestador:
    return dps_mod.Prestador(cnpj=e.cnpj, codigo_municipio=e.codigo_municipio or "",
                             regime=e.regime, regime_apuracao_sn=e.regime_apuracao_sn,
                             regime_especial=e.regime_especial or "0",
                             # E0120: IM só quando a empresa confirma que o município
                             # registra informações complementares no CNC NFS-e
                             inscricao_municipal=(e.inscricao_municipal or None) if e.informar_im else None,
                             telefone=e.telefone or None, email=e.email or None)


def ambiente_de(e: Empresa) -> str:
    return "simulado" if e.emissao_simulada else e.ambiente_emissao


def _problemas_substituicao(db: Session | None, e: Empresa, pedido: PedidoEmissao) -> list[str]:
    """A substituição só se completa com DOIS documentos: a nota nova e o evento
    105102 que anula a antiga apontando para ela. O evento é validado **aqui**,
    antes de emitir — descobrir depois que a original não aceita mais evento
    deixaria as duas notas válidas ao mesmo tempo, que é o estado a evitar."""
    if pedido.substituicao is None:
        return []
    if db is None:                      # prévia sem sessão: a checagem vem no enfileiramento
        return []
    from . import eventos as fila_eventos

    original = ciclo_vida.nota_por_chave(db, pedido.substituicao.chave_substituida)
    if original is None:
        return ["a NFS-e substituída não está indexada; sincronize a empresa antes de substituir"]
    try:
        fila_eventos.validar(db, e, original, evt_mod.CANCELAMENTO_POR_SUBSTITUICAO)
        evt_mod.validar_motivo(evt_mod.CANCELAMENTO_POR_SUBSTITUICAO,
                               pedido.substituicao.motivo, pedido.substituicao.descricao_motivo)
    except (fila_eventos.EventoRecusado, evt_mod.EventoInvalido) as ex:
        return [f"substituição: {ex}"]
    return _problemas_substituicao_simples(e, pedido, original)


def _problemas_substituicao_simples(e: Empresa, pedido: PedidoEmissao, original) -> list[str]:
    """E0061: para MEI e ME/EPP do Simples, a substituta não pode mudar o tomador
    (se a original o identificou), a competência nem o valor do serviço."""
    if dps_mod.OP_SIMP_NAC.get((e.regime or "").lower(), "1") not in ("2", "3"):
        return []
    mudou = []
    doc_original = "".join(ch for ch in (original.tomador_doc or "") if ch.isdigit())
    doc_novo = pedido.tomador.documento if pedido.tomador is not None else None
    if doc_original and doc_original != (doc_novo or ""):
        mudou.append("o tomador")
    competencia = pedido.competencia or date.today()
    if original.data_competencia and competencia != original.data_competencia:
        mudou.append(f"a competência (original {original.data_competencia:%d/%m/%Y})")
    if original.valor_servico is not None and pedido.valores.valor_servico != original.valor_servico:
        mudou.append(f"o valor do serviço (original R$ {original.valor_servico:.2f})")
    if not mudou:
        return []
    return ["substituição (E0061): optante do Simples Nacional não pode alterar " + ", ".join(mudou)
            + " na nota substituta; corrija o pedido ou cancele e emita outra nota"]


def validar_empresa(e: Empresa, pedido: PedidoEmissao, db: Session | None = None) -> None:
    problemas = []
    if not e.ativo:
        problemas.append("empresa desativada")
    if not e.pode_emitir:
        problemas.append("emissão desabilitada para a empresa")
    if not e.codigo_municipio or len(e.codigo_municipio) != 7:
        problemas.append("código IBGE do município ausente")
    cert = e.certificado
    if not e.emissao_simulada:
        if cert is None or cert.uso != "consulta_e_emissao":
            problemas.append("certificado do próprio prestador ausente no cofre")
        elif cert.validade < date.today():
            problemas.append(f"certificado vencido em {cert.validade.isoformat()}")
    codigos = {s.codigo_tributacao_nacional for s in e.servicos}
    if not codigos:
        problemas.append("nenhum serviço autorizado cadastrado (cTribNac)")
    elif pedido.servico.codigo_tributacao_nacional not in codigos:
        problemas.append(f"serviço {pedido.servico.codigo_tributacao_nacional} não está entre os "
                         f"autorizados da empresa")
    problemas += _problemas_substituicao(db, e, pedido)
    # regras de negócio do ANEXO I que viram rejeição no SEFIN (só as bloqueantes)
    problemas += [str(o) for o in regras.bloqueantes(regras.validar(pedido, prestador_de(e)))]
    if problemas:
        raise EmissaoRecusada("; ".join(problemas))


def avisos(e: Empresa, pedido: PedidoEmissao) -> list[str]:
    """Ocorrências não bloqueantes do ANEXO I (para a prévia)."""
    return [str(o) for o in regras.avisos(regras.validar(pedido, prestador_de(e)))]


def previa(e: Empresa, pedido: PedidoEmissao, db: Session) -> tuple[bytes, str]:
    """DPS montada e validada no XSD com o PRÓXIMO número, sem reservá-lo nem
    assinar — para o operador conferir antes de emitir (e para testes sem certificado)."""
    if not e.codigo_municipio or len(e.codigo_municipio) != 7:
        raise EmissaoRecusada("código IBGE do município ausente")
    ambiente = ambiente_de(e)
    numero = numeracao.ultimo_numero(db, e.id, e.serie_dps, ambiente) + 1
    return dps_mod.montar_dps(pedido, prestador_de(e), ambiente=ambiente, serie=e.serie_dps,
                              numero=numero, versao_aplicativo=get_settings().versao_aplicativo)


# ---------------------------------------------------------------------------
# fila
# ---------------------------------------------------------------------------
def enfileirar(db: Session, e: Empresa, pedido: PedidoEmissao, *, canal: str = "painel",
               usuario_id: int | None = None, api_key_id: int | None = None) -> SolicitacaoEmissao:
    """Valida as guardas e insere na fila. Idempotente por (empresa, idempotency_key).
    Não faz commit."""
    validar_empresa(e, pedido, db)
    if pedido.idempotency_key:
        existente = db.scalar(select(SolicitacaoEmissao).where(
            SolicitacaoEmissao.empresa_id == e.id,
            SolicitacaoEmissao.idempotency_key == pedido.idempotency_key))
        if existente is not None:
            return existente
    sol = SolicitacaoEmissao(canal=canal, empresa_id=e.id, usuario_id=usuario_id, api_key_id=api_key_id,
                             idempotency_key=pedido.idempotency_key,
                             referencia_externa=pedido.referencia_externa, payload=pedido.como_dict(),
                             status="na_fila", webhook_url=pedido.webhook_url)
    db.add(sol)
    db.flush()
    # cadastro de pessoas: tomador, intermediário, destinatário e fornecedores do pedido.
    # Vale para todos os canais e nunca bloqueia a emissão — falha fica no savepoint e no log.
    try:
        with db.begin_nested():
            pessoas.registrar_do_pedido(db, e.id, pedido)
    except Exception:  # noqa: BLE001
        log.exception("pessoas.registro_falhou", solicitacao_id=sol.id)
    return sol


def reivindicar(db: Session, worker_id: str) -> SolicitacaoEmissao | None:
    """Pega a solicitação mais antiga na fila (ou com lease vencido) com lock de
    linha e commita o lease — várias réplicas do worker nunca pegam a mesma."""
    agora = _agora()
    q = (select(SolicitacaoEmissao)
         .where(or_(SolicitacaoEmissao.status == "na_fila",
                    and_(SolicitacaoEmissao.status == "processando",
                         SolicitacaoEmissao.lease_ate < agora)))
         .order_by(SolicitacaoEmissao.id).limit(1).with_for_update(skip_locked=True))
    sol = db.scalar(q)
    if sol is None:
        return None
    sol.status = "processando"
    sol.worker_id = worker_id
    sol.lease_ate = agora + timedelta(seconds=LEASE_SEGUNDOS)
    sol.tentativas = (sol.tentativas or 0) + 1
    db.commit()
    return sol


def _log(db: Session, em: Emissao, fase: str, detalhe: str | None = None) -> None:
    db.add(EmissaoLog(emissao_id=em.id, fase=fase, detalhe=(detalhe or "")[:2000] or None))
    log.info("emissao.fase", emissao_id=em.id, fase=fase, detalhe=detalhe)


def _falhar(db: Session, sol: SolicitacaoEmissao, em: Emissao | None, status: str, motivo: str,
            resultado: dict | None = None) -> None:
    sol.status = status
    sol.erro = motivo[:2000]
    sol.lease_ate = None
    if resultado is not None:
        sol.resultado = resultado
    if em is not None:
        em.status = status
        em.mensagem_erro = motivo[:2000]
        _log(db, em, status, motivo)
    db.commit()


def _autorizar(db: Session, e: Empresa, em: Emissao, sol: SolicitacaoEmissao | None, chave: str,
               xml_nfse: bytes, bruto: dict, xml_dps: bytes) -> None:
    nota, _nova = ciclo_vida.indexar_nota(db, e, xml_nfse, origem="emissao_propria", ambiente=em.ambiente)
    if xml_dps:
        destino = storage.caminho_dps(e.cnpj, chave, em.ambiente)
        storage.gravar(destino, xml_dps)
        storage.registrar_documento(db, caminho=destino, conteudo=xml_dps, tipo="dps", empresa_id=e.id,
                                    chave_acesso=chave, ambiente=em.ambiente, origem="emissao_propria",
                                    versao_layout=dps_mod.VERSAO_DPS)
        em.xml_dps_path = str(destino)
    em.chave_acesso = chave
    em.xml_nfse_path = nota.xml_path
    em.resposta_sefin = bruto
    em.status = "autorizada"
    em.mensagem_erro = None
    resultado = {"chave_acesso": chave, "numero_nfse": nota.numero, "emissao_id": em.id,
                 "nfse_id": nota.id, "ambiente": em.ambiente}
    _log(db, em, "autorizada", f"NFS-e {nota.numero} · chave {chave}")
    resultado.update(_encadear_substituicao(db, e, em, chave))
    if sol is not None:
        sol.status = "autorizada"
        sol.erro = None
        sol.lease_ate = None
        sol.resultado = resultado


def _encadear_substituicao(db: Session, e: Empresa, em: Emissao, chave_nova: str) -> dict:
    """Segunda metade da substituição: com a nota nova já autorizada, pede o
    evento 105102 na original apontando para ela.

    A ordem é essa e não a inversa: cancelar antes de emitir deixaria a operação
    sem nota válida no meio. As guardas do evento já rodaram no enfileiramento
    da emissão, então aqui a recusa é excepcional — e quando acontece fica
    registrada na emissão, nunca silenciosa: são duas notas válidas até alguém
    resolver."""
    if not em.chave_substituida:
        return {}
    from . import eventos as fila_eventos

    dados = (em.payload or {}).get("substituicao") or {}
    original = ciclo_vida.nota_por_chave(db, em.chave_substituida)
    if original is None:
        aviso = ("a NFS-e substituída não está indexada: a substituta foi emitida, mas o evento "
                 "de substituição não pôde ser pedido")
        _log(db, em, "autorizada", aviso)
        return {"substituicao_pendente": True, "substituicao_aviso": aviso}
    try:
        p = fila_eventos.enfileirar(db, e, original,
                                    tipo_evento=evt_mod.CANCELAMENTO_POR_SUBSTITUICAO,
                                    motivo_codigo=dados.get("motivo") or "99",
                                    motivo_texto=dados.get("descricao_motivo"),
                                    chave_substituta=chave_nova)
    except fila_eventos.EventoRecusado as ex:
        aviso = (f"a substituta foi emitida, mas o evento na nota {em.chave_substituida} "
                 f"foi recusado: {ex}. As duas notas seguem válidas até isso ser resolvido.")
        _log(db, em, "autorizada", aviso)
        return {"substituicao_pendente": True, "substituicao_aviso": aviso}
    _log(db, em, "autorizada",
         f"evento de substituição #{p.id} na fila para a nota {em.chave_substituida}")
    return {"substituicao_pendente": True, "pedido_evento_id": p.id}


def _certificado(e: Empresa) -> tuple[bytes, str]:
    cert = e.certificado
    if cert is None:
        raise EmissaoRecusada("certificado ausente no cofre")
    return cofre.ler_certificado(cert.vault_ref)


def processar(db: Session, sol: SolicitacaoEmissao, *, fabrica: FabricaSefin | None = None,
              agora: datetime | None = None) -> Emissao | None:
    """Executa uma solicitação já reivindicada. Commita a cada mudança de estado
    relevante. Devolve a Emissao (ou None se recusada antes de numerar)."""
    fabrica = fabrica or _fabrica_padrao
    s = get_settings()
    e = db.get(Empresa, sol.empresa_id)
    try:
        pedido = PedidoEmissao.model_validate(sol.payload)
    except Exception as ex:  # noqa: BLE001 — payload gravado por canal antigo/inválido
        _falhar(db, sol, None, "erro", f"payload inválido: {ex}")
        return None

    em = db.get(Emissao, sol.emissao_id) if sol.emissao_id else None
    if em is not None and em.status == "autorizada":
        sol.status, sol.lease_ate = "autorizada", None
        db.commit()
        return em
    if em is not None and em.status in ("enviando", "reconciliando"):
        return reconciliar(db, em, sol=sol, fabrica=fabrica)

    try:
        validar_empresa(e, pedido, db)
    except EmissaoRecusada as ex:
        _falhar(db, sol, em if em is not None and em.status == "erro" else None, "erro", str(ex))
        return em

    ambiente = ambiente_de(e)
    xml_assinado: bytes | None = None
    # reprocessamento de uma emissão que falhou DEPOIS de assinar (SEFIN confirmou
    # que nunca processou a DPS): reaproveita o mesmo número/Id — sem nova numeração
    if (em is not None and em.status == "erro" and em.id_dps and em.xml_dps_path
            and Path(em.xml_dps_path).exists() and em.ambiente == ambiente):
        xml_assinado = Path(em.xml_dps_path).read_bytes()
        _log(db, em, "reprocessando", f"reaproveitando DPS {em.id_dps}")
    else:
        numero = numeracao.proximo_numero(db, e.id, e.serie_dps, ambiente)
        em = Emissao(empresa_id=e.id, tipo="substituta" if pedido.substituicao else "normal",
                     serie_dps=e.serie_dps, numero_dps=numero, status="rascunho", payload=sol.payload,
                     ambiente=ambiente,
                     chave_substituida=pedido.substituicao.chave_substituida if pedido.substituicao else None)
        db.add(em)
        db.flush()
        sol.emissao_id = em.id
        _log(db, em, "rascunho", f"série {e.serie_dps} nº {numero} · {ambiente}")
        try:
            xml, ident = dps_mod.montar_dps(pedido, prestador_de(e), ambiente=ambiente, serie=e.serie_dps,
                                            numero=numero, versao_aplicativo=s.versao_aplicativo,
                                            emitido_em=agora)
        except (dps_mod.DpsInvalida, validacao.XsdInvalido) as ex:
            _falhar(db, sol, em, "erro", f"DPS inválida: {ex}")
            return em
        em.id_dps = ident
        em.status = "assinando"
        if e.certificado is None and ambiente == "simulado":
            xml_assinado = xml
            _log(db, em, "assinando", "modo simulado sem certificado: DPS gravada sem assinatura")
        else:
            try:
                pfx, senha = _certificado(e)
                xml_assinado = assinatura.assinar(xml, pfx, senha)
                validacao.validar_xsd(xml_assinado, "DPS", dps_mod.VERSAO_DPS)
            except (EmissaoRecusada, cofre.CertificadoInvalido, assinatura.AssinaturaInvalida,
                    validacao.XsdInvalido) as ex:
                _falhar(db, sol, em, "erro", f"assinatura: {ex}")
                return em
            _log(db, em, "assinando", "DPS assinada (rsa-sha256)")
        caminho = storage.caminho_dps_pendente(e.cnpj, ident, ambiente)
        storage.gravar(caminho, xml_assinado)
        storage.registrar_documento(db, caminho=caminho, conteudo=xml_assinado, tipo="dps", empresa_id=e.id,
                                    ambiente=ambiente, origem="emissao_propria",
                                    versao_layout=dps_mod.VERSAO_DPS)
        em.xml_dps_path = str(caminho)

    if ambiente == "simulado":
        em.status = "simulada"
        sol.status, sol.erro, sol.lease_ate = "simulada", None, None
        sol.resultado = {"simulada": True, "id_dps": em.id_dps, "emissao_id": em.id,
                         "xml_dps": storage.relativo(em.xml_dps_path)}
        _log(db, em, "simulada", "não transmitida (modo simulado da empresa)")
        db.commit()
        return em

    # ponto de não retorno: registrado como `enviando` ANTES do POST
    em.status = "enviando"
    em.tentativas = (em.tentativas or 0) + 1
    em.mensagem_erro = None
    _log(db, em, "enviando", f"POST /nfse ({ambiente})")
    db.commit()
    try:
        pfx, senha = _certificado(e)
        with fabrica(pfx, senha, ambiente) as cli:
            resp = cli.enviar_dps(xml_assinado)
    except SefinRejeicao as ex:
        em.resposta_sefin = {"http": ex.http_status, "erros": ex.erros, **ex.bruto}
        _falhar(db, sol, em, "rejeitada", str(ex), resultado={"erros": ex.erros, "emissao_id": em.id})
        return em
    except (SefinIndisponivel, EmissaoRecusada, cofre.CertificadoInvalido) as ex:
        _falhar(db, sol, em, "reconciliando", f"desfecho desconhecido: {ex}")
        return em
    _autorizar(db, e, em, sol, resp.chave_acesso, resp.xml_nfse, resp.bruto, xml_assinado)
    em.confirmada_em = _agora()
    db.commit()
    return em


def reconciliar(db: Session, em: Emissao, *, sol: SolicitacaoEmissao | None = None,
                fabrica: FabricaSefin | None = None) -> Emissao:
    """Emissão em `enviando`/`reconciliando`: pergunta ao SEFIN se a DPS foi
    processada. Se sim, baixa a NFS-e e autoriza; se o SEFIN nunca a viu, marca
    `erro` (reprocessável com o MESMO Id); se o SEFIN segue fora, continua
    `reconciliando`."""
    fabrica = fabrica or _fabrica_padrao
    e = db.get(Empresa, em.empresa_id)
    if sol is None:
        sol = db.scalar(select(SolicitacaoEmissao).where(SolicitacaoEmissao.emissao_id == em.id))
    if not em.id_dps:
        _falhar(db, sol, em, "erro", "emissão sem Id de DPS — nada a reconciliar") if sol else None
        return em
    xml_dps = Path(em.xml_dps_path).read_bytes() if em.xml_dps_path and Path(em.xml_dps_path).exists() else b""
    try:
        pfx, senha = _certificado(e)
        with fabrica(pfx, senha, em.ambiente) as cli:
            chave = cli.consultar_dps(em.id_dps)
            xml_nfse = cli.consultar_nfse(chave) if chave else None
    except (SefinIndisponivel, EmissaoRecusada, cofre.CertificadoInvalido) as ex:
        em.status = "reconciliando"
        em.mensagem_erro = str(ex)[:2000]
        if sol is not None:
            sol.status, sol.erro = "reconciliando", str(ex)[:2000]
        _log(db, em, "reconciliando", f"SEFIN indisponível: {ex}")
        db.commit()
        return em
    if chave is None:
        motivo = "SEFIN confirmou que a DPS não foi processada — pode reprocessar (mesmo número)"
        if sol is not None:
            _falhar(db, sol, em, "erro", motivo)
        else:
            em.status, em.mensagem_erro = "erro", motivo
            _log(db, em, "erro", motivo)
            db.commit()
        return em
    if xml_nfse is None:
        em.status = "reconciliando"
        em.chave_acesso = chave
        em.mensagem_erro = f"DPS processada (chave {chave}) mas NFS-e ainda não disponível"
        _log(db, em, "reconciliando", em.mensagem_erro)
        db.commit()
        return em
    _autorizar(db, e, em, sol, chave, xml_nfse, {"reconciliada": True, "chaveAcesso": chave}, xml_dps)
    em.confirmada_em = _agora()
    db.commit()
    return em


def reprocessar(db: Session, sol: SolicitacaoEmissao) -> None:
    """Devolve à fila uma solicitação em `erro` (falha nossa ou DPS confirmada
    como não processada). Rejeições do SEFIN não se reprocessam: corrija e envie
    um pedido novo."""
    if sol.status != "erro":
        raise EmissaoRecusada(f"só solicitações em erro podem ser reprocessadas (atual: {sol.status})")
    sol.status = "na_fila"
    sol.erro = None
    sol.lease_ate = None
    db.flush()


# ---------------------------------------------------------------------------
# entradas do worker
# ---------------------------------------------------------------------------
def executar_pendentes(worker_id: str, maximo: int = 5, sessao: Session | None = None,
                       fabrica: FabricaSefin | None = None) -> int:
    n = 0
    while n < maximo:
        db = sessao or get_sessionmaker()()
        try:
            sol = reivindicar(db, worker_id)
            if sol is None:
                return n
            n += 1
            log.info("emissao.inicio", solicitacao_id=sol.id, empresa_id=sol.empresa_id)
            try:
                em = processar(db, sol, fabrica=fabrica)
                log.info("emissao.fim", solicitacao_id=sol.id, status=sol.status,
                         emissao_id=em.id if em else None)
            except Exception as ex:  # noqa: BLE001 — nunca derruba o job; fica auditável
                db.rollback()
                sol = db.get(SolicitacaoEmissao, sol.id)
                em = db.get(Emissao, sol.emissao_id) if sol.emissao_id else None
                log.exception("emissao.erro_inesperado", solicitacao_id=sol.id)
                # se já estava `enviando`, o desfecho é desconhecido → reconciliar, não errar
                status = "reconciliando" if em is not None and em.status == "enviando" else "erro"
                _falhar(db, sol, em, status, f"erro inesperado: {ex}")
        finally:
            if sessao is None:
                db.close()
    return n


def reconciliar_pendentes(worker_id: str, sessao: Session | None = None,
                          fabrica: FabricaSefin | None = None, maximo: int = 20) -> int:
    limite = _agora() - IDADE_RECONCILIACAO
    db = sessao or get_sessionmaker()()
    n = 0
    try:
        ids = list(db.scalars(select(Emissao.id).where(
            Emissao.status.in_(("enviando", "reconciliando")), Emissao.atualizado_em < limite)
            .order_by(Emissao.id).limit(maximo)))
        for eid in ids:
            em = db.scalar(select(Emissao).where(Emissao.id == eid).with_for_update(skip_locked=True))
            if em is None:
                continue
            n += 1
            try:
                reconciliar(db, em, fabrica=fabrica)
            except Exception:  # noqa: BLE001
                db.rollback()
                log.exception("emissao.reconciliar_erro", emissao_id=eid, worker_id=worker_id)
    finally:
        if sessao is None:
            db.close()
    return n


def serializar(sol: SolicitacaoEmissao, em: Emissao | None) -> dict:
    return {
        "id": sol.id, "canal": sol.canal, "empresa_id": sol.empresa_id, "status": sol.status,
        "ativa": sol.status in ATIVAS, "erro": sol.erro, "tentativas": sol.tentativas,
        "referencia_externa": sol.referencia_externa, "idempotency_key": sol.idempotency_key,
        "resultado": sol.resultado, "criado_em": sol.criado_em, "atualizado_em": sol.atualizado_em,
        "payload": sol.payload,
        "emissao": None if em is None else {
            "id": em.id, "status": em.status, "ambiente": em.ambiente, "serie_dps": em.serie_dps,
            "numero_dps": em.numero_dps, "id_dps": em.id_dps, "chave_acesso": em.chave_acesso,
            "mensagem_erro": em.mensagem_erro, "resposta_sefin": em.resposta_sefin,
            "tentativas": em.tentativas, "confirmada_em": em.confirmada_em,
            "xml_dps": storage.relativo(em.xml_dps_path), "xml_nfse": storage.relativo(em.xml_nfse_path),
            "criado_em": em.criado_em, "atualizado_em": em.atualizado_em},
    }
