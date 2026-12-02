"""Parser dos XMLs do padrão nacional: NFS-e (leiaute SNNFSe) e eventos.

Os nomes dos atributos seguem a nomenclatura do próprio XML (tag entre
parênteses no catálogo de campos em buscador/catalogo.py), para que o operador
consiga amarrar cada coluna do relatório ao campo original da nota.

Tolerante a variações de namespace e de estrutura entre municípios conveniados:
cada campo é buscado por vários caminhos possíveis, do mais específico ao mais
genérico. Migrado do buscador v0.3 sem alteração dos caminhos de busca; as
mudanças são: `situacao` nasce como "autorizada", `competencia_inferida` marca
quando dCompet veio vazio, `papel_do_cliente` não inventa "intermediario", e
`parse_evento` lê o evento pela estrutura oficial (tiposEventos_v1.01.xsd) em
vez de heurística por substring.
"""
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal

from lxml import etree

Z = Decimal("0")


@dataclass
class NfseParsed:
    # --- Identificação da NFS-e ---
    chave_acesso: str = ""
    numero: str = ""                    # nNFSe
    numero_dfse: str = ""               # nDFSe
    situacao: str = "autorizada"        # autorizada | cancelada | substituida (mutada por eventos)
    ambiente_gerador: str = ""          # ambGer: 1=prefeitura, 2=Sistema Nacional
    tipo_emissao: str = ""              # tpEmis
    processo_emissao: str = ""          # procEmi
    versao_aplicativo: str = ""         # verAplic
    data_processamento: date | None = None   # dhProc
    # --- DPS ---
    serie_dps: str = ""                 # serie
    numero_dps: str = ""                # nDPS
    data_emissao: date | None = None    # dhEmi
    data_competencia: date | None = None    # dCompet
    competencia_inferida: bool = False  # True quando dCompet veio vazio e usamos dhEmi
    xml_versao: str = ""                # NFSe/@versao (1.00, 1.01…)
    chave_substituida: str = ""         # subst/chSubstda — esta nota substitui aquela
    motivo_substituicao: str = ""       # subst/cMotivo
    tipo_emitente: str = ""             # tpEmit
    municipio_emissao: str = ""         # cLocEmi
    # --- Prestador ---
    prestador_cnpj: str = ""
    prestador_im: str = ""              # IM
    prestador_nome: str = ""            # xNome
    prestador_fantasia: str = ""        # xFant
    prestador_municipio: str = ""       # cMun
    prestador_uf: str = ""              # UF
    prestador_fone: str = ""            # fone
    prestador_email: str = ""           # email
    prestador_simples: str = ""         # opSimpNac
    prestador_reg_esp: str = ""         # regEspTrib
    # --- Tomador ---
    tomador_doc: str = ""
    tomador_im: str = ""
    tomador_nome: str = ""
    tomador_municipio: str = ""
    tomador_uf: str = ""
    tomador_fone: str = ""
    tomador_email: str = ""
    # --- Intermediário ---
    interm_doc: str = ""
    interm_nome: str = ""
    # --- Serviço ---
    municipio_prestacao: str = ""       # cLocPrestacao
    pais_prestacao: str = ""            # cPaisPrestacao
    codigo_servico: str = ""            # cTribNac
    codigo_servico_municipal: str = ""  # cTribMun
    nbs: str = ""                       # cNBS
    discriminacao: str = ""             # xDescServ
    codigo_interno: str = ""            # cIntContrib
    # --- Valores / ISSQN ---
    valor_recebido: Decimal = Z         # vReceb
    valor_servico: Decimal = Z          # vServ
    descontos: Decimal = Z              # vDescCondIncond
    deducoes: Decimal = Z               # vDedRed
    base_calculo: Decimal = Z           # vBC
    aliquota_iss: Decimal = Z           # pAliqAplic
    valor_iss: Decimal = Z              # vISSQN
    iss_retido: bool = False
    tipo_retencao_iss: str = ""         # tpRetISSQN
    tributacao_issqn: str = ""          # tribISSQN
    exigibilidade: str = ""             # exigSusp / cSuspensao
    municipio_incidencia: str = ""      # cLocIncid
    tipo_imunidade: str = ""            # tpImunidade
    beneficio_municipal: str = ""       # nBM / tpBM
    # --- Tributação federal ---
    cst_pis_cofins: str = ""            # CST
    bc_pis_cofins: Decimal = Z          # vBCPisCofins
    aliquota_pis: Decimal = Z           # pAliqPis
    aliquota_cofins: Decimal = Z        # pAliqCofins
    valor_pis: Decimal = Z              # vPis
    valor_cofins: Decimal = Z           # vCofins
    tipo_retencao_pis_cofins: str = ""  # tpRetPisCofins
    retencao_inss: Decimal = Z          # vRetCP
    retencao_irrf: Decimal = Z          # vRetIRRF
    retencao_csll: Decimal = Z          # vRetCSLL
    total_tributos: Decimal = Z         # vTotTrib / totTrib
    # --- Totais ---
    retencoes_federais: Decimal = Z     # soma das retenções federais
    total_retencoes: Decimal = Z        # vTotalRet
    valor_liquido: Decimal = Z          # vLiq


