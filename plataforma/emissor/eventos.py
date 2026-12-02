"""Fila de eventos — cancelamento e cancelamento por substituição.

Mesma disciplina da fila de emissão, pelo mesmo motivo: o desfecho de um POST
pode se perder e reenviar às cegas registraria o evento duas vezes.

    montar pedido → validar XSD → assinar → gravar → POST /nfse/{chave}/eventos
      ├─ 201            → registra o evento devolvido pelo SEFIN no ciclo de vida
      │                    da nota (mesmo caminho do evento que chega do ADN) → `registrado`
      ├─ 4xx com erros  → `rejeitado` (definitivo, com os códigos guardados)
      └─ rede/5xx       → `reconciliando`: `reconciliar` pergunta ao SEFIN
                          (GET /nfse/{chave}/eventos/{tipo}) se já existe.

O registro vira `enviando` e é commitado ANTES do POST, para que uma queda no
meio deixe rastro reconciliável em vez de um pedido "pendente" que alguém
reenviaria.

A situação da nota (`cancelada`, `substituida`) nunca é escrita aqui: quem
decide isso é `buscador.ciclo_vida`, a partir do XML do evento. Assim o evento
que nós registramos e o que chega do ADN passam pelo mesmo código.
"""
from collections.abc import Callable
from contextlib import AbstractContextManager
from datetime import UTC, date, datetime, timedelta

from sqlalchemy import and_, or_, select
from sqlalchemy.orm import Session

from ..buscador import ciclo_vida
from ..core import cofre, storage
from ..core.config import get_settings
from ..core.db import get_sessionmaker
from ..core.logging import get_logger
from ..core.modelos import Empresa, Nfse, ParametroMunicipio, PedidoEvento
from ..fiscal import assinatura, validacao
from ..fiscal import evento as evt
from ..fiscal.sefin_client import (
    SefinClient,
    SefinIndisponivel,
    SefinRejeicao,
    cliente_sefin,
)

log = get_logger("emissor.eventos")
LEASE_SEGUNDOS = 300
IDADE_RECONCILIACAO = timedelta(seconds=180)
ATIVOS = ("pendente", "processando")
# prazo legal supletivo quando o município não tem parâmetro cadastrado
PRAZO_PADRAO_DIAS = 730

FabricaSefin = Callable[[bytes, str, str], AbstractContextManager[SefinClient]]


def _fabrica_padrao(pfx: bytes, senha: str, ambiente: str):
    return cliente_sefin(pfx, senha, ambiente=ambiente)


def _agora() -> datetime:
    return datetime.now(UTC)


class EventoRecusado(ValueError):
    """Guarda de negócio: o pedido nem entra na fila."""


# ---------------------------------------------------------------------------
# guardas
# ---------------------------------------------------------------------------
def prazo_dias(db: Session, codigo_municipio: str | None, tipo_evento: str) -> int:
    """Prazo do município para o evento, em dias. Sem parâmetro cadastrado,
    vale o supletivo de 730 dias (o mesmo que BH publica)."""
    p = db.get(ParametroMunicipio, codigo_municipio) if codigo_municipio else None
    if p is not None:
        dias = (p.prazo_substituicao_dias if tipo_evento == evt.CANCELAMENTO_POR_SUBSTITUICAO
                else p.prazo_cancelamento_dias)
        if dias:
            return dias
    return PRAZO_PADRAO_DIAS


def validar(db: Session, e: Empresa, nota: Nfse, tipo_evento: str,
            hoje: date | None = None) -> None:
    problemas = []
    if not e.ativo:
        problemas.append("empresa desativada")
    cert = e.certificado
    if cert is None or cert.uso != "consulta_e_emissao":
        problemas.append("certificado do próprio prestador ausente no cofre "
                         "(procuração não registra evento)")
    elif cert.validade < (hoje or date.today()):
        problemas.append(f"certificado vencido em {cert.validade.isoformat()}")
    if nota.empresa_id != e.id:
        problemas.append("a nota não é desta empresa")
    # quem cancela é o emitente. A nota entra na carteira também quando a
    # empresa é tomadora ou intermediária, e aí o evento não é dela.
    elif nota.prestador_cnpj and nota.prestador_cnpj != e.cnpj:
        problemas.append("a empresa não é a prestadora desta nota; só o emitente registra o evento")
    if nota.situacao == "cancelada":
        problemas.append("a nota já está cancelada")
    if nota.situacao == "substituida":
        problemas.append("a nota já foi substituída")
    if nota.situacao != "autorizada" and not problemas:
        problemas.append(f"só nota autorizada aceita evento (situação: {nota.situacao})")
    if nota.data_emissao:
        dias = ((hoje or date.today()) - nota.data_emissao).days
        limite = prazo_dias(db, e.codigo_municipio, tipo_evento)
        if dias > limite:
            problemas.append(f"a nota foi emitida há {dias} dias e o prazo do município "
                             f"é de {limite}")
    if problemas:
        raise EventoRecusado("; ".join(problemas))


