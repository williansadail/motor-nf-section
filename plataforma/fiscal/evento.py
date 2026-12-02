"""Montagem do pedido de registro de evento no leiaute nacional 1.01.

O que sai daqui é o `<pedRegEvento>` que **nós** enviamos ao SEFIN, não o
`<evento>` que ele devolve. São documentos diferentes, com Ids de tamanhos
diferentes — a confusão entre os dois é a armadilha clássica deste leiaute:

    infPedReg/@Id  (TSIdPedRegEvt, 59) = "PRE" + chNFSe(50) + tpEvento(6)
    infEvento/@Id  (TSIdEvento,   62) = "EVT" + chNFSe(50) + tpEvento(6) + nSeq(3)

O pedido **não** carrega o sequencial: quem numera o evento é o SEFIN.

Tipos implementados aqui (F4):
  - 101101 cancelamento
  - 105102 cancelamento por substituição

A assinatura é a mesma da DPS, sobre `infPedReg` em vez de `infDPS`
(`assinatura.assinar(..., tag="infPedReg")`).
"""
from datetime import UTC, datetime
from zoneinfo import ZoneInfo

from lxml import etree

from . import chave as chave_mod
from . import validacao

NS = "http://www.sped.fazenda.gov.br/nfse"
VERSAO_EVENTO = "1.01"
FUSO_BR = ZoneInfo("America/Sao_Paulo")

CANCELAMENTO = "101101"
CANCELAMENTO_POR_SUBSTITUICAO = "105102"

# tpAmb do pedido, igual ao da DPS
AMBIENTE_TP_AMB = {"producao": "1", "producao_restrita": "2", "simulado": "2"}

# xDesc é enumeração fechada no XSD: o texto tem de ser exatamente este
DESCRICAO = {
    CANCELAMENTO: "Cancelamento de NFS-e",
    CANCELAMENTO_POR_SUBSTITUICAO: "Cancelamento de NFS-e por Substituição",
}

# cMotivo do 101101 (TSCodJustCanc): um dígito
MOTIVOS_CANCELAMENTO = {
    "1": "Erro na emissão",
    "2": "Serviço não prestado",
    "9": "Outros",
}
# cMotivo do 105102 (TSCodJustSubst): DOIS dígitos — não é a mesma lista
MOTIVOS_SUBSTITUICAO = {
    "01": "Desenquadramento de NFS-e do Simples Nacional",
    "02": "Enquadramento de NFS-e no Simples Nacional",
    "03": "Inclusão retroativa de imunidade/isenção/benefício",
    "04": "Exclusão retroativa de imunidade/isenção/benefício",
    "05": "Rejeição do serviço pelo tomador",
    "99": "Outros",
}

MOTIVO_MIN = 15    # TSMotivo: minLength 15
MOTIVO_MAX = 255


class EventoInvalido(ValueError):
    pass


def _el(pai: etree._Element, tag: str, texto: str | None = None) -> etree._Element:
    e = etree.SubElement(pai, f"{{{NS}}}{tag}")
    if texto is not None:
        e.text = str(texto)
    return e


def _agora_br(momento: datetime | None = None) -> str:
    """dhEvento com fuso, no mesmo formato da dhEmi da DPS."""
    m = (momento or datetime.now(UTC)).astimezone(FUSO_BR)
    return m.replace(microsecond=0).isoformat()


def id_do_pedido(chave: str, tipo_evento: str) -> str:
    """`PRE` + chave(50) + tpEvento(6) = 59 caracteres. Sem sequencial."""
    ch = chave_mod.normalizar(chave)
    if len(ch) != 50 or not ch.isdigit():
        raise EventoInvalido("chave de acesso deve ter 50 dígitos")
    if len(tipo_evento) != 6 or not tipo_evento.isdigit():
        raise EventoInvalido("tipo de evento deve ter 6 dígitos")
    return f"PRE{ch}{tipo_evento}"


