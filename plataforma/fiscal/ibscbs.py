"""IBS/CBS (reforma tributária) na emissão: tabelas oficiais, derivações e as constantes
das regras de negócio da RN RTC (Anexo VI, aba "RN DPS_NFS-e").

Os dados vêm de ``tabelas_rtc.py`` (gerado por ``scripts/gerar_tabelas_rtc.py`` a partir de
``docs/oficial/``): Anexo VII v1.02.00 (``cIndOp``), tabela nacional de CST/cClassTrib e a
correlação do Anexo VIII (sugestão de ``cIndOp`` por subitem). Este módulo é escrito à mão.

O grupo ``IBSCBS`` é opcional no XSD 1.01 em produção; a RN v1.01.03 (NT 004) o declarava
obrigatório desde a competência 05/01/2026 (E0900), regra que a v1.04.00 (NT 009) não traz
mais — e o SEFIN autoriza DPS sem o grupo. O que se pode derivar do que o operador já
preencheu é derivado; o resto fica editável e é validado pelo formato do XSD e pelas regras
de ``regras.py``.
"""
from .tabelas_rtc import CLASSES, CST, IND_OP, IND_OP_POR_SUBITEM  # noqa: F401  (reexportados)

FIN_NFSE_REGULAR = "0"

# (CST, descrição do CST, cClassTrib, descrição da classe) — forma usada pelo painel e pelo DANFSe
_CST = dict(CST)
CST_CLASS: tuple[tuple[str, str, str, str], ...] = tuple(
    (cc[:3], _CST.get(cc[:3], ""), cc, desc) for cc, desc in CLASSES)

# O que decorre da tributação do ISSQN já declarada na nota (tabela nacional):
#   tribISSQN 1 (tributável)  → CST 000, classe 000001 (tributado integralmente)
#   tribISSQN 3 (exportação)  → CST 410, classe 410027 (exportação de serviço ou de bem imaterial)
#   tribISSQN 2 (imunidade)   → CST 410, classe por tpImunidade 1..5 (art. 150, VI, a–e da CF)
#   tribISSQN 4 (não incidência) → sem derivação: o operador escolhe
POR_TRIB_ISSQN = {"1": ("000", "000001"), "3": ("410", "410027")}
POR_TIPO_IMUNIDADE = {"1": ("410", "410005"), "2": ("410", "410006"), "3": ("410", "410007"),
                      "4": ("410", "410008"), "5": ("410", "410009")}

_IND_OP = {c: (tipo, carac, onde) for c, tipo, carac, onde in IND_OP}
_CLASSES = dict(CLASSES)


def descricao_ind_op(codigo: str) -> str:
    tipo, carac, onde = _IND_OP.get(codigo, ("", "", ""))
    partes = [p for p in (tipo, onde) if p]
    return " — ".join(partes)


def descricao_classe(cclasstrib: str) -> str:
    desc = _CLASSES.get(cclasstrib)
    if desc is None:
        return ""
    cst = cclasstrib[:3]
    return f"CST {cst} {_CST.get(cst, '')} · {desc}"


def cst_da_classe(cclasstrib: str) -> str | None:
    """Os 3 primeiros dígitos da classe são o CST (RN: "cClassTrib não pertence ao grupo do CST")."""
    return cclasstrib[:3] if cclasstrib in _CLASSES else None


def classes_do_cst(cst: str) -> list[tuple[str, str]]:
    return [(cc, d) for cc, d in CLASSES if cc[:3] == cst]


def sugerir(codigo_servico: str, tributacao_issqn: str, tipo_imunidade: str | None = None) -> dict:
    """CST, cClassTrib e cIndOp que decorrem do que o pedido já diz. Devolve
    strings vazias onde a tabela não determina — o operador completa."""
    digitos = "".join(c for c in (codigo_servico or "") if c.isdigit())
    ind_op = IND_OP_POR_SUBITEM.get(digitos[:4], "")
    if ind_op not in _IND_OP:
        ind_op = ""
    if tributacao_issqn == "2":
        cst, cc = POR_TIPO_IMUNIDADE.get(tipo_imunidade or "", ("410", ""))
    else:
        cst, cc = POR_TRIB_ISSQN.get(tributacao_issqn, ("", ""))
    return {"cind_op": ind_op, "cst": cst, "cclass_trib": cc}


