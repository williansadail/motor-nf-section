"""DANFSe v2.0 — Documento Auxiliar da NFS-e, conforme a NT 008/2026 (v1.02).

A norma está em ``docs/oficial/nt-008-se-cgnfse-danfse-20260714-v1-02.pdf``;
as decisões abaixo citam as seções dela. O que ela fixa e este módulo cumpre:

- A4 retrato, **uma única página**, borda de 1 pt, divisórias de 0,5 pt, sombreado
  cinza 5 % no cabeçalho, nos títulos de bloco, em "Emitente da NFS-e" e em
  "Valor Líquido da NFS-e + IBS/CBS" (§2.2);
- grade de 4 colunas de 5,09 cm a partir de x = 0,30 cm; linhas de 0,63 cm
  (0,67 cm na identificação e nos totais); posições da tabela do §2.4.5;
- títulos de bloco 7 pt negrito caixa alta; rótulos 6 pt negrito capitalizados
  (7 pt caixa alta na identificação); conteúdo 7 pt normal; **campo sem dado
  recebe um traço** (§2.4, nota 12);
- QR de 1,52 cm em X 17,48 / Y 1,67 cm com a URL da consulta pública mais a
  chave; abaixo, o texto de autenticidade em 3 linhas de 6 pt (§2.4.3);
- "NFS-e SEM VALIDADE JURÍDICA" em vermelho quando ``tpAmb = 2`` (§2, §2.4.3);
- marca d'água ``CANCELADA`` / ``SUBSTITUÍDA`` diagonal, normal, ≥ 50 pt, cinza K35
  (§2.5). A situação vem do **índice**, não do XML: o XML da nota autorizada não
  muda quando ela é cancelada — o evento chega em arquivo separado;
- blocos suprimíveis viram a frase fixa da norma (§2.3), e a altura liberada vai
  para "Descrição do Serviço" e "Informações Complementares".

Fontes: a norma pede Arial e Microsoft Sans Serif, que não podem ser
redistribuídas. Usa-se **Liberation Sans** (SIL OFL, métricas idênticas às da
Arial) para tudo — decisão registrada em ``docs/achados-leiaute.md``.

Regra de ouro da norma (§2.1): nada que não esteja no XML pode ser impresso.
Os números com derivação fiscal (base quando ``vBC`` falta, retenções, líquido)
vêm de ``fiscal/parser.py`` para não existirem duas versões da mesma regra; o
resto é lido direto do XML pelos caminhos que a tabela do §2.4.5 indica.
"""
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from io import BytesIO
from pathlib import Path

from lxml import etree
from reportlab.graphics.barcode import qr
from reportlab.graphics.shapes import Drawing
from reportlab.lib.colors import Color, black
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import cm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.pdfmetrics import stringWidth
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas as rl_canvas

from . import municipios
from .parser import parse_nfse

NS = {"n": "http://www.sped.fazenda.gov.br/nfse"}
URL_CONSULTA = "https://www.nfse.gov.br/ConsultaPublica/?tpc=1&chave="
TEXTO_QR = ("A autenticidade desta NFS-e pode ser verificada pela leitura deste código QR "
            "ou pela consulta da chave de acesso no portal nacional da NFS-e")

AQUI = Path(__file__).parent
FONTE = "LiberationSans"
FONTE_NEGRITO = "LiberationSans-Bold"
LOGO = AQUI / "ativos" / "logo-nfse-horizontal.png"

LARGURA, ALTURA = A4
ALTURA_CM = ALTURA / cm
# grade do §2.4.5 (cm)
X_MARGEM = 0.30
COLUNAS = (0.30, 5.41, 10.51, 15.62)
L_COL = 5.09
L_2COL = 10.19
L_TOTAL = 20.40
H_LINHA = 0.63
H_LINHA_ID = 0.67
H_SUPRIMIDO = 0.32          # nota 2/3/4: altura mínima do bloco reduzido a uma frase
Y_CANHOTO = 28.10

PRETO = black
CINZA_5 = Color(0.95, 0.95, 0.95)           # 5 % de densidade (§2.2.3)
CINZA_TEXTO = Color(0.35, 0.35, 0.35)
CINZA_K35 = Color(0.65, 0.65, 0.65)         # marca d'água (§2.5)
VERMELHO = Color(1, 0, 0)                   # M100/Y100 (§2.4.3)
LINHA = black

TRACO = "-"                                 # nota 12

# --- descrições das enumerações (documentação do XSD 1.01) --------------------
TP_AMB = {"1": "Produção", "2": "Homologação"}
AMB_GER = {"1": "Prefeitura", "2": "Sistema Nacional da NFS-e"}
TP_EMIT = {"1": "Prestador", "2": "Tomador", "3": "Intermediário"}
C_STAT = {"100": "NFS-e Gerada", "102": "NFS-e de Decisão Judicial", "103": "NFS-e Avulsa",
          "107": "NFS-e MEI"}
FIN_NFSE = {"0": "NFS-e regular"}
OP_SIMP_NAC = {"1": "Não Optante", "2": "Optante - Microempreendedor Individual (MEI)",
               "3": "Optante - Microempresa ou Empresa de Pequeno Porte (ME/EPP)"}
REG_AP_SN = {"1": "Regime de apuração dos tributos federais e municipal pelo SN",
             "2": "Regime de apuração dos tributos federais pelo SN e ISSQN por fora do SN",
             "3": "Regime de apuração dos tributos federais e municipal por fora do SN"}
REG_ESP = {"0": "Nenhum", "1": "Ato Cooperado (Cooperativa)", "2": "Estimativa",
           "3": "Microempresa Municipal", "4": "Notário ou Registrador",
           "5": "Profissional Autônomo", "6": "Sociedade de Profissionais", "9": "Outros"}
TRIB_ISSQN = {"1": "Operação tributável", "2": "Imunidade", "3": "Exportação de serviço",
              "4": "Não Incidência"}
TP_IMUNIDADE = {"0": "Imunidade (tipo não informado na nota de origem)",
                "1": "Patrimônio, renda ou serviços, uns dos outros",
                "2": "Templos de qualquer culto",
                "3": "Patrimônio, renda ou serviços dos partidos políticos, entidades sindicais, "
                     "instituições de educação e de assistência social",
                "4": "Livros, jornais, periódicos e o papel destinado a sua impressão",
                "5": "Fonogramas e videofonogramas musicais produzidos no Brasil"}
TP_SUSP = {"1": "Exigibilidade Suspensa por Decisão Judicial",
           "2": "Exigibilidade Suspensa por Processo Administrativo"}