def _nodes(root, caminho: str):
    partes = caminho.split("/")
    xpath = "//" + "/".join(f"*[local-name()='{p}']" for p in partes)
    return root.xpath(xpath)


def _txt(root, *caminhos) -> str:
    """Primeiro texto não vazio entre os caminhos informados (sem namespace)."""
    for caminho in caminhos:
        for n in _nodes(root, caminho):
            if (n.text or "").strip():
                return n.text.strip()
    return ""


def _dec(s: str) -> Decimal:
    try:
        return Decimal(s.replace(",", "."))
    except Exception:
        return Z


def _data(s: str) -> date | None:
    if not s:
        return None
    s = s.strip()
    try:
        return datetime.fromisoformat(s.replace("Z", "+00:00")).date()
    except ValueError:
        pass
    for fmt in ("%Y-%m-%dT%H:%M:%S", "%Y-%m-%d", "%Y-%m", "%d/%m/%Y"):
        try:
            return datetime.strptime(s[:len("2026-01-01T00:00:00")] if "T" in s else s, fmt).date()
        except ValueError:
            continue
    if len(s) >= 7 and s[4] == "-":       # "2026-06" => 01/06/2026
        try:
            return date(int(s[:4]), int(s[5:7]), 1)
        except ValueError:
            return None
    return None


def _datahora(s: str) -> datetime | None:
    if not s:
        return None
    try:
        return datetime.fromisoformat(s.strip().replace("Z", "+00:00"))
    except ValueError:
        return None