# ---------------------------------------------------------------------------
# Constantes das regras de negócio (Anexo VI v1.04.00, aba "RN DPS_NFS-e") e
# enumerações do XSD 1.01 — com o código da regra ao lado.
# ---------------------------------------------------------------------------

# TSRTCTpEnteGov — compra governamental
TP_ENTE_GOV: tuple[tuple[str, str], ...] = (
    ("1", "União"), ("2", "Estado"), ("3", "Distrito Federal"), ("4", "Município"),
)

# TSRTCTpOper — tipo de operação (E0903: obrigatório com tpEnteGov ou nos subitens abaixo)
TP_OPER: tuple[tuple[str, str], ...] = (
    ("1", "Fornecimento com pagamento posterior"),
    ("2", "Recebimento por fornecimento já realizado"),
    ("3", "Fornecimento com pagamento já realizado"),
    ("4", "Recebimento por fornecimento posterior"),
    ("5", "Fornecimento e pagamento concomitantes"),
)
TP_OPER_COM_REFERENCIA = frozenset({"2", "3"})     # E0905/E0906: gRefNFSe só nesses

# E0903/E0904 — subitens da LC 116 que exigem tpOper mesmo sem compra governamental
SUBITENS_TP_OPER = frozenset({"2505", "1509", "1712", "1005"})

# E0932 — cIndOp de operações com imóvel: o grupo `imovel` é obrigatório…
IND_OP_IMOVEL = frozenset({"020101", "020201", "020202", "020301", "020401"})
# E0931 — …exceto nos subitens de construção civil, em que o imóvel é a obra e o grupo é proibido
SUBITENS_CONSTRUCAO_SEM_IMOVEL = frozenset({"070201", "070202", "070401", "070501", "070502", "070601",
                                            "070602", "070701", "070801", "071701", "071901"})

# E0187/E0234 — cIndOp em que o tomador/adquirente e o seu endereço são obrigatórios
IND_OP_EXIGE_TOMADOR = frozenset({"030102", "050102", "100101", "100301", "100501", "030103", "050103",
                                  "100102", "100201", "100302", "100401", "100502", "100601"})

# E0900 (só na RN v1.01.03/NT 004; retirada na v1.04.00/NT 009): grupo obrigatório a partir
# desta competência. Mantido como aviso enquanto o SEFIN aceitar DPS sem o grupo.
COMPETENCIA_IBSCBS_OBRIGATORIO = "2026-01-05"

# TSRTCTpReeRepRes — tipo de reembolso, repasse ou ressarcimento (gReeRepRes)
TP_REE_REP_RES: tuple[tuple[str, str], ...] = (
    ("01", "Repasse de remuneração por intermediação de imóveis a demais corretores envolvidos na operação"),
    ("02", "Repasse de valores a fornecedor relativo a fornecimento intermediado por agência de turismo"),
    ("03", "Reembolso ou ressarcimento recebido por agência de propaganda e publicidade por valores pagos "
           "relativos a serviços de produção externa por conta e ordem de terceiro"),
    ("04", "Reembolso ou ressarcimento recebido por agência de propaganda e publicidade por valores pagos "
           "relativos a serviços de mídia por conta e ordem de terceiro"),
    ("99", "Outros reembolsos ou ressarcimentos recebidos por valores pagos relativos a operações por conta "
           "e ordem de terceiro"),
)

# TSRTCTipoChaveDFe — documento do repositório nacional referenciado (E0940: tamanho da chave)
TIPO_CHAVE_DFE: tuple[tuple[str, str, int], ...] = (
    ("1", "NFS-e", 50), ("2", "NF-e", 44), ("3", "CT-e", 44), ("9", "Outro", 0),
)
DATA_LIMITE_DOC_FISCAL_OUTRO = "2025-12-31"   # E0942: outros documentos fiscais só com competência anterior