TP_BM = {"1": "Isenção", "2": "Redução da BC em %", "3": "Redução da BC em R$",
         "4": "Alíquota Diferenciada"}
TP_RET_ISSQN = {"1": "Não Retido", "2": "Retido pelo Tomador", "3": "Retido pelo Intermediário"}
TP_RET_PISCOFINS = {"0": "PIS/COFINS/CSLL Não Retidos", "1": "PIS/COFINS Retidos",
                    "2": "PIS/COFINS Não Retidos", "3": "PIS/COFINS/CSLL Retidos",
                    "4": "PIS/COFINS Retidos, CSLL Não Retido",
                    "5": "PIS Retido, COFINS/CSLL Não Retido",
                    "6": "COFINS Retido, PIS/CSLL Não Retido",
                    "7": "PIS Não Retido, COFINS/CSLL Retidos",
                    "8": "PIS/COFINS Não Retidos, CSLL Retido",
                    "9": "COFINS Não Retido, PIS/CSLL Retidos"}


class DanfseInvalido(ValueError):
    pass


# ---------------------------------------------------------------------------
# fontes
# ---------------------------------------------------------------------------
_fontes_ok = False


def _registrar_fontes() -> None:
    global _fontes_ok
    if _fontes_ok:
        return
    pasta = AQUI / "fontes"
    pdfmetrics.registerFont(TTFont(FONTE, str(pasta / "LiberationSans-Regular.ttf")))
    pdfmetrics.registerFont(TTFont(FONTE_NEGRITO, str(pasta / "LiberationSans-Bold.ttf")))
    _fontes_ok = True


# ---------------------------------------------------------------------------
# leitura do XML
# ---------------------------------------------------------------------------
def _txt(el, caminho: str) -> str:
    if el is None:
        return ""
    achado = el.find(caminho, NS)
    return (achado.text or "").strip() if achado is not None else ""


def _dec(valor: str) -> Decimal | None:
    try:
        return Decimal(valor) if valor else None
    except InvalidOperation:
        return None


def _doc(valor: str) -> str:
    d = "".join(c for c in valor if c.isdigit())
    if len(d) == 14:
        return f"{d[:2]}.{d[2:5]}.{d[5:8]}/{d[8:12]}-{d[12:]}"
    if len(d) == 11:
        return f"{d[:3]}.{d[3:6]}.{d[6:9]}-{d[9:]}"
    return valor


def _cep(valor: str) -> str:
    d = "".join(c for c in valor if c.isdigit())
    return f"{d[:2]}.{d[2:5]}-{d[5:]}" if len(d) == 8 else valor


def _data_hora(valor: str) -> str:
    if not valor:
        return ""
    try:
        return datetime.fromisoformat(valor).strftime("%d/%m/%Y %H:%M:%S")
    except ValueError:
        return valor


def _data(valor: str) -> str:
    if not valor:
        return ""
    try:
        return date.fromisoformat(valor[:10]).strftime("%d/%m/%Y")
    except ValueError:
        return valor


def _moeda(v: Decimal | str | None) -> str:
    """1-15V2 → ``R$ 1.234,56``. Vazio vira traço (nota 12)."""
    if v is None or v == "":
        return TRACO
    v = Decimal(str(v))
    inteiro, _, centavos = f"{abs(v):.2f}".partition(".")
    milhar = ""
    while len(inteiro) > 3:
        milhar = "." + inteiro[-3:] + milhar
        inteiro = inteiro[:-3]
    return f"{'-' if v < 0 else ''}R$ {inteiro}{milhar},{centavos}"


def _pct(v: Decimal | str | None) -> str:
    if v is None or v == "":
        return TRACO
    return f"{Decimal(str(v)):.2f}".replace(".", ",") + " %"


def _enum(tabela: dict, valor: str) -> str:
    if not valor:
        return ""
    return tabela.get(valor, valor)


def _codigo_servico(codigo: str) -> str:
    d = "".join(c for c in codigo if c.isdigit())
    return ".".join(d[i:i + 2] for i in range(0, len(d), 2)) if len(d) == 6 else codigo


def _nbs(codigo: str) -> str:
    d = "".join(c for c in codigo if c.isdigit())
    return f"{d[0]}.{d[1:5]}.{d[5:7]}.{d[7:9]}" if len(d) == 9 else codigo


class _Municipios:
    """A NFS-e traz o código IBGE nos endereços e o **nome** só nos campos
    xLocEmi / xLocPrestacao / xLocIncid. O nome do XML tem preferência (é o que
    o SEFIN gravou); fora deles, vale a tabela do IBGE (`fiscal/municipios.py`);
    sem nenhum dos dois, sai o código — que é o que está no XML."""

    def __init__(self, inf, dps):
        self.nomes = {}
        for cod, nome in ((_txt(dps, "n:cLocEmi"), _txt(inf, "n:xLocEmi")),
                          (_txt(dps, "n:serv/n:locPrest/n:cLocPrestacao"), _txt(inf, "n:xLocPrestacao")),
                          (_txt(inf, "n:cLocIncid"), _txt(inf, "n:xLocIncid"))):
            if cod and nome:
                self.nomes[cod] = nome

    def nome(self, codigo: str) -> str:
        return self.nomes.get(codigo) or municipios.nome(codigo) or codigo


def _pessoa(el, municipios: _Municipios) -> dict:
    """Prestador, tomador, destinatário ou intermediário, já nos formatos da
    tabela do §2.4.5 (documento pontuado, "Município / UF", "IBGE / CEP",
    endereço concatenado)."""
    if el is None:
        return {}
    doc = _txt(el, "n:CNPJ") or _txt(el, "n:CPF") or _txt(el, "n:NIF")
    end = el.find("n:enderNac", NS)          # emit da NFS-e (plano, com UF)
    if end is None:
        end = el.find("n:end", NS)           # toma / interm / dest da DPS (endNac|endExt)
    nac = end.find("n:endNac", NS) if end is not None else None
    ext = end.find("n:endExt", NS) if end is not None else None
    if nac is not None:
        cmun = _txt(nac, "n:cMun")
        municipio = municipios.nome(cmun) if cmun else ""
        ibge_cep = " / ".join(p for p in (cmun, _cep(_txt(nac, "n:CEP"))) if p)
    elif ext is not None:
        municipio = " / ".join(p for p in (_txt(ext, "n:xCidade"), _txt(ext, "n:xEstProvReg"),
                                           _txt(ext, "n:cPais")) if p)
        ibge_cep = _txt(ext, "n:cEndPost")
    elif end is not None and _txt(end, "n:cMun"):
        cmun, uf = _txt(end, "n:cMun"), _txt(end, "n:UF")
        municipio = " / ".join(p for p in (municipios.nome(cmun), uf) if p)
        ibge_cep = " / ".join(p for p in (cmun, _cep(_txt(end, "n:CEP"))) if p)
    else:
        municipio, ibge_cep = "", ""
    partes = [p for p in (_txt(end, "n:xLgr"), _txt(end, "n:nro"), _txt(end, "n:xCpl"),
                          _txt(end, "n:xBairro")) if p] if end is not None else []
    return {
        "documento": _doc(doc), "nome": _txt(el, "n:xNome"), "im": _txt(el, "n:IM"),
        "fone": _txt(el, "n:fone"), "email": _txt(el, "n:email"),
        "municipio": municipio, "ibge_cep": ibge_cep, "endereco": ", ".join(partes),
    }