def parse_nfse(xml_bytes: bytes) -> NfseParsed:
    root = etree.fromstring(xml_bytes)
    n = NfseParsed()

    # ---- identificação ----
    ids = root.xpath("//*[local-name()='infNFSe']/@Id")
    n.chave_acesso = ids[0].replace("NFS", "") if ids else _txt(root, "chNFSe")
    n.numero = _txt(root, "nNFSe")
    n.numero_dfse = _txt(root, "nDFSe")
    n.ambiente_gerador = _txt(root, "ambGer")
    n.tipo_emissao = _txt(root, "tpEmis")
    n.processo_emissao = _txt(root, "procEmi")
    n.versao_aplicativo = _txt(root, "verAplic")
    n.data_processamento = _data(_txt(root, "dhProc"))
    n.xml_versao = root.get("versao") or ""

    # ---- DPS ----
    n.serie_dps = _txt(root, "infDPS/serie", "serie")
    n.numero_dps = _txt(root, "nDPS")
    n.data_emissao = _data(_txt(root, "dhEmi", "dhProc"))
    n.data_competencia = _data(_txt(root, "dCompet"))
    if n.data_competencia is None:
        # município não informou dCompet: usa a emissão, mas deixa registrado
        n.data_competencia = n.data_emissao
        n.competencia_inferida = True
    n.tipo_emitente = _txt(root, "tpEmit")
    n.municipio_emissao = _txt(root, "cLocEmi")
    n.chave_substituida = "".join(ch for ch in _txt(root, "subst/chSubstda") if ch.isdigit())
    n.motivo_substituicao = _txt(root, "subst/cMotivo")

    # ---- prestador ----
    n.prestador_cnpj = _txt(root, "prest/CNPJ", "prest/CPF", "emit/CNPJ", "emit/CPF")
    n.prestador_im = _txt(root, "prest/IM", "emit/IM")
    n.prestador_nome = _txt(root, "prest/xNome", "emit/xNome")
    n.prestador_fantasia = _txt(root, "prest/xFant", "emit/xFant")
    n.prestador_municipio = _txt(root, "prest/end/endNac/cMun", "prest/end/cMun", "emit/enderNac/cMun")
    n.prestador_uf = _txt(root, "prest/end/endExt/cEndPost", "prest/end/UF", "emit/end/UF", "emit/enderNac/UF")
    n.prestador_fone = _txt(root, "prest/fone", "emit/fone")
    n.prestador_email = _txt(root, "prest/email", "emit/email")
    n.prestador_simples = _txt(root, "prest/regTrib/opSimpNac", "opSimpNac")
    n.prestador_reg_esp = _txt(root, "prest/regTrib/regEspTrib", "regEspTrib")

    # ---- tomador ----
    n.tomador_doc = _txt(root, "toma/CNPJ", "toma/CPF", "toma/NIF")
    n.tomador_im = _txt(root, "toma/IM")
    n.tomador_nome = _txt(root, "toma/xNome")
    n.tomador_municipio = _txt(root, "toma/end/endNac/cMun", "toma/end/cMun")
    n.tomador_uf = _txt(root, "toma/end/UF")
    n.tomador_fone = _txt(root, "toma/fone")
    n.tomador_email = _txt(root, "toma/email")

    # ---- intermediário ----
    n.interm_doc = _txt(root, "interm/CNPJ", "interm/CPF", "interm/NIF")
    n.interm_nome = _txt(root, "interm/xNome")

    # ---- serviço ----
    n.municipio_prestacao = _txt(root, "locPrest/cLocPrestacao", "cLocPrestacao")
    n.pais_prestacao = _txt(root, "locPrest/cPaisPrestacao", "cPaisPrestacao")
    n.codigo_servico = _txt(root, "cServ/cTribNac", "cTribNac")
    n.codigo_servico_municipal = _txt(root, "cServ/cTribMun", "cTribMun")
    n.nbs = _txt(root, "cServ/cNBS", "cNBS")
    n.discriminacao = _txt(root, "cServ/xDescServ", "xDescServ")
    n.codigo_interno = _txt(root, "cServ/cIntContrib", "cIntContrib")

    # ---- valores / ISSQN ----
    n.valor_recebido = _dec(_txt(root, "vServPrest/vReceb", "vReceb"))
    n.valor_servico = _dec(_txt(root, "vServPrest/vServ", "vServ"))
    n.descontos = _dec(_txt(root, "vDescCondIncond/vDescIncond", "vDescCondIncond", "vDescIncond"))
    n.deducoes = _dec(_txt(root, "vDedRed/vDR", "vDedRed"))
    n.base_calculo = _dec(_txt(root, "vBC")) or n.valor_servico
    n.aliquota_iss = _dec(_txt(root, "pAliqAplic", "tribMun/pAliq", "pAliq"))
    n.valor_iss = _dec(_txt(root, "vISSQN", "vISS"))
    n.tipo_retencao_iss = _txt(root, "tpRetISSQN")
    # tpRetISSQN: 1=não retido, 2=retido pelo tomador, 3=retido pelo intermediário
    # (o buscador v0.3 tratava "1" como retido — corrigido conforme tiposComplexos_v1.01)
    n.iss_retido = n.tipo_retencao_iss in ("2", "3")
    n.tributacao_issqn = _txt(root, "tribMun/tribISSQN", "tribISSQN")
    n.exigibilidade = _txt(root, "exigSusp/tpSusp", "cSuspensao", "exigSusp")
    n.municipio_incidencia = _txt(root, "cLocIncid", "cMunIncid") or n.municipio_prestacao
    n.tipo_imunidade = _txt(root, "tpImunidade")
    n.beneficio_municipal = _txt(root, "BM/nBM", "nBM", "tpBM")

    # ---- tributação federal ----
    n.cst_pis_cofins = _txt(root, "piscofins/CST", "CST")
    n.bc_pis_cofins = _dec(_txt(root, "vBCPisCofins"))
    n.aliquota_pis = _dec(_txt(root, "pAliqPis"))
    n.aliquota_cofins = _dec(_txt(root, "pAliqCofins"))
    n.valor_pis = _dec(_txt(root, "vPis"))
    n.valor_cofins = _dec(_txt(root, "vCofins"))
    n.tipo_retencao_pis_cofins = _txt(root, "tpRetPisCofins")
    n.retencao_inss = _dec(_txt(root, "vRetCP"))
    n.retencao_irrf = _dec(_txt(root, "vRetIRRF"))
    n.retencao_csll = _dec(_txt(root, "vRetCSLL"))
    n.total_tributos = _dec(_txt(root, "vTotTrib", "totTrib/vTotTrib", "pTotTribSN"))
    if n.total_tributos == Z:
        # leiaute 1.01: vTotTrib é um grupo (vTotTribFed/Est/Mun) sem texto próprio
        n.total_tributos = sum((_dec(_txt(root, f"vTotTrib/{t}"))
                                for t in ("vTotTribFed", "vTotTribEst", "vTotTribMun")), Z)

    # ---- totais ----
    n.retencoes_federais = (n.retencao_inss + n.retencao_irrf + n.retencao_csll
                            + (n.valor_pis if n.tipo_retencao_pis_cofins == "1" else Z)
                            + (n.valor_cofins if n.tipo_retencao_pis_cofins == "1" else Z))
    n.total_retencoes = _dec(_txt(root, "vTotalRet")) or n.retencoes_federais
    n.valor_liquido = _dec(_txt(root, "vLiq")) or (
        n.valor_servico - n.total_retencoes - (n.valor_iss if n.iss_retido else Z))
    return n