# ---------------------------------------------------------------------------
# entrada: canais só INSEREM
# ---------------------------------------------------------------------------
def enfileirar(db: Session, e: Empresa, nota: Nfse, *, tipo_evento: str, motivo_codigo: str,
               motivo_texto: str | None = None, chave_substituta: str | None = None,
               usuario_id: int | None = None) -> PedidoEvento:
    """Valida e insere. Não transmite nada: quem transmite é o worker."""
    validar(db, e, nota, tipo_evento)
    try:
        codigo, texto = evt.validar_motivo(tipo_evento, motivo_codigo, motivo_texto)
    except evt.EventoInvalido as ex:
        raise EventoRecusado(str(ex)) from ex

    # um pedido vivo por (nota, tipo) — evita duas pessoas cancelando a mesma nota
    vivo = db.scalar(select(PedidoEvento).where(
        PedidoEvento.chave_acesso == nota.chave_acesso,
        PedidoEvento.tipo_evento == tipo_evento,
        PedidoEvento.status.in_((*ATIVOS, "enviando", "reconciliando", "registrado"))))
    if vivo is not None:
        raise EventoRecusado(f"já existe o pedido #{vivo.id} para esta nota "
                             f"(situação: {vivo.status})")

    p = PedidoEvento(empresa_id=e.id, chave_acesso=nota.chave_acesso, tipo_evento=tipo_evento,
                     motivo_codigo=codigo, motivo_texto=texto, status="pendente",
                     criado_por=usuario_id,
                     resposta={"chave_substituta": chave_substituta} if chave_substituta else None)
    db.add(p)
    db.flush()
    log.info("evento.enfileirado", pedido_id=p.id, chave=nota.chave_acesso, tipo=tipo_evento)
    return p


def reivindicar(db: Session, worker_id: str, agora: datetime | None = None) -> PedidoEvento | None:
    agora = agora or _agora()
    q = (select(PedidoEvento)
         .where(or_(PedidoEvento.status == "pendente",
                    and_(PedidoEvento.status == "processando", PedidoEvento.lease_ate < agora)))
         .order_by(PedidoEvento.id).limit(1).with_for_update(skip_locked=True))
    p = db.scalar(q)
    if p is None:
        return None
    p.status = "processando"
    p.worker_id = worker_id
    p.lease_ate = agora + timedelta(seconds=LEASE_SEGUNDOS)
    p.tentativas = (p.tentativas or 0) + 1
    db.commit()
    return p


# ---------------------------------------------------------------------------
# execução
# ---------------------------------------------------------------------------
def _falhar(db: Session, p: PedidoEvento, status: str, motivo: str) -> None:
    p.status = status
    p.mensagem_erro = motivo[:2000]
    p.lease_ate = None
    db.commit()
    log.warning("evento.falhou", pedido_id=p.id, status=status, motivo=motivo)


def _registrar_retorno(db: Session, e: Empresa, p: PedidoEvento, xml_evento: bytes,
                       ambiente: str, bruto: dict) -> None:
    """Grava o evento devolvido e deixa o ciclo de vida aplicá-lo à nota."""
    evento, _novo = ciclo_vida.registrar_evento(db, xml_evento, origem="propria", empresa=e,
                                                ambiente=ambiente)
    p.id_evento = evento.id_evento
    p.n_pedido = evento.n_seq_evento or p.n_pedido
    p.xml_retorno_path = evento.xml_path
    p.resposta = {**(p.resposta or {}), **bruto}
    p.status = "registrado"
    p.mensagem_erro = None
    p.lease_ate = None
    db.commit()
    log.info("evento.registrado", pedido_id=p.id, chave=p.chave_acesso,
             tipo=p.tipo_evento, id_evento=p.id_evento)