def _informacoes_complementares(dps, inf) -> str:
    """Campo único, na ordem e com os prefixos que a tabela do §2.4.5 fixa,
    separado por pipes. A linha de Totais Aproximados (nota 10) é obrigatória."""
    serv = dps.find("n:serv", NS) if dps is not None else None
    info = serv.find("n:infoCompl", NS) if serv is not None else None
    itens: list[tuple[str, str]] = [
        ("Inf. Cont.", _txt(info, "n:xInfComp")),
        ("NFS-e Subst.", _txt(dps, "n:subst/n:chSubstda")),
        ("Doc. Ref.", _txt(info, "n:docRef")),
        ("Cod. Obra", _txt(serv, "n:obra/n:cObra")),
        ("Insc. Imob.", _txt(serv, "n:obra/n:inscImobFisc") or _txt(dps, "n:IBSCBS/n:imovel/n:inscImobFisc")),
        ("Cod. Evt.", _txt(serv, "n:atvEvento/n:idAtvEvt")),
        ("Doc. Tec.", _txt(info, "n:idDocTec")),
        ("Núm. Ped.", _txt(info, "n:gItemPed/n:xPed")),
        ("Item Ped.", _txt(info, "n:gItemPed/n:xItemPed")),
        ("Inf. A. T. Mun.", _txt(inf, "n:xOutInf")),
    ]
    partes = [f"{rotulo}: {valor}" for rotulo, valor in itens if valor]

    # `totTrib` é um choice de quatro formas. A nota 10 só descreve as duas com
    # três esferas; para as outras duas a linha diz o que o XML diz, sem inventar
    # esferas: o percentual do Simples é UM número (imprimi-lo três vezes faria
    # ler 18 % onde a carga total é 6 %), e indTotTrib=0 é a declaração de que
    # o emitente não informa (Decreto 8.264/2014).
    tot = dps.find("n:valores/n:trib/n:totTrib", NS) if dps is not None else None
    vf, ve, vm = (_dec(_txt(tot, f"n:vTotTrib/n:{t}")) for t in ("vTotTribFed", "vTotTribEst", "vTotTribMun"))
    pf, pe, pm = (_dec(_txt(tot, f"n:pTotTrib/n:{t}")) for t in ("pTotTribFed", "pTotTribEst", "pTotTribMun"))
    sn = _dec(_txt(tot, "n:pTotTribSN"))
    if any(v is not None for v in (vf, ve, vm)):
        miolo = f"Federais: {_moeda(vf)}; Estaduais: {_moeda(ve)}; Municipais: {_moeda(vm)}"
    elif any(p is not None for p in (pf, pe, pm)):
        miolo = f"Federais: {_pct(pf)}; Estaduais: {_pct(pe)}; Municipais: {_pct(pm)}"
    elif sn is not None:
        miolo = f"Total: {_pct(sn)} (percentual único do Simples Nacional, sem separação por esfera)"
    elif _txt(tot, "n:indTotTrib") == "0":
        miolo = "não informado pelo emitente (indTotTrib=0)"
    else:
        miolo = TRACO
    partes.append(f"Totais Aproximados dos Tributos cfe. Lei nº 12.741/2012: {miolo}")
    return " | ".join(partes)