# ---------------------------------------------------------------------------
# Eventos (tiposEventos_v1.01.xsd — infPedReg traz um choice com estes tipos)
# ---------------------------------------------------------------------------
TIPOS_EVENTO = {
    "101101": "Cancelamento de NFS-e",
    "101103": "Solicitação de análise fiscal para cancelamento",
    "105102": "Cancelamento de NFS-e por substituição",
    "105104": "Cancelamento deferido por análise fiscal",
    "105105": "Cancelamento indeferido por análise fiscal",
    "202201": "Confirmação do prestador",
    "203202": "Confirmação do tomador",
    "204203": "Confirmação do intermediário",
    "205204": "Confirmação tácita",
    "202205": "Rejeição do prestador",
    "203206": "Rejeição do tomador",
    "204207": "Rejeição do intermediário",
    "205208": "Anulação da rejeição",
    "305101": "Cancelamento de NFS-e por ofício",
    "305102": "Bloqueio de NFS-e por ofício",
    "305103": "Desbloqueio de NFS-e por ofício",
}

# eventos que mudam a situação da nota (os demais são registrados sem mutá-la)
SITUACAO_APOS_EVENTO = {
    "101101": "cancelada",
    "105104": "cancelada",
    "305101": "cancelada",
    "105102": "substituida",
}


@dataclass
class EventoParsed:
    chave_acesso: str = ""              # infPedReg/chNFSe
    tipo_evento: str = ""               # 6 dígitos (e101101 -> "101101")
    descricao_tipo: str = ""
    id_evento: str = ""                 # infEvento/@Id ("EVT" + 59 dígitos)
    id_pedido: str = ""                 # infPedReg/@Id
    n_pedido: int | None = None         # 3 últimos dígitos do Id do evento
    n_seq_evento: int | None = None     # infEvento/nSeqEvento
    data_evento: datetime | None = None         # infPedReg/dhEvento
    data_processamento: datetime | None = None  # infEvento/dhProc
    ambiente: str = ""                  # infPedReg/tpAmb: 1=produção, 2=homologação
    ambiente_gerador: str = ""          # infEvento/ambGer
    autor_doc: str = ""                 # CNPJAutor | CPFAutor
    codigo_motivo: str = ""             # cMotivo
    motivo: str = ""                    # xMotivo
    descricao: str = ""                 # xDesc
    chave_substituta: str = ""          # e105102/chSubstituta
    numero_dfse: str = ""               # infEvento/nDFSe
    versao: str = ""

    @property
    def nova_situacao(self) -> str | None:
        return SITUACAO_APOS_EVENTO.get(self.tipo_evento)


