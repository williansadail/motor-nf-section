"""Catálogo COMPLETO de campos da NFS-e com a nomenclatura do leiaute nacional,
e os formatadores de apresentação. É a fonte única para painel, CSV e relatório.

Cada item: (campo_no_banco, rótulo, tag_no_xml, grupo). Migrado sem alteração
de conteúdo do buscador v0.3 (services/busca.py); a parte que depende do banco
(buscar/exportar/relatório) vive em buscador/busca.py e buscador/exportacao.py.
"""
from datetime import date

CATALOGO = [
    # --- Identificação da NFS-e ---
    ("chave_acesso", "Chave de acesso", "infNFSe/@Id", "Identificação"),
    ("numero", "Número da NFS-e", "nNFSe", "Identificação"),
    ("numero_dfse", "Número do DF-e", "nDFSe", "Identificação"),
    ("situacao", "Situação", "—", "Identificação"),
    ("ator", "Papel do cliente na nota", "—", "Identificação"),
    ("ambiente_gerador", "Ambiente gerador", "ambGer", "Identificação"),
    ("tipo_emissao", "Tipo de emissão", "tpEmis", "Identificação"),
    ("processo_emissao", "Processo de emissão", "procEmi", "Identificação"),
    ("versao_aplicativo", "Versão do aplicativo", "verAplic", "Identificação"),
    ("data_processamento", "Data/hora de processamento", "dhProc", "Identificação"),
    ("xml_versao", "Versão do leiaute", "NFSe/@versao", "Identificação"),
    ("ambiente", "Ambiente (produção/restrita)", "—", "Identificação"),
    ("data_situacao", "Data da situação (cancel./subst.)", "—", "Identificação"),
    ("substitui_chave", "Substitui a nota (chave)", "subst/chSubstda", "Identificação"),
    ("substituida_por_chave", "Substituída pela nota (chave)", "—", "Identificação"),
    # --- DPS ---
    ("serie_dps", "Série do DPS", "serie", "DPS"),
    ("numero_dps", "Número do DPS", "nDPS", "DPS"),
    ("data_emissao", "Data de emissão", "dhEmi", "DPS"),
    ("data_competencia", "Competência", "dCompet", "DPS"),
    ("competencia_inferida", "Competência inferida da emissão", "—", "DPS"),
    ("tipo_emitente", "Tipo de emitente", "tpEmit", "DPS"),
    ("municipio_emissao", "Município de emissão", "cLocEmi", "DPS"),
    # --- Prestador ---
    ("prestador_cnpj", "CNPJ/CPF do prestador", "prest/CNPJ", "Prestador"),
    ("prestador_im", "Inscrição municipal do prestador", "prest/IM", "Prestador"),
    ("prestador_nome", "Nome/razão social do prestador", "prest/xNome", "Prestador"),
    ("prestador_fantasia", "Nome fantasia do prestador", "prest/xFant", "Prestador"),
    ("prestador_municipio", "Município do prestador", "prest/end/cMun", "Prestador"),
    ("prestador_uf", "UF do prestador", "prest/end/UF", "Prestador"),
    ("prestador_fone", "Telefone do prestador", "prest/fone", "Prestador"),
    ("prestador_email", "E-mail do prestador", "prest/email", "Prestador"),
    ("prestador_simples", "Opção Simples Nacional", "opSimpNac", "Prestador"),
    ("prestador_reg_esp", "Regime especial de tributação", "regEspTrib", "Prestador"),
    # --- Tomador ---
    ("tomador_doc", "CNPJ/CPF/NIF do tomador", "toma/CNPJ", "Tomador"),
    ("tomador_im", "Inscrição municipal do tomador", "toma/IM", "Tomador"),
    ("tomador_nome", "Nome/razão social do tomador", "toma/xNome", "Tomador"),
    ("tomador_municipio", "Município do tomador", "toma/end/cMun", "Tomador"),
    ("tomador_uf", "UF do tomador", "toma/end/UF", "Tomador"),
    ("tomador_fone", "Telefone do tomador", "toma/fone", "Tomador"),
    ("tomador_email", "E-mail do tomador", "toma/email", "Tomador"),
    # --- Intermediário ---
    ("interm_doc", "CNPJ/CPF do intermediário", "interm/CNPJ", "Intermediário"),
    ("interm_nome", "Nome do intermediário", "interm/xNome", "Intermediário"),
    # --- Serviço ---
    ("municipio_prestacao", "Município da prestação", "cLocPrestacao", "Serviço"),
    ("pais_prestacao", "País da prestação", "cPaisPrestacao", "Serviço"),
    ("codigo_servico", "Código de tributação nacional", "cTribNac", "Serviço"),
    ("codigo_servico_municipal", "Código de tributação municipal", "cTribMun", "Serviço"),
    ("nbs", "Código NBS", "cNBS", "Serviço"),
    ("discriminacao", "Descrição do serviço", "xDescServ", "Serviço"),
    ("codigo_interno", "Código interno do contribuinte", "cIntContrib", "Serviço"),
    # --- Valores e ISSQN ---
    ("valor_recebido", "Valor recebido pelo intermediário", "vReceb", "Valores e ISSQN"),
    ("valor_servico", "Valor do serviço", "vServ", "Valores e ISSQN"),
    ("descontos", "Descontos incondicionados", "vDescCondIncond", "Valores e ISSQN"),
    ("deducoes", "Deduções/reduções", "vDedRed", "Valores e ISSQN"),
    ("base_calculo", "Base de cálculo do ISSQN", "vBC", "Valores e ISSQN"),
    ("aliquota_iss", "Alíquota aplicada do ISSQN", "pAliqAplic", "Valores e ISSQN"),
    ("valor_iss", "Valor do ISSQN", "vISSQN", "Valores e ISSQN"),
    ("iss_retido", "ISSQN retido", "tpRetISSQN", "Valores e ISSQN"),
    ("tipo_retencao_iss", "Tipo de retenção do ISSQN", "tpRetISSQN", "Valores e ISSQN"),
    ("tributacao_issqn", "Tributação do ISSQN", "tribISSQN", "Valores e ISSQN"),
    ("exigibilidade", "Suspensão da exigibilidade", "exigSusp", "Valores e ISSQN"),
    ("municipio_incidencia", "Município de incidência do ISSQN", "cLocIncid", "Valores e ISSQN"),
    ("tipo_imunidade", "Tipo de imunidade", "tpImunidade", "Valores e ISSQN"),
    ("beneficio_municipal", "Benefício municipal", "nBM", "Valores e ISSQN"),
    # --- Tributação federal ---
    ("cst_pis_cofins", "CST do PIS/COFINS", "CST", "Tributação federal"),
    ("bc_pis_cofins", "Base de cálculo do PIS/COFINS", "vBCPisCofins", "Tributação federal"),
    ("aliquota_pis", "Alíquota do PIS", "pAliqPis", "Tributação federal"),
    ("aliquota_cofins", "Alíquota da COFINS", "pAliqCofins", "Tributação federal"),
    ("valor_pis", "Valor do PIS", "vPis", "Tributação federal"),
    ("valor_cofins", "Valor da COFINS", "vCofins", "Tributação federal"),
    ("tipo_retencao_pis_cofins", "Tipo de retenção do PIS/COFINS", "tpRetPisCofins", "Tributação federal"),
    ("retencao_inss", "Retenção da contribuição previdenciária", "vRetCP", "Tributação federal"),
    ("retencao_irrf", "Retenção do IRRF", "vRetIRRF", "Tributação federal"),
    ("retencao_csll", "Retenção da CSLL", "vRetCSLL", "Tributação federal"),
    ("total_tributos", "Total aproximado de tributos", "vTotTrib", "Tributação federal"),
    # --- Totais ---
    ("retencoes_federais", "Total das retenções federais", "—", "Totais"),
    ("total_retencoes", "Total de retenções", "vTotalRet", "Totais"),
    ("valor_liquido", "Valor líquido da NFS-e", "vLiq", "Totais"),
    # --- Controle interno ---
    ("origem", "Origem do registro", "—", "Controle"),
    ("nsu", "NSU (ordem de recepção no ADN)", "—", "Controle"),
    ("importado_em", "Importada em", "—", "Controle"),
    ("xml_path", "Arquivo XML (caminho)", "—", "Controle"),
]