def dados(xml: bytes) -> dict:
    """Tudo o que o DANFSe mostra, extraído do XML pelos caminhos do §2.4.5."""
    try:
        raiz = etree.fromstring(xml)
    except etree.XMLSyntaxError as e:
        raise DanfseInvalido(f"XML ilegível: {e}") from e
    inf = raiz.find(".//n:infNFSe", NS)
    if inf is None:
        raise DanfseInvalido("XML não é uma NFS-e (sem infNFSe)")
    dps = inf.find(".//n:infDPS", NS)
    serv = dps.find("n:serv", NS) if dps is not None else None
    prest = dps.find("n:prest", NS) if dps is not None else None
    trib_mun = dps.find("n:valores/n:trib/n:tribMun", NS) if dps is not None else None
    trib_fed = dps.find("n:valores/n:trib/n:tribFed", NS) if dps is not None else None
    valores_nfse = inf.find("n:valores", NS)
    ibscbs_dps = dps.find("n:IBSCBS", NS) if dps is not None else None
    ibscbs_nfse = inf.find("n:IBSCBS", NS)
    n = parse_nfse(xml)
    municipios = _Municipios(inf, dps)

    chave = (inf.get("Id") or "").replace("NFS", "")
    tp_amb = _txt(dps, "n:tpAmb")
    situacao = "autorizada"
    for ev in raiz.iter(f"{{{NS['n']}}}infEvento"):
        tipo = (ev.get("Id") or "")[53:59]
        if tipo in ("101101", "105104", "305101"):
            situacao = "cancelada"
        elif tipo == "105102":
            situacao = "substituída"

    emit = inf.find("n:emit", NS)
    prestador = _pessoa(emit, municipios)
    prestador["im"] = prestador.get("im") or _txt(prest, "n:IM")
    prestador["simples"] = _enum(OP_SIMP_NAC, _txt(prest, "n:regTrib/n:opSimpNac"))
    prestador["regime_sn"] = _enum(REG_AP_SN, _txt(prest, "n:regTrib/n:regApTribSN"))

    dest = ibscbs_dps.find("n:dest", NS) if ibscbs_dps is not None else None
    ind_dest = _txt(ibscbs_dps, "n:indDest")

    # ISSQN (tabela do §2.4.5, nota 5)
    exig = trib_mun.find("n:exigSusp", NS) if trib_mun is not None else None
    bm = trib_mun.find("n:BM", NS) if trib_mun is not None else None
    ded = dps.find("n:valores/n:vDedRed", NS) if dps is not None else None
    calc_bm = _txt(valores_nfse, "n:vCalcBM") or _txt(bm, "n:vRedBCBM")
    total_ded = _txt(ded, "n:vDR") or _txt(valores_nfse, "n:vCalcDR")
    pis_cofins = trib_fed.find("n:piscofins", NS) if trib_fed is not None else None
    tp_ret_pc = _txt(pis_cofins, "n:tpRetPisCofins")
    v_pis, v_cofins = _dec(_txt(pis_cofins, "n:vPis")), _dec(_txt(pis_cofins, "n:vCofins"))
    v_csll = _dec(_txt(trib_fed, "n:vRetCSLL"))
    # §2.4.5: com tpRetPisCofins = 1, "Contribuições Sociais Retidas" soma CSLL+PIS+COFINS
    # e as colunas de PIS/COFINS "débito apuração própria" saem zeradas
    if tp_ret_pc == "1":
        contrib_retidas = sum((v for v in (v_csll, v_pis, v_cofins) if v is not None), Decimal(0))
        pis_proprio, cofins_proprio = Decimal(0), Decimal(0)
    else:
        contrib_retidas = v_csll
        pis_proprio, cofins_proprio = v_pis, v_cofins

    # IBS/CBS (quando o XML traz)
    g = ibscbs_dps.find("n:valores/n:trib/n:gIBSCBS", NS) if ibscbs_dps is not None else None
    vals = ibscbs_nfse.find("n:valores", NS) if ibscbs_nfse is not None else None
    tot = ibscbs_nfse.find("n:totCIBS", NS) if ibscbs_nfse is not None else None
    cloc = _txt(ibscbs_nfse, "n:cLocalidadeIncid")
    exclusoes = None
    if ibscbs_nfse is not None:
        exclusoes = sum((v for v in (
            _dec(_txt(dps, "n:valores/n:vDescCondIncond/n:vDescIncond")),
            _dec(_txt(vals, "n:vCalcReeRepRes")),
            _dec(_txt(valores_nfse, "n:vISSQN")), v_pis, v_cofins) if v is not None), Decimal(0))
    v_ibs_tot, v_cbs = _dec(_txt(tot, "n:gIBS/n:vIBSTot")), _dec(_txt(tot, "n:gCBS/n:vCBS"))

    competencia = _txt(dps, "n:dCompet")
    return {
        "chave": chave, "numero": _txt(inf, "n:nNFSe"), "situacao": situacao,
        "homologacao": tp_amb == "2",
        "tp_amb": _enum(TP_AMB, tp_amb), "amb_ger": _enum(AMB_GER, _txt(inf, "n:ambGer")),
        "municipio_emitente": " / ".join(p for p in (_txt(inf, "n:xLocEmi"),
                                                     _txt(emit, "n:enderNac/n:UF")) if p),
        "competencia": _data(competencia),
        "competencia_ano": int(competencia[:4]) if competencia[:4].isdigit() else None,
        "emitida_em": _data_hora(_txt(inf, "n:dhProc")),
        "numero_dps": _txt(dps, "n:nDPS"), "serie_dps": _txt(dps, "n:serie"),
        "dps_emitida_em": _data_hora(_txt(dps, "n:dhEmi")),
        "emitente": _enum(TP_EMIT, _txt(dps, "n:tpEmit")),
        "situacao_nfse": _enum(C_STAT, _txt(inf, "n:cStat")),
        "finalidade": _enum(FIN_NFSE, _txt(ibscbs_dps, "n:finNFSe")),
        "prestador": prestador,
        "tomador": _pessoa(dps.find("n:toma", NS) if dps is not None else None, municipios),
        "destinatario": _pessoa(dest, municipios),
        "destinatario_e_o_tomador": ind_dest == "0",
        "intermediario": _pessoa(dps.find("n:interm", NS) if dps is not None else None, municipios),
        # serviço
        "codigo_servico": " / ".join(p for p in (_codigo_servico(_txt(serv, "n:cServ/n:cTribNac")),
                                                 _txt(serv, "n:cServ/n:cTribMun")) if p),
        "nbs": _nbs(_txt(serv, "n:cServ/n:cNBS")),
        "local_prestacao": " / ".join(p for p in (_txt(inf, "n:xLocPrestacao"),
                                                  _txt(serv, "n:locPrest/n:cPaisPrestacao")) if p),
        "descricao_codigo": _txt(inf, "n:xTribMun") or _txt(inf, "n:xTribNac"),
        "descricao_servico": _txt(serv, "n:cServ/n:xDescServ"),
        # ISSQN
        "trib_issqn_codigo": _txt(trib_mun, "n:tribISSQN"),
        "trib_issqn": _enum(TRIB_ISSQN, _txt(trib_mun, "n:tribISSQN")),
        "local_incidencia": " / ".join(p for p in (_txt(inf, "n:xLocIncid"),
                                                   _txt(trib_mun, "n:cPaisResult")) if p),
        "regime_especial": _enum(REG_ESP, _txt(prest, "n:regTrib/n:regEspTrib")),
        "tipo_imunidade": _enum(TP_IMUNIDADE, _txt(trib_mun, "n:tpImunidade")),
        "suspensao": _enum(TP_SUSP, _txt(exig, "n:tpSusp")),
        "processo_suspensao": _txt(exig, "n:nProcesso"),
        "beneficio_municipal": _enum(TP_BM, _txt(bm, "n:tpBM")),
        "calculo_bm": _moeda(calc_bm) if calc_bm else "",
        "total_deducoes": _moeda(total_ded) if total_ded else "",
        "desconto_incondicionado": _moeda(n.descontos) if n.descontos else "",
        # base: o parser deriva de vServ quando vBC falta (regra documentada lá);
        # alíquota e ISSQN apurado são leitura pura — ausente vira traço (nota 12)
        "bc_issqn": _moeda(n.base_calculo),
        "aliquota": _pct(_dec(_txt(valores_nfse, "n:pAliqAplic"))),
        "retencao_issqn": _enum(TP_RET_ISSQN, _txt(trib_mun, "n:tpRetISSQN")),
        "issqn_apurado": _moeda(_dec(_txt(valores_nfse, "n:vISSQN"))),
        # federal
        "irrf": _moeda(_dec(_txt(trib_fed, "n:vRetIRRF"))),
        "contrib_prev": _moeda(_dec(_txt(trib_fed, "n:vRetCP"))),
        "contrib_sociais": _moeda(contrib_retidas) if contrib_retidas is not None else TRACO,
        "pis_proprio": _moeda(pis_proprio), "cofins_proprio": _moeda(cofins_proprio),
        "descricao_contrib": _enum(TP_RET_PISCOFINS, tp_ret_pc),
        # IBS/CBS
        "tem_ibscbs": ibscbs_nfse is not None or ibscbs_dps is not None,
        "cst_cclasstrib": " / ".join(p for p in (_txt(g, "n:CST"), _txt(g, "n:cClassTrib")) if p),
        "indicador_operacao": " / ".join(p for p in (
            _txt(ibscbs_dps, "n:cIndOp"), cloc, _txt(ibscbs_nfse, "n:xLocalidadeIncid")) if p),
        "exclusoes_bc": _moeda(exclusoes) if exclusoes is not None else TRACO,
        "bc_ibscbs": _moeda(_dec(_txt(vals, "n:vBC"))),
        "red_aliquotas": " / ".join(_pct(_dec(_txt(vals, c))) for c in
                                    ("n:uf/n:pRedAliqUF", "n:mun/n:pRedAliqMun", "n:fed/n:pRedAliqCBS")),
        "aliq_ibs": " / ".join(_pct(_dec(_txt(vals, c))) for c in ("n:uf/n:pIBSUF", "n:mun/n:pIBSMun")),
        "aliq_efet_mun": _pct(_dec(_txt(vals, "n:mun/n:pAliqEfetMun"))),
        "valor_ibs_mun": _moeda(_dec(_txt(tot, "n:gIBS/n:gIBSMunTot/n:vIBSMun"))),
        "aliq_efet_uf": _pct(_dec(_txt(vals, "n:uf/n:pAliqEfetUF"))),
        "valor_ibs_uf": _moeda(_dec(_txt(tot, "n:gIBS/n:gIBSUFTot/n:vIBSUF"))),
        "valor_ibs_total": _moeda(v_ibs_tot),
        "aliq_cbs": _pct(_dec(_txt(vals, "n:fed/n:pCBS"))),
        "aliq_efet_cbs": _pct(_dec(_txt(vals, "n:fed/n:pAliqEfetCBS"))),
        "valor_cbs": _moeda(v_cbs),
        # totais
        "valor_servico": _moeda(n.valor_servico),
        "desconto_incond_total": _moeda(_dec(_txt(dps, "n:valores/n:vDescCondIncond/n:vDescIncond"))),
        "desconto_cond": _moeda(_dec(_txt(dps, "n:valores/n:vDescCondIncond/n:vDescCond"))),
        "total_retencoes": _moeda(_dec(_txt(valores_nfse, "n:vTotalRet"))),
        "valor_liquido": _moeda(n.valor_liquido),
        "total_ibscbs": (_moeda((v_ibs_tot or Decimal(0)) + (v_cbs or Decimal(0)))
                         if (v_ibs_tot is not None or v_cbs is not None) else TRACO),
        "valor_liquido_mais_ibscbs": _moeda(_dec(_txt(tot, "n:vTotNF"))),
        "informacoes": _informacoes_complementares(dps, inf),
    }