def parse_evento(xml_bytes: bytes) -> EventoParsed | None:
    """Devolve o evento parseado, ou None se o XML não for um evento
    (raiz `evento`/`pedRegEvento` ou presença de `infEvento`/`infPedReg`)."""
    root = etree.fromstring(xml_bytes)
    tag = etree.QName(root).localname.lower() if isinstance(root.tag, str) else ""
    ped = _nodes(root, "infPedReg")
    if tag not in ("evento", "pedregevento") and not _nodes(root, "infEvento") and not ped:
        return None

    ev = EventoParsed(versao=root.get("versao") or "")
    inf_ev = _nodes(root, "infEvento")
    if inf_ev:
        ev.id_evento = inf_ev[0].get("Id") or ""
        digitos = "".join(ch for ch in ev.id_evento if ch.isdigit())
        if len(digitos) == 59:
            ev.n_pedido = int(digitos[56:59])
    if ped:
        ev.id_pedido = ped[0].get("Id") or ""
        # o elemento do tipo de evento é o filho eNNNNNN do infPedReg
        for filho in ped[0]:
            nome = etree.QName(filho).localname if isinstance(filho.tag, str) else ""
            if len(nome) == 7 and nome[0] == "e" and nome[1:].isdigit():
                ev.tipo_evento = nome[1:]
                break
    if not ev.tipo_evento and len(ev.id_evento) >= 59:
        ev.tipo_evento = "".join(ch for ch in ev.id_evento if ch.isdigit())[50:56]
    ev.descricao_tipo = TIPOS_EVENTO.get(ev.tipo_evento, ev.tipo_evento)

    ev.chave_acesso = _txt(root, "infPedReg/chNFSe", "chNFSe")
    ev.n_seq_evento = int(_txt(root, "nSeqEvento") or 0) or None
    ev.data_evento = _datahora(_txt(root, "dhEvento"))
    ev.data_processamento = _datahora(_txt(root, "infEvento/dhProc"))
    ev.ambiente = _txt(root, "infPedReg/tpAmb")
    ev.ambiente_gerador = _txt(root, "infEvento/ambGer")
    ev.autor_doc = _txt(root, "CNPJAutor", "CPFAutor")
    ev.codigo_motivo = _txt(root, "cMotivo")
    ev.motivo = _txt(root, "xMotivo")
    ev.descricao = _txt(root, "xDesc")
    ev.chave_substituta = _txt(root, "chSubstituta")
    ev.numero_dfse = _txt(root, "infEvento/nDFSe")
    return ev


def eh_evento(xml_bytes: bytes) -> bool:
    return parse_evento(xml_bytes) is not None


# Campos que vão do parse direto para a tabela nfse (nomes idênticos nos dois lados)
CAMPOS_PERSISTIDOS = [
    "chave_acesso", "numero", "numero_dfse", "situacao", "ambiente_gerador",
    "tipo_emissao", "processo_emissao", "versao_aplicativo", "data_processamento",
    "xml_versao", "serie_dps", "numero_dps", "data_emissao", "data_competencia", "competencia_inferida",
    "tipo_emitente", "municipio_emissao",
    "prestador_cnpj", "prestador_im", "prestador_nome", "prestador_fantasia",
    "prestador_municipio", "prestador_uf", "prestador_fone", "prestador_email",
    "prestador_simples", "prestador_reg_esp",
    "tomador_doc", "tomador_im", "tomador_nome", "tomador_municipio",
    "tomador_uf", "tomador_fone", "tomador_email",
    "interm_doc", "interm_nome",
    "municipio_prestacao", "pais_prestacao", "codigo_servico",
    "codigo_servico_municipal", "nbs", "discriminacao", "codigo_interno",
    "valor_recebido", "valor_servico", "descontos", "deducoes", "base_calculo",
    "aliquota_iss", "valor_iss", "iss_retido", "tipo_retencao_iss",
    "tributacao_issqn", "exigibilidade", "municipio_incidencia",
    "tipo_imunidade", "beneficio_municipal",
    "cst_pis_cofins", "bc_pis_cofins", "aliquota_pis", "aliquota_cofins",
    "valor_pis", "valor_cofins", "tipo_retencao_pis_cofins",
    "retencao_inss", "retencao_irrf", "retencao_csll", "total_tributos",
    "retencoes_federais", "total_retencoes", "valor_liquido",
]


def papel_do_cliente(p: NfseParsed, cnpj_cliente: str) -> str | None:
    """prestador | tomador | intermediario — ou None quando o CNPJ não figura
    na nota (o buscador v0.3 devolvia "intermediario" por padrão, o que
    rotulava errado notas de terceiros)."""
    if p.prestador_cnpj == cnpj_cliente:
        return "prestador"
    if p.tomador_doc == cnpj_cliente:
        return "tomador"
    if p.interm_doc and p.interm_doc == cnpj_cliente:
        return "intermediario"
    return None


def para_nfse_kwargs(p: NfseParsed, empresa_id: int, cnpj_empresa: str,
                     xml_path: str, nsu: int | None = None) -> dict:
    """Monta o dicionário de campos para criar o registro Nfse."""
    kw = {c: getattr(p, c) for c in CAMPOS_PERSISTIDOS}
    kw.update(empresa_id=empresa_id, ator=papel_do_cliente(p, cnpj_empresa),
              xml_path=xml_path, substitui_chave=p.chave_substituida or None)
    if nsu is not None:
        kw["nsu"] = nsu
    return kw