# campos que existem só no banco (não vêm do parser)
CAMPOS_CONTROLE = {"situacao", "ator", "nsu", "importado_em", "xml_path", "ambiente", "origem",
                   "data_situacao", "substitui_chave", "substituida_por_chave"}

CAMPOS_RELATORIO = [(c, rotulo) for c, rotulo, _tag, _g in CATALOGO]
LABELS = {c: rotulo for c, rotulo, _t, _g in CATALOGO}
TAGS = {c: t for c, _l, t, _g in CATALOGO}
GRUPOS = {c: g for c, _l, _t, g in CATALOGO}
CAMPOS_VALOR = {"valor_recebido", "valor_servico", "descontos", "deducoes",
                "base_calculo", "valor_iss", "bc_pis_cofins", "valor_pis",
                "valor_cofins", "retencao_inss", "retencao_irrf",
                "retencao_csll", "total_tributos", "retencoes_federais",
                "total_retencoes", "valor_liquido"}
CAMPOS_ALIQ = {"aliquota_iss", "aliquota_pis", "aliquota_cofins"}


def campos_validos(campos: list[str] | None) -> list[str]:
    """Filtra a seleção contra o catálogo; None/vazio => todos os campos."""
    todos = [c for c, _ in CAMPOS_RELATORIO]
    if not campos:
        return todos
    sel = [c for c in todos if c in campos]   # preserva a ordem do catálogo
    return sel or todos


def fmt_moeda(v) -> str:
    """Padroniza valores financeiros como R$ 0,00 (vírgula decimal, ponto de milhar)."""
    s = f"{float(v):,.2f}"
    s = s.replace(",", "§").replace(".", ",").replace("§", ".")
    return f"R$ {s}"


def fmt_data(d: date | None) -> str:
    """Padroniza datas completas como DD-MM-AAAA."""
    return d.strftime("%d-%m-%Y") if d else ""


def fmt_competencia(d: date | None) -> str:
    """Competência é um período mensal — padronizada como MM-AAAA."""
    return d.strftime("%m-%Y") if d else ""


def formatar_campo(obj, campo: str) -> str:
    """Valor de apresentação de um campo do catálogo para qualquer objeto
    (registro Nfse ou NfseParsed) que exponha o atributo."""
    v = getattr(obj, campo, None)
    if v is None or v == "":
        return ""
    if campo in CAMPOS_VALOR:
        return fmt_moeda(v)
    if campo in CAMPOS_ALIQ:
        return f"{float(v):.4f}"
    if campo in ("iss_retido", "competencia_inferida"):
        return "Sim" if v else "Não"
    if campo == "data_competencia":
        return fmt_competencia(v)
    if campo in ("data_emissao", "data_processamento"):
        return fmt_data(v)
    if campo in ("importado_em", "data_situacao"):
        return v.strftime("%d-%m-%Y %H:%M")
    return str(v)