def validar_motivo(tipo_evento: str, codigo: str, texto: str | None) -> tuple[str, str | None]:
    """Confere código e justificativa antes de montar o XML, para o erro sair
    legível no painel em vez de virar rejeição do SEFIN."""
    tabela = (MOTIVOS_CANCELAMENTO if tipo_evento == CANCELAMENTO else MOTIVOS_SUBSTITUICAO)
    codigo = (codigo or "").strip()
    if codigo not in tabela:
        raise EventoInvalido(f"motivo deve ser um de {', '.join(tabela)}")
    texto = (texto or "").strip() or None
    # no 101101 a justificativa é obrigatória; no 105102 é opcional
    obrigatorio = tipo_evento == CANCELAMENTO
    if texto is None:
        if obrigatorio:
            raise EventoInvalido(f"justificativa obrigatória, de {MOTIVO_MIN} a {MOTIVO_MAX} caracteres")
        return codigo, None
    if not MOTIVO_MIN <= len(texto) <= MOTIVO_MAX:
        raise EventoInvalido(f"justificativa deve ter de {MOTIVO_MIN} a {MOTIVO_MAX} caracteres "
                             f"(tem {len(texto)})")
    return codigo, texto


def montar_pedido(*, chave: str, tipo_evento: str, cnpj_autor: str, ambiente: str,
                  motivo_codigo: str, motivo_texto: str | None = None,
                  chave_substituta: str | None = None, versao_aplicativo: str = "",
                  momento: datetime | None = None) -> tuple[bytes, str]:
    """Devolve (XML sem assinatura, Id do pedido), já validado no XSD oficial."""
    if tipo_evento not in DESCRICAO:
        raise EventoInvalido(f"tipo de evento não implementado: {tipo_evento}")
    ch = chave_mod.normalizar(chave)
    ident = id_do_pedido(ch, tipo_evento)
    codigo, texto = validar_motivo(tipo_evento, motivo_codigo, motivo_texto)
    tp_amb = AMBIENTE_TP_AMB.get(ambiente)
    if tp_amb is None:
        raise EventoInvalido(f"ambiente desconhecido: {ambiente}")
    autor = "".join(c for c in (cnpj_autor or "") if c.isdigit())
    if len(autor) != 14:
        raise EventoInvalido("CNPJ do autor do evento deve ter 14 dígitos")

    raiz = etree.Element(f"{{{NS}}}pedRegEvento", nsmap={None: NS}, versao=VERSAO_EVENTO)
    inf = etree.SubElement(raiz, f"{{{NS}}}infPedReg", Id=ident)
    _el(inf, "tpAmb", tp_amb)
    _el(inf, "verAplic", (versao_aplicativo or "SectionEmissor")[:20])
    _el(inf, "dhEvento", _agora_br(momento))
    _el(inf, "CNPJAutor", autor)
    _el(inf, "chNFSe", ch)

    grupo = _el(inf, f"e{tipo_evento}")
    _el(grupo, "xDesc", DESCRICAO[tipo_evento])
    _el(grupo, "cMotivo", codigo)
    if texto is not None:
        _el(grupo, "xMotivo", texto)
    if tipo_evento == CANCELAMENTO_POR_SUBSTITUICAO:
        subs = chave_mod.normalizar(chave_substituta or "")
        if len(subs) != 50:
            raise EventoInvalido("chave da NFS-e substituta deve ter 50 dígitos")
        if subs == ch:
            raise EventoInvalido("a substituta não pode ser a própria nota substituída")
        _el(grupo, "chSubstituta", subs)

    xml = etree.tostring(raiz, xml_declaration=True, encoding="UTF-8")
    validacao.validar_xsd(xml, "pedRegEvento", VERSAO_EVENTO)
    return xml, ident


def id_do_xml(xml: bytes) -> str:
    raiz = etree.fromstring(xml)
    inf = raiz.find(f"{{{NS}}}infPedReg")
    if inf is None or not inf.get("Id"):
        raise EventoInvalido("XML sem infPedReg/@Id")
    return inf.get("Id")
