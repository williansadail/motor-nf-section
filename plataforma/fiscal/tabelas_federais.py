"""Domínios do XSD 1.01 usados nos seletores da tela de emissão (escritos à mão a partir do
XSD e da NT 007/2026, que atualizou PIS/COFINS em produção em 09/02/2026)."""

# TSTipoCST — Código de Situação Tributária do PIS/COFINS (34 códigos)
CST_PIS_COFINS: tuple[tuple[str, str], ...] = (
    ("00", "Nenhum"),
    ("01", "Operação Tributável com Alíquota Básica"),
    ("02", "Operação Tributável com Alíquota Diferenciada"),
    ("03", "Operação Tributável com Alíquota por Unidade de Medida de Produto"),
    ("04", "Operação Tributável monofásica - Revenda a Alíquota Zero"),
    ("05", "Operação Tributável por Substituição Tributária"),
    ("06", "Operação Tributável a Alíquota Zero"),
    ("07", "Operação Isenta da Contribuição"),
    ("08", "Operação sem Incidência da Contribuição"),
    ("09", "Operação com Suspensão da Contribuição"),
    ("49", "Outras Operações de Saída"),
    ("50", "Operação com Direito a Crédito – Vinculada Exclusivamente a Receita Tributada no Mercado Interno"),
    ("51", "Operação com Direito a Crédito – Vinculada Exclusivamente a Receita Não-Tributada no Mercado Interno"),
    ("52", "Operação com Direito a Crédito – Vinculada Exclusivamente a Receita de Exportação"),
    ("53", "Operação com Direito a Crédito – Vinculada a Receitas Tributadas e Não-Tributadas no Mercado Interno"),
    ("54", "Operação com Direito a Crédito – Vinculada a Receitas Tributadas no Mercado Interno e de Exportação"),
    ("55", "Operação com Direito a Crédito – Vinculada a Receitas Não Tributadas no Mercado Interno e de Exportação"),
    ("56", "Operação com Direito a Crédito – Vinculada a Receitas Tributadas e Não-Tributadas no Mercado Interno "
           "e de Exportação"),
    ("60", "Crédito Presumido – Operação de Aquisição Vinculada Exclusivamente a Receita Tributada no Mercado Interno"),
    ("61", "Crédito Presumido – Operação de Aquisição Vinculada Exclusivamente a Receita Não-Tributada no Mercado "
           "Interno"),
    ("62", "Crédito Presumido – Operação de Aquisição Vinculada Exclusivamente a Receita de Exportação"),
    ("63", "Crédito Presumido – Operação de Aquisição Vinculada a Receitas Tributadas e Não-Tributadas no Mercado "
           "Interno"),
    ("64", "Crédito Presumido – Operação de Aquisição Vinculada a Receitas Tributadas no Mercado Interno e de "
           "Exportação"),
    ("65", "Crédito Presumido – Operação de Aquisição Vinculada a Receitas Não-Tributadas no Mercado Interno e de "
           "Exportação"),
    ("66", "Crédito Presumido – Operação de Aquisição Vinculada a Receitas Tributadas e Não-Tributadas no Mercado "
           "Interno e de Exportação"),
    ("67", "Crédito Presumido – Outras Operações"),
    ("70", "Operação de Aquisição sem Direito a Crédito"),
    ("71", "Operação de Aquisição com Isenção"),
    ("72", "Operação de Aquisição com Suspensão"),
    ("73", "Operação de Aquisição a Alíquota Zero"),
    ("74", "Operação de Aquisição sem Incidência da Contribuição"),
    ("75", "Operação de Aquisição por Substituição Tributária"),
    ("98", "Outras Operações de Entrada"),
    ("99", "Outras Operações"),
)

# TSTipoRetPISCofins — tipo de retenção de PIS/COFINS/CSLL. Os códigos 1 e 2 seguem no XSD
# por transição, mas a NT 007 diz que serão suprimidos e o Emissor Nacional oferece só estes:
TP_RET_PIS_COFINS: tuple[tuple[str, str], ...] = (
    ("0", "PIS/COFINS/CSLL não retidos"),
    ("3", "PIS/COFINS/CSLL retidos"),
    ("4", "PIS/COFINS retidos, CSLL não retida"),
    ("5", "PIS retido, COFINS/CSLL não retidos"),
    ("6", "COFINS retida, PIS/CSLL não retidos"),
    ("7", "PIS não retido, COFINS/CSLL retidos"),
    ("8", "PIS/COFINS não retidos, CSLL retida"),
    ("9", "COFINS não retida, PIS/CSLL retidos"),
)

# TSRegEspTrib — regime especial de tributação (prest/regTrib/regEspTrib)
REG_ESP_TRIB: tuple[tuple[str, str], ...] = (
    ("0", "Nenhum"),
    ("1", "Ato cooperado (cooperativa)"),
    ("2", "Estimativa"),
    ("3", "Microempresa municipal"),
    ("4", "Notário ou registrador"),
    ("5", "Profissional autônomo"),
    ("6", "Sociedade de profissionais"),
    ("9", "Outros"),
)