def _certificado(e: Empresa) -> tuple[bytes, str]:
    cert = e.certificado
    if cert is None:
        raise EventoRecusado("certificado ausente no cofre")
    return cofre.ler_certificado(cert.vault_ref)


def processar(db: Session, p: PedidoEvento, *, fabrica: FabricaSefin | None = None) -> PedidoEvento:
    """Executa um pedido já reivindicado."""
    fabrica = fabrica or _fabrica_padrao
    s = get_settings()
    e = db.get(Empresa, p.empresa_id)
    nota = ciclo_vida.nota_por_chave(db, p.chave_acesso)
    if nota is None:
        _falhar(db, p, "erro", "a NFS-e não está indexada; sincronize antes de registrar o evento")
        return p
    if p.status in ("enviando", "reconciliando"):
        return reconciliar(db, p, fabrica=fabrica)

    try:
        validar(db, e, nota, p.tipo_evento)
    except EventoRecusado as ex:
        _falhar(db, p, "erro", str(ex))
        return p

    ambiente = nota.ambiente or e.ambiente_emissao
    try:
        xml, ident = evt.montar_pedido(
            chave=p.chave_acesso, tipo_evento=p.tipo_evento, cnpj_autor=e.cnpj,
            ambiente=ambiente, motivo_codigo=p.motivo_codigo, motivo_texto=p.motivo_texto,
            chave_substituta=(p.resposta or {}).get("chave_substituta"),
            versao_aplicativo=s.versao_aplicativo)
    except (evt.EventoInvalido, validacao.XsdInvalido) as ex:
        _falhar(db, p, "erro", f"pedido inválido: {ex}")
        return p
    p.id_evento = None
    p.status = "assinando"

    try:
        pfx, senha = _certificado(e)
        assinado = assinatura.assinar(xml, pfx, senha, tag="infPedReg")
        validacao.validar_xsd(assinado, "pedRegEvento", evt.VERSAO_EVENTO)
    except (EventoRecusado, cofre.CertificadoInvalido, assinatura.AssinaturaInvalida,
            validacao.XsdInvalido) as ex:
        _falhar(db, p, "erro", f"assinatura: {ex}")
        return p

    caminho = storage.caminho_evento(e.cnpj, p.chave_acesso, f"{p.tipo_evento}-ped",
                                     p.n_pedido or 1, ambiente)
    storage.gravar(caminho, assinado)
    storage.registrar_documento(db, caminho=caminho, conteudo=assinado, tipo="evento",
                                empresa_id=e.id, chave_acesso=p.chave_acesso, ambiente=ambiente,
                                origem="propria", versao_layout=evt.VERSAO_EVENTO)
    p.xml_pedido_path = str(caminho)

    # ponto de não retorno: registrado como `enviando` ANTES do POST
    p.status = "enviando"
    p.mensagem_erro = None
    db.commit()
    log.info("evento.enviando", pedido_id=p.id, id_pedido=ident, chave=p.chave_acesso)

    try:
        with fabrica(pfx, senha, ambiente) as cli:
            resp = cli.enviar_evento(p.chave_acesso, assinado)
    except SefinRejeicao as ex:
        p.resposta = {**(p.resposta or {}), "http": ex.http_status, "erros": ex.erros, **ex.bruto}
        # Ainda não se sabe se o SEFIN registra o 105102 sozinho ao autorizar uma
        # DPS com `subst` (pendência em docs/achados-leiaute.md). Se registra, o
        # nosso pedido volta recusado como duplicidade — e aí o evento que já
        # está lá é o certo: adota-se, em vez de virar erro. Uma consulta a mais
        # em toda rejeição é barata perto de uma substituição marcada como falha.
        if _adotar_evento_existente(db, e, p, ambiente, pfx, senha, fabrica):
            return p
        _falhar(db, p, "rejeitado", str(ex))
        return p
    except (SefinIndisponivel, EventoRecusado, cofre.CertificadoInvalido) as ex:
        _falhar(db, p, "reconciliando", f"desfecho desconhecido: {ex}")
        return p

    _registrar_retorno(db, e, p, resp.xml_evento, ambiente, resp.bruto)
    return p