# ---------------------------------------------------------------------------
# desenho
# ---------------------------------------------------------------------------
def _y(topo_cm: float, altura_cm: float) -> float:
    """Origem do reportlab é o canto inferior; a norma mede do topo."""
    return ALTURA - (topo_cm + altura_cm) * cm


class _Folha:
    def __init__(self, c: rl_canvas.Canvas):
        self.c = c

    def texto(self, x_cm: float, y_topo_cm: float, txt: str, *, tam: float, negrito: bool = False,
              cor=PRETO, largura_cm: float | None = None, centro: bool = False) -> None:
        fonte = FONTE_NEGRITO if negrito else FONTE
        txt = txt if txt not in (None, "") else TRACO
        if largura_cm is not None:
            lim = largura_cm * cm
            if stringWidth(txt, fonte, tam) > lim:
                while txt and stringWidth(txt + "...", fonte, tam) > lim:
                    txt = txt[:-1]
                txt = txt.rstrip() + "..."
        self.c.setFont(fonte, tam)
        self.c.setFillColor(cor)
        y = ALTURA - y_topo_cm * cm - tam          # linha de base ≈ topo + corpo
        if centro and largura_cm is not None:
            self.c.drawCentredString(x_cm * cm + largura_cm * cm / 2, y, txt)
        else:
            self.c.drawString(x_cm * cm, y, txt)

    def caixa(self, x_cm: float, topo_cm: float, l_cm: float, h_cm: float, *, fundo=None,
              borda: float | None = 0.5) -> None:
        if fundo is not None:
            self.c.setFillColor(fundo)
        self.c.setStrokeColor(LINHA)
        if borda:
            self.c.setLineWidth(borda)
        self.c.rect(x_cm * cm, _y(topo_cm, h_cm), l_cm * cm, h_cm * cm,
                    stroke=1 if borda else 0, fill=1 if fundo is not None else 0)

    def linha(self, topo_cm: float) -> None:
        self.c.setStrokeColor(LINHA)
        self.c.setLineWidth(0.5)
        y = ALTURA - topo_cm * cm
        self.c.line(X_MARGEM * cm, y, (X_MARGEM + L_TOTAL) * cm, y)

    def paragrafo(self, x_cm: float, topo_cm: float, l_cm: float, h_cm: float, txt: str, *,
                  tam: float = 7, cor=PRETO, entrelinha_fator: float = 1.25) -> None:
        """Texto corrido com quebra por palavra dentro da caixa; o que não
        couber termina em reticências (§2.1)."""
        entrelinha = tam * entrelinha_fator
        max_linhas = max(1, int((h_cm * cm) // entrelinha))
        lim = l_cm * cm
        linhas: list[str] = []
        atual = ""
        for palavra in (txt or TRACO).split():
            teste = f"{atual} {palavra}".strip()
            if stringWidth(teste, FONTE, tam) > lim and atual:
                linhas.append(atual)
                atual = palavra
            else:
                atual = teste
        if atual:
            linhas.append(atual)
        if len(linhas) > max_linhas:
            linhas = linhas[:max_linhas]
            ultima = linhas[-1]
            while ultima and stringWidth(ultima + "...", FONTE, tam) > lim:
                ultima = ultima[:-1]
            linhas[-1] = ultima.rstrip() + "..."
        self.c.setFont(FONTE, tam)
        self.c.setFillColor(cor)
        y = ALTURA - topo_cm * cm - tam - 1
        for ln in linhas:
            self.c.drawString(x_cm * cm, y, ln)
            y -= entrelinha

    def celula(self, col: int, topo_cm: float, rotulo: str, valor: str, *, largura_cm: float = L_COL,
               altura_cm: float = H_LINHA, rotulo_tam: float = 6, rotulo_caixa_alta: bool = False,
               fundo=None) -> None:
        x = COLUNAS[col]
        if fundo is not None:
            self.caixa(x, topo_cm, largura_cm, altura_cm, fundo=fundo, borda=None)
        self.texto(x + 0.08, topo_cm + 0.05, rotulo.upper() if rotulo_caixa_alta else rotulo,
                   tam=rotulo_tam, negrito=True, largura_cm=largura_cm - 0.16)
        self.texto(x + 0.08, topo_cm + 0.05 + rotulo_tam / cm * 1.1 + 0.02, valor or TRACO,
                   tam=7, largura_cm=largura_cm - 0.16)

    def titulo_bloco(self, topo_cm: float, titulo: str, *, altura_cm: float = H_LINHA) -> None:
        """Primeira célula da primeira linha do bloco: sombreada, 7 pt caixa alta."""
        self.linha(topo_cm)
        self.caixa(COLUNAS[0], topo_cm, L_COL, altura_cm, fundo=CINZA_5, borda=None)
        self.texto(COLUNAS[0] + 0.08, topo_cm + 0.18, titulo.upper(), tam=7, negrito=True,
                   largura_cm=L_COL - 0.16)

    def bloco_suprimido(self, topo_cm: float, frase: str) -> float:
        """Nota 2/3/4: bloco reduzido a uma linha de 0,32 cm com a frase fixa."""
        self.linha(topo_cm)
        self.caixa(COLUNAS[0], topo_cm, L_TOTAL, H_SUPRIMIDO, fundo=CINZA_5, borda=None)
        self.texto(COLUNAS[0] + 0.08, topo_cm + 0.02, frase, tam=7, negrito=True, largura_cm=L_TOTAL - 0.16)
        return topo_cm + H_SUPRIMIDO


def _cabecalho(f: _Folha, d: dict) -> None:
    topo, alt = 0.30, 1.16
    f.caixa(X_MARGEM, topo, L_TOTAL, alt, fundo=CINZA_5, borda=None)
    if LOGO.exists():
        f.c.drawImage(str(LOGO), 0.49 * cm, _y(0.44, 0.85), 4.00 * cm, 0.85 * cm,
                      preserveAspectRatio=True, anchor="w", mask="auto")
    f.texto(5.41, topo + 0.12, "DANFSe v2.0", tam=9, negrito=True, largura_cm=L_2COL, centro=True)
    f.texto(5.41, topo + 0.52, "Documento Auxiliar da NFS-e", tam=9, negrito=True,
            largura_cm=L_2COL, centro=True)
    if d["homologacao"]:
        f.texto(5.41, topo + 0.88, "NFS-e SEM VALIDADE JURÍDICA", tam=9, negrito=True,
                cor=VERMELHO, largura_cm=L_2COL, centro=True)
    x = COLUNAS[3]
    f.texto(x + 0.08, topo + 0.10, f"Município: {d['municipio_emitente'] or TRACO}", tam=8,
            largura_cm=L_COL - 0.16)
    f.texto(x + 0.08, topo + 0.55, f"Ambiente Gerador: {d['amb_ger'] or TRACO}", tam=6,
            largura_cm=L_COL - 0.16)
    f.texto(x + 0.08, topo + 0.82, f"Tipo de Ambiente: {d['tp_amb'] or TRACO}", tam=6,
            largura_cm=L_COL - 0.16)


def _identificacao(f: _Folha, d: dict) -> float:
    topo = 1.48
    f.linha(topo)
    # chave: bloco único de 50 dígitos (§2.1.1)
    f.texto(COLUNAS[0] + 0.08, topo + 0.05, "CHAVE DE ACESSO DA NFS-e", tam=7, negrito=True)
    f.texto(COLUNAS[0] + 0.08, topo + 0.36, d["chave"] or TRACO, tam=7, largura_cm=15.30)
    linhas = (
        (2.27, (("NÚMERO DA NFS-e", d["numero"]), ("COMPETÊNCIA DA NFS-e", d["competencia"]),
                ("DATA E HORA DA EMISSÃO DA NFS-e", d["emitida_em"]))),
        (2.96, (("NÚMERO DA DPS", d["numero_dps"]), ("SÉRIE DA DPS", d["serie_dps"]),
                ("DATA E HORA DA EMISSÃO DA DPS", d["dps_emitida_em"]))),
        (3.65, (("EMITENTE DA NFS-e", d["emitente"]), ("SITUAÇÃO DA NFS-e", d["situacao_nfse"]),
                ("FINALIDADE", d["finalidade"]))),
    )
    for y, cels in linhas:
        for i, (rotulo, valor) in enumerate(cels):
            fundo = CINZA_5 if (y == 3.65 and i == 0) else None      # "Emitente" sombreado (§2.2.3)
            f.celula(i, y, rotulo, valor, altura_cm=H_LINHA_ID, rotulo_tam=7, rotulo_caixa_alta=True,
                     fundo=fundo)
    # QR + texto de autenticidade (§2.4.3)
    if d["chave"]:
        lado = 1.52
        codigo = qr.QrCodeWidget(URL_CONSULTA + d["chave"], barLevel="M")
        lim = codigo.getBounds()
        desenho = Drawing(lado * cm, lado * cm,
                          transform=[lado * cm / (lim[2] - lim[0]), 0, 0,
                                     lado * cm / (lim[3] - lim[1]), 0, 0])
        desenho.add(codigo)
        desenho.drawOn(f.c, 17.48 * cm, _y(1.67, lado))
    f.paragrafo(15.80, 3.36, 4.72, 0.68, TEXTO_QR, tam=6, entrelinha_fator=1.05)
    return 4.34


def _bloco_pessoa(f: _Folha, topo: float, titulo: str, p: dict, *, frase_vazio: str,
                  com_im: bool = True, linhas_regime: bool = False) -> float:
    if not p.get("documento") and not p.get("nome"):
        return f.bloco_suprimido(topo, frase_vazio)
    f.titulo_bloco(topo, titulo)
    f.celula(1, topo, "CNPJ / CPF / NIF", p.get("documento", ""))
    if com_im:
        f.celula(2, topo, "Indicador Municipal (Inscrição)", p.get("im", ""))
    f.celula(3, topo, "Telefone", p.get("fone", ""))
    y = topo + H_LINHA
    f.celula(0, y, "Nome / Nome Empresarial", p.get("nome", ""), largura_cm=L_2COL)
    f.celula(2, y, "Município / Sigla UF", p.get("municipio", ""))
    f.celula(3, y, "Código IBGE / CEP", p.get("ibge_cep", ""))
    y += H_LINHA
    f.celula(0, y, "Endereço", p.get("endereco", ""), largura_cm=L_2COL)
    f.celula(2, y, "E-mail", p.get("email", ""), largura_cm=L_2COL)
    y += H_LINHA
    if linhas_regime:
        f.celula(0, y, "Simples Nacional na Data de Competência", p.get("simples", ""))
        f.celula(2, y, "Regime de Apuração Tributária pelo SN", p.get("regime_sn", ""), largura_cm=L_2COL)
        y += H_LINHA
    return y


def _bloco_issqn(f: _Folha, topo: float, d: dict) -> float:
    if d["trib_issqn_codigo"] == "4":       # nota 4: não incidência
        return f.bloco_suprimido(topo, "TRIBUTAÇÃO MUNICIPAL (ISSQN) - OPERAÇÃO NÃO SUJEITA AO ISSQN")
    f.titulo_bloco(topo, "Tributação Municipal (ISSQN)")
    f.celula(1, topo, "Tipo de Tributação do ISSQN", d["trib_issqn"])
    f.celula(2, topo, "Município / Sigla UF / País de Incidência do ISSQN", d["local_incidencia"],
             largura_cm=L_2COL)
    y = topo + H_LINHA
    # nota 5: linhas opcionais saem só quando há algum dado nelas
    l1 = (("Regime Especial de Tributação do ISSQN", d["regime_especial"]),
          ("Tipo de Imunidade do ISSQN", d["tipo_imunidade"]),
          ("Suspensão da Exigibilidade do ISSQN", d["suspensao"]),
          ("Número Processo Suspensão", d["processo_suspensao"]))
    if any(v and v != "Nenhum" for _, v in l1):
        for i, (r, v) in enumerate(l1):
            f.celula(i, y, r, v)
        y += H_LINHA
    l2 = (("Benefício Municipal", d["beneficio_municipal"]), ("Cálculo do BM", d["calculo_bm"]),
          ("Total Deduções/Reduções", d["total_deducoes"]),
          ("Desconto Incondicionado", d["desconto_incondicionado"]))
    if any(v for _, v in l2):
        for i, (r, v) in enumerate(l2):
            f.celula(i, y, r, v)
        y += H_LINHA
    for i, (r, v) in enumerate((("BC ISSQN", d["bc_issqn"]), ("Alíquota Aplicada", d["aliquota"]),
                                ("Retenção do ISSQN", d["retencao_issqn"]),
                                ("ISSQN Apurado", d["issqn_apurado"]))):
        f.celula(i, y, r, v)
    return y + H_LINHA


def _bloco_federal(f: _Folha, topo: float, d: dict) -> float:
    f.titulo_bloco(topo, "Tributação Federal (exceto CBS)")
    f.celula(1, topo, "IRRF", d["irrf"])
    f.celula(2, topo, "Contribuição Previdenciária - Retida", d["contrib_prev"])
    f.celula(3, topo, "Contribuições Sociais - Retidas", d["contrib_sociais"])
    y = topo + H_LINHA
    # nota 6: a linha de PIS/COFINS sai para competência até o fim de 2026
    if d["competencia_ano"] is None or d["competencia_ano"] <= 2026:
        f.celula(0, y, "PIS - Débito Apuração Própria", d["pis_proprio"])
        f.celula(1, y, "COFINS - Débito Apuração Própria", d["cofins_proprio"])
        f.celula(2, y, "Descrição Contrib. Sociais - Retidas", d["descricao_contrib"], largura_cm=L_2COL)
        y += H_LINHA
    return y


def _bloco_ibscbs(f: _Folha, topo: float, d: dict) -> float:
    f.titulo_bloco(topo, "Tributação IBS / CBS")
    f.celula(1, topo, "CST / cClassTrib", d["cst_cclasstrib"])
    f.celula(2, topo, "Indicador de Operação / Código IBGE Incidência / Município Incidência / Sigla UF",
             d["indicador_operacao"], largura_cm=L_2COL)
    linhas = (
        (("Exclusões e Reduções da Base de Cálculo", d["exclusoes_bc"]),
         ("Base de Cálculo Após Exclusões e Reduções", d["bc_ibscbs"]),
         ("Red. Alíquota IBS / Red. Alíquota CBS", d["red_aliquotas"]),
         ("Alíquota - IBS UF / IBS Mun", d["aliq_ibs"])),
        (("Alíq. Efetiva Municipal - IBS", d["aliq_efet_mun"]),
         ("Valor Apurado Municipal - IBS", d["valor_ibs_mun"]),
         ("Alíq. Efetiva Estadual - IBS", d["aliq_efet_uf"]),
         ("Valor Apurado Estadual - IBS", d["valor_ibs_uf"])),
        (("Valor Total Apurado - IBS", d["valor_ibs_total"]), ("Alíquota - CBS", d["aliq_cbs"]),
         ("Alíquota Efetiva - CBS", d["aliq_efet_cbs"]), ("Valor Total Apurado - CBS", d["valor_cbs"])),
    )
    y = topo + H_LINHA
    for cels in linhas:
        for i, (r, v) in enumerate(cels):
            f.celula(i, y, r, v)
        y += H_LINHA
    return y


def _bloco_totais(f: _Folha, topo: float, d: dict) -> float:
    f.titulo_bloco(topo, "Valor Total da NFS-e", altura_cm=H_LINHA_ID)
    f.celula(1, topo, "Valor da Operação / Serviço", d["valor_servico"], altura_cm=H_LINHA_ID)
    f.celula(2, topo, "Desconto Incondicionado", d["desconto_incond_total"], altura_cm=H_LINHA_ID)
    f.celula(3, topo, "Desconto Condicionado", d["desconto_cond"], altura_cm=H_LINHA_ID)
    y = topo + H_LINHA_ID
    f.celula(0, y, "Total das Retenções (ISSQN / Federais)", d["total_retencoes"], altura_cm=H_LINHA_ID)
    f.celula(1, y, "Valor Líquido da NFS-e", d["valor_liquido"], altura_cm=H_LINHA_ID)
    f.celula(2, y, "Total do IBS/CBS", d["total_ibscbs"], altura_cm=H_LINHA_ID)
    f.celula(3, y, "Valor Líquido da NFS-e + IBS/CBS", d["valor_liquido_mais_ibscbs"],
             altura_cm=H_LINHA_ID, fundo=CINZA_5)                  # sombreado (§2.2.3)
    return y + H_LINHA_ID


def _blocos_finais(f: _Folha, y0: float, d: dict) -> float:
    y1 = _bloco_issqn(f, y0, d)
    y1 = _bloco_federal(f, y1, d)
    y1 = _bloco_ibscbs(f, y1, d)
    return _bloco_totais(f, y1, d)


def _marca_dagua(c: rl_canvas.Canvas, situacao: str) -> None:
    """§2.5: diagonal, formato normal, ≥ 50 pt, Arial, cinza K35."""
    c.saveState()
    c.translate(LARGURA / 2, ALTURA / 2)
    c.rotate(35)
    c.setFillColor(CINZA_K35)
    c.setFont(FONTE, 72)
    c.drawCentredString(0, 0, situacao.upper())
    c.restoreState()


def gerar(xml: bytes, *, situacao: str | None = None, canhoto: bool = True) -> bytes:
    """PDF de uma página conforme a NT 008/2026. `situacao` vem do índice e manda
    sobre o que o XML diz — ver o docstring do módulo."""
    _registrar_fontes()
    d = dados(xml)
    if situacao:
        d["situacao"] = situacao
    buf = BytesIO()
    c = rl_canvas.Canvas(buf, pagesize=A4)
    c.setTitle(f"DANFSe {d['numero']} — {d['chave']}")
    c.setAuthor(d["prestador"].get("nome") or "")
    c.setSubject("DANFSe v2.0 — Documento Auxiliar da NFS-e")
    f = _Folha(c)

    _cabecalho(f, d)
    y = _identificacao(f, d)
    y = _bloco_pessoa(f, y, "Prestador / Fornecedor", d["prestador"], linhas_regime=True,
                      frase_vazio="PRESTADOR NÃO IDENTIFICADO NA NFS-e")
    y = _bloco_pessoa(f, y, "Tomador / Adquirente", d["tomador"],
                      frase_vazio="TOMADOR/ADQUIRENTE DA OPERAÇÃO NÃO IDENTIFICADO NA NFS-e")
    if d["destinatario_e_o_tomador"]:
        y = f.bloco_suprimido(y, "O DESTINATÁRIO É O PRÓPRIO TOMADOR/ADQUIRENTE DA OPERAÇÃO")
    else:
        y = _bloco_pessoa(f, y, "Destinatário da Operação", d["destinatario"], com_im=False,
                          frase_vazio="DESTINATÁRIO DA OPERAÇÃO NÃO IDENTIFICADO NA NFS-e")
    y = _bloco_pessoa(f, y, "Intermediário da Operação", d["intermediario"],
                      frase_vazio="INTERMEDIÁRIO DA OPERAÇÃO NÃO IDENTIFICADO NA NFS-e")

    # serviço: cabeçalho fixo + descrição flexível
    f.titulo_bloco(y, "Serviço Prestado")
    f.celula(1, y, "Código de Tributação Nacional / Municipal", d["codigo_servico"])
    f.celula(2, y, "Código da NBS", d["nbs"])
    f.celula(3, y, "Local da Prestação / Sigla UF / País", d["local_prestacao"])
    y += H_LINHA
    f.paragrafo(COLUNAS[0] + 0.08, y, L_TOTAL - 0.16, 0.38, d["descricao_codigo"], tam=6, cor=CINZA_TEXTO)
    y += 0.38
    topo_descricao = y

    # tudo abaixo da descrição tem altura conhecida (medida num canvas de
    # rascunho); o que sobrar vai para a descrição do serviço e para as
    # informações complementares (§2.3, §2.5.3), e a página fecha em uma só
    altura_fixa = _blocos_finais(_Folha(rl_canvas.Canvas(BytesIO(), pagesize=A4)), 0.0, d)
    fim_util = Y_CANHOTO if canhoto else ALTURA_CM - X_MARGEM
    h_info_titulo = 0.39
    sobra = fim_util - topo_descricao - altura_fixa - h_info_titulo
    h_descricao = max(1.20, sobra * 0.60)
    h_info = max(0.80, sobra - h_descricao)

    f.texto(COLUNAS[0] + 0.08, topo_descricao + 0.05, "Descrição do Serviço", tam=6, negrito=True)
    f.paragrafo(COLUNAS[0] + 0.08, topo_descricao + 0.30, L_TOTAL - 0.16, h_descricao - 0.30,
                d["descricao_servico"])
    y = topo_descricao + h_descricao
    y = _blocos_finais(f, y, d)

    f.linha(y)
    f.caixa(COLUNAS[0], y, L_TOTAL, h_info_titulo, fundo=CINZA_5, borda=None)
    f.texto(COLUNAS[0] + 0.08, y + 0.08, "INFORMAÇÕES COMPLEMENTARES", tam=7, negrito=True)
    y += h_info_titulo
    f.paragrafo(COLUNAS[0] + 0.08, y + 0.05, L_TOTAL - 0.16, h_info - 0.05, d["informacoes"])

    if canhoto:
        f.linha(Y_CANHOTO)
        f.celula(0, Y_CANHOTO, "Data Cientificação", " ", altura_cm=H_LINHA_ID)
        f.celula(1, Y_CANHOTO, "Identificação e Assinatura", " ", altura_cm=H_LINHA_ID)
        f.celula(2, Y_CANHOTO, "Nº NFS-e / Chave NFS-e", f"{d['numero']} / {d['chave']}",
                 largura_cm=L_2COL, altura_cm=H_LINHA_ID)

    # borda da página (1 pt) em volta do corpo impresso (§2.2.3)
    c.setStrokeColor(LINHA)
    c.setLineWidth(1)
    corpo_h = ALTURA_CM - 2 * X_MARGEM
    c.rect(X_MARGEM * cm, _y(X_MARGEM, corpo_h), L_TOTAL * cm, corpo_h * cm, stroke=1, fill=0)

    if d["situacao"] != "autorizada":
        _marca_dagua(c, d["situacao"])
    c.showPage()
    c.save()
    return buf.getvalue()