def _adotar_evento_existente(db: Session, e: Empresa, p: PedidoEvento, ambiente: str,
                             pfx: bytes, senha: str, fabrica: FabricaSefin) -> bool:
    """Após uma rejeição: se o SEFIN já tem o evento para (chave, tipo), grava-o
    como registrado. Devolve False quando não há evento ou a consulta falha —
    nesse caso a rejeição segue valendo."""
    try:
        with fabrica(pfx, senha, ambiente) as cli:
            xml_evento = cli.consultar_evento(p.chave_acesso, p.tipo_evento)
    except (SefinIndisponivel, SefinRejeicao):
        return False
    if not xml_evento:
        return False
    log.info("evento.adotado_apos_rejeicao", pedido_id=p.id, chave=p.chave_acesso, tipo=p.tipo_evento)
    _registrar_retorno(db, e, p, xml_evento, ambiente,
                       {**(p.resposta or {}), "adotado_apos_rejeicao": True})
    return True


def reconciliar(db: Session, p: PedidoEvento, *, fabrica: FabricaSefin | None = None) -> PedidoEvento:
    """Pergunta ao SEFIN se o evento já existe. Nunca reenvia: ou o evento está
    lá (e então é registrado), ou o pedido volta para a fila para uma tentativa
    nova, agora sabidamente sem duplicar nada."""
    fabrica = fabrica or _fabrica_padrao
    e = db.get(Empresa, p.empresa_id)
    nota = ciclo_vida.nota_por_chave(db, p.chave_acesso)
    ambiente = (nota.ambiente if nota else None) or e.ambiente_emissao
    try:
        pfx, senha = _certificado(e)
        with fabrica(pfx, senha, ambiente) as cli:
            xml_evento = cli.consultar_evento(p.chave_acesso, p.tipo_evento)
    except (SefinIndisponivel, EventoRecusado, cofre.CertificadoInvalido) as ex:
        p.status = "reconciliando"
        p.mensagem_erro = f"reconciliação adiada: {ex}"
        p.lease_ate = None
        db.commit()
        return p

    if xml_evento:
        _registrar_retorno(db, e, p, xml_evento, ambiente, {"reconciliado": True})
        return p
    # o SEFIN nunca processou: dá para tentar de novo sem risco de duplicar
    p.status = "pendente"
    p.mensagem_erro = "o SEFIN não registrou o evento; devolvido à fila"
    p.lease_ate = None
    db.commit()
    return p


# ---------------------------------------------------------------------------
# entradas do worker
# ---------------------------------------------------------------------------
def executar_pendentes(worker_id: str, maximo: int = 5, sessao: Session | None = None,
                       fabrica: FabricaSefin | None = None) -> int:
    n = 0
    while n < maximo:
        db = sessao or get_sessionmaker()()
        try:
            p = reivindicar(db, worker_id)
            if p is None:
                return n
            n += 1
            processar(db, p, fabrica=fabrica)
        finally:
            if sessao is None:
                db.close()
    return n


def reconciliar_pendentes(sessao: Session | None = None,
                          fabrica: FabricaSefin | None = None) -> int:
    """Pedidos parados em `enviando`/`reconciliando` sem desfecho."""
    db = sessao or get_sessionmaker()()
    try:
        corte = _agora() - IDADE_RECONCILIACAO
        pedidos = list(db.scalars(select(PedidoEvento).where(
            PedidoEvento.status.in_(("enviando", "reconciliando")),
            PedidoEvento.atualizado_em < corte)))
        for p in pedidos:
            reconciliar(db, p, fabrica=fabrica)
        return len(pedidos)
    finally:
        if sessao is None:
            db.close()


def serializar(p: PedidoEvento) -> dict:
    return {
        "id": p.id, "empresa_id": p.empresa_id, "chave_acesso": p.chave_acesso,
        "tipo_evento": p.tipo_evento,
        "tipo_nome": evt.DESCRICAO.get(p.tipo_evento, p.tipo_evento),
        "status": p.status, "ativo": p.status in (*ATIVOS, "assinando", "enviando", "reconciliando"),
        "motivo_codigo": p.motivo_codigo, "motivo_texto": p.motivo_texto,
        "chave_substituta": (p.resposta or {}).get("chave_substituta"),
        "id_evento": p.id_evento, "n_pedido": p.n_pedido,
        "mensagem_erro": p.mensagem_erro, "tentativas": p.tentativas,
        "erros": (p.resposta or {}).get("erros"),
        "xml_pedido": storage.relativo(p.xml_pedido_path),
        "xml_retorno": storage.relativo(p.xml_retorno_path),
        "criado_em": p.criado_em, "atualizado_em": p.atualizado_em,
    }
