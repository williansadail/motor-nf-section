"""Regras de negócio do ANEXO I (SEFIN/ADN, DPS/NFS-e v1.01, 09/02/2026) e da RN
RTC/IBS-CBS (Anexo VI v1.01.03, NT 004) que dá para conferir ANTES de enviar a DPS —
cada uma vira uma rejeição do SEFIN com o código indicado. Regras que dependem de cadastro externo (CNC, IBGE, CEP, parametrização
do município, Simples Nacional na competência) ficam para o SEFIN; aqui só as que
são função do pedido + cadastro da empresa.

`validar()` devolve a lista de ocorrências; as com `bloqueia=True` impedem a
entrada na fila, as demais são avisos exibidos na prévia.
"""
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from ..emissor.payload import PedidoEmissao
from . import ibscbs, nbs
from .dps import OP_SIMP_NAC, Prestador

# planilha MUN.INCID_INFO.SERV. (Anexo VI v1.04.00), gerada em tabelas_rtc.py:
#   SUBITENS_OBRA — E0370/E0372: `serv/obra` obrigatório (e proibido fora; 99.01.01 opcional);
#   SUBITENS_INCIDENCIA_TOMADOR — E0234: endereço do tomador obrigatório;
#   SUBITENS_INCIDENCIA_LOCAL — informativo: o município de incidência é `cLocPrestacao`.
from .tabelas_rtc import SUBITENS_INCIDENCIA_LOCAL, SUBITENS_INCIDENCIA_TOMADOR, SUBITENS_OBRA

SUBITEM_OBRA_OPCIONAL = "990101"
SUBITEM_SEM_INCIDENCIA = "990101"       # 99.01.01 — serviços sem incidência de ISSQN e ICMS

TRIB_ISSQN_SEM_TRIBUTACAO = ("2", "3", "4")   # imunidade, exportação, não incidência
ALIQUOTA_MAXIMA = Decimal("5")


@dataclass(frozen=True)
class Ocorrencia:
    codigo: str
    mensagem: str
    bloqueia: bool = True

    def __str__(self) -> str:
        return f"{self.codigo}: {self.mensagem}"


def validar(pedido: PedidoEmissao, prestador: Prestador, *, hoje: date | None = None) -> list[Ocorrencia]:
    hoje = hoje or date.today()
    oc: list[Ocorrencia] = []
    sv, v, tm, tt = pedido.servico, pedido.valores, pedido.tributacao_municipal, pedido.total_tributos
    cod = sv.codigo_tributacao_nacional
    op = OP_SIMP_NAC.get((prestador.regime or "").lower(), "1")
    prestador_cpf = len("".join(ch for ch in prestador.cnpj if ch.isdigit())) == 11

    # --- identificação / datas ---
    if pedido.competencia is not None and pedido.competencia > hoje:
        oc.append(Ocorrencia("E0015", "a competência não pode ser posterior à data de emissão da DPS"))

    # --- prestador ---
    regime_especial = tm.regime_especial or prestador.regime_especial or "0"
    if tm.tributacao_issqn in TRIB_ISSQN_SEM_TRIBUTACAO and regime_especial != "0":
        oc.append(Ocorrencia("E0172", "regime especial de tributação deve ser 0 (nenhum) quando o serviço é "
                                      "imune, exportação ou não incidência do ISSQN"))
    if not prestador.inscricao_municipal:
        oc.append(Ocorrencia("E0116", "sem inscrição municipal no cadastro: se o município tiver registro "
                                      "complementar do prestador no CNC, o SEFIN exige a IM", bloqueia=False))

    # --- tomador / intermediário ---
    for rotulo, pessoa, cod_end in (("tomador", pedido.tomador, "E0235"), ("intermediário", pedido.intermediario, "E1388")):
        if pessoa is None:
            continue
        if pessoa.tipo == "CNPJ" and (pessoa.endereco is None or pessoa.endereco.exterior):
            oc.append(Ocorrencia(cod_end, f"{rotulo} identificado por CNPJ exige endereço nacional (município IBGE e CEP)"))
    for rotulo, pessoa, cod_nif in (("tomador", pedido.tomador, "E0223"), ("intermediário", pedido.intermediario, "E0281")):
        if pessoa is not None and pessoa.documento is not None and pessoa.endereco is not None and pessoa.endereco.exterior:
            oc.append(Ocorrencia(cod_nif, f"{rotulo} com endereço no exterior deve ser identificado por NIF (ou pelo "
                                          "motivo de não ter NIF), não por CPF/CNPJ"))
    if cod in SUBITENS_INCIDENCIA_TOMADOR and (pedido.tomador is None or pedido.tomador.endereco is None):
        oc.append(Ocorrencia("E0234", f"o subitem {cod} tem incidência no estabelecimento do tomador: informe o "
                                      "tomador com endereço"))
    if tm.tipo_retencao_issqn == "3":
        im = pedido.intermediario
        if im is None or im.documento is None:
            oc.append(Ocorrencia("E0264", "ISSQN retido pelo intermediário exige intermediário identificado por CNPJ ou CPF"))
        elif im.endereco is None or im.endereco.exterior:
            oc.append(Ocorrencia("E0293", "ISSQN retido pelo intermediário exige o endereço nacional do intermediário"))

    # --- serviço ---
    if cod in SUBITENS_OBRA and sv.obra is None:
        oc.append(Ocorrencia("E0370", f"o subitem {cod} (construção civil) exige o grupo obra"))
    if cod not in SUBITENS_OBRA and cod != SUBITEM_OBRA_OPCIONAL and sv.obra is not None:
        oc.append(Ocorrencia("E0372", f"o subitem {cod} não admite o grupo obra"))
    if sv.obra is not None and sv.obra.cib is not None and len(sv.obra.cib) != 8:
        oc.append(Ocorrencia("E0373", "CIB deve ter 8 caracteres (7 + dígito verificador)"))
    exterior = bool(sv.pais_prestacao) or any(
        p is not None and p.endereco is not None and p.endereco.exterior for p in (pedido.tomador, pedido.intermediario))
    exportacao = exterior or tm.tributacao_issqn == "3"
    if sv.nbs and not nbs.existe(sv.nbs):
        oc.append(Ocorrencia("E0316", f"o código NBS {nbs.formatar(sv.nbs)} não consta da correlação oficial (Anexo VIII); "
                                      "o SEFIN rejeita códigos fora da tabela NBS", bloqueia=False))
    if exterior and not sv.nbs:
        oc.append(Ocorrencia("E0318", "serviço com tomador, intermediário ou prestação no exterior exige o item da NBS"))
    elif not sv.nbs and pedido.ibscbs is not None:
        oc.append(Ocorrencia("NBS", "o leiaute da reforma tributária (RTC) prevê o item da NBS como obrigatório; "
                                    "informe-o para não depender da tolerância do SEFIN", bloqueia=False))
    if exportacao and sv.comercio_exterior is None:
        oc.append(Ocorrencia("E0330", "exportação de serviço (tributação 3, ou tomador/intermediário/prestação no "
                                      "exterior) exige o grupo de comércio exterior"))
    if not exportacao and sv.comercio_exterior is not None:
        oc.append(Ocorrencia("COMEXT", "grupo de comércio exterior informado sem nenhum indício de exportação "
                                       "(tributação 3, tomador/intermediário ou prestação no exterior)", bloqueia=False))
    if cod in SUBITENS_INCIDENCIA_LOCAL and not sv.municipio_prestacao and not sv.pais_prestacao:
        oc.append(Ocorrencia("INCID", f"o subitem {cod} tem incidência no local da prestação; sem município "
                                      "informado será usado o do prestador", bloqueia=False))

    # --- valores ---
    if v.desconto_incondicionado and v.desconto_incondicionado >= v.valor_servico:
        oc.append(Ocorrencia("E0431", "desconto incondicionado deve ser menor que o valor do serviço"))
    if v.desconto_condicionado and v.desconto_condicionado >= v.valor_servico:
        oc.append(Ocorrencia("E0432", "desconto condicionado deve ser menor que o valor do serviço"))
    tem_deducao = v.deducao_valor is not None or v.deducao_percentual is not None or bool(v.deducao_documentos)
    if tem_deducao and tm.tributacao_issqn in TRIB_ISSQN_SEM_TRIBUTACAO:
        oc.append(Ocorrencia("E0435", "dedução/redução da base não é permitida com imunidade, exportação ou não incidência"))
    if v.deducao_valor is not None and v.deducao_valor > v.valor_servico - (v.desconto_incondicionado or 0):
        oc.append(Ocorrencia("E0437", "dedução não pode superar o valor do serviço menos o desconto incondicionado"))
    if v.deducao_documentos:
        soma = sum((d.valor_deducao for d in v.deducao_documentos), Decimal("0"))
        if soma > v.valor_servico - (v.desconto_incondicionado or 0):
            oc.append(Ocorrencia("E0437", "soma das deduções por documentos supera o valor do serviço menos o "
                                          "desconto incondicionado"))
        for i, d in enumerate(v.deducao_documentos, 1):
            f = d.fornecedor
            if f is not None and f.documento is not None and (f.endereco is None or f.endereco.exterior):
                oc.append(Ocorrencia("E0492", f"documento de dedução {i}: fornecedor com CNPJ/CPF exige endereço nacional"))

    # --- tributação municipal ---
    if tm.beneficio_municipal is not None and tm.tributacao_issqn in TRIB_ISSQN_SEM_TRIBUTACAO:
        oc.append(Ocorrencia("E0533", "benefício municipal não é permitido com imunidade, exportação ou não incidência"))
    if tm.aliquota is not None and tm.aliquota > ALIQUOTA_MAXIMA:
        oc.append(Ocorrencia("E0595", "alíquota do ISSQN não pode superar 5%"))
    if tm.tributacao_issqn in TRIB_ISSQN_SEM_TRIBUTACAO:
        if tm.tipo_retencao_issqn != "1":
            oc.append(Ocorrencia("E0580", "retenção do ISSQN deve ser 1 (não retido) com imunidade, exportação ou não incidência"))
        if tm.aliquota is not None:
            oc.append(Ocorrencia("E0602", "alíquota do ISSQN não deve ser informada com imunidade, exportação ou não incidência"))
        if tm.exigibilidade_suspensa is not None:
            oc.append(Ocorrencia("E0585", "suspensão de exigibilidade não se aplica com imunidade, exportação ou não incidência"))
    # planilha EXPORTACAO_EMISSÃO_NFS-e (Anexo VI v1.04): tributação 3 com todos os locais no
    # Brasil só é aceita quando a incidência é no estabelecimento do prestador — e aí o país
    # do resultado é obrigatório; nos subitens com incidência no local da prestação ou no
    # tomador o cenário é rejeitado
    if tm.tributacao_issqn == "3" and not exterior:
        if cod in SUBITENS_INCIDENCIA_LOCAL or cod in SUBITENS_INCIDENCIA_TOMADOR:
            oc.append(Ocorrencia("E0529", "exportação de serviço sem nenhum local no exterior não é admitida para "
                                          f"o subitem {cod} (incidência no local da prestação ou no tomador)"))
        elif not tm.pais_resultado:
            oc.append(Ocorrencia("PAISRES", "exportação de serviço com todos os locais no Brasil exige o país do "
                                            "resultado (cPaisResult)"))
    if tm.tributacao_issqn == "4" and cod != SUBITEM_SEM_INCIDENCIA:
        oc.append(Ocorrencia("NAOINCID", f"não incidência do ISSQN só é aceita para 99.01.01 ou para subitens que o "
                                         f"município de incidência tenha parametrizado assim; com {cod} o SEFIN pode "
                                         "rejeitar (planilha EXPORTACAO, mensagem de erro 3)", bloqueia=False))
    if v.valor_recebido is not None and pedido.intermediario is None:
        oc.append(Ocorrencia("VRECEB", "valor recebido pelo intermediário informado sem intermediário na nota",
                             bloqueia=False))

    # --- tributação federal ---
    tf = pedido.tributacao_federal
    if prestador_cpf and tf is not None and not tf.vazia():
        oc.append(Ocorrencia("E0675", "tributos federais não podem ser informados quando o prestador é pessoa física"))

    # --- total aproximado dos tributos ---
    if op == "3" and tt.modo == "nao_informar":
        oc.append(Ocorrencia("E0712", "optante do Simples Nacional (ME/EPP) não pode usar indTotTrib: informe o "
                                      "percentual do SN ou os totais"))
    if op == "1" and tt.modo in ("nao_informar", "percentual_sn"):
        oc.append(Ocorrencia("E0713", "não optante do Simples deve informar os totais em valores ou percentuais"))

    # --- IBS/CBS (RN RTC, Anexo VI) ---
    oc += _validar_ibscbs(pedido, competencia=pedido.competencia or hoje)
    return oc


def _validar_ibscbs(pedido: PedidoEmissao, *, competencia: date) -> list[Ocorrencia]:
    oc: list[Ocorrencia] = []
    ib = pedido.ibscbs
    if ib is None:
        if competencia >= date.fromisoformat(ibscbs.COMPETENCIA_IBSCBS_OBRIGATORIO):
            oc.append(Ocorrencia("E0900", "nota sem o grupo IBS/CBS: a NT 004 o previa obrigatório desde 05/01/2026 "
                                          "(regra retirada na NT 009) e o SEFIN ainda aceita; a exigência virá com "
                                          "o cronograma da reforma", bloqueia=False))
        return oc
    cod = pedido.servico.codigo_tributacao_nacional
    if ib.cind_op in ibscbs.IND_OP_EXIGE_TOMADOR:
        if pedido.tomador is None:
            oc.append(Ocorrencia("E0187", f"o indicador de operação {ib.cind_op} exige o tomador/adquirente identificado"))
        elif pedido.tomador.endereco is None:
            oc.append(Ocorrencia("E0234", f"o indicador de operação {ib.cind_op} exige o endereço do tomador/adquirente"))
    # RN v1.04: na construção civil o imóvel é a obra e o grupo `imovel` é proibido (E0931);
    # fora dela, os cIndOp de imóvel o exigem (E0932)
    construcao = cod in ibscbs.SUBITENS_CONSTRUCAO_SEM_IMOVEL
    if construcao and ib.imovel is not None:
        oc.append(Ocorrencia("E0931", f"o subitem {cod} é de construção civil: o imóvel é identificado na obra, "
                                      "não no grupo imóvel do IBS/CBS"))
    if not construcao and ib.cind_op in ibscbs.IND_OP_IMOVEL and ib.imovel is None:
        oc.append(Ocorrencia("E0932", f"o indicador de operação {ib.cind_op} é de operação com imóvel: informe o imóvel "
                                      "(CIB ou endereço)"))
    if not construcao and ib.imovel is not None and ib.cind_op not in ibscbs.IND_OP_IMOVEL:
        oc.append(Ocorrencia("IMOVEL", f"grupo imóvel informado com o indicador {ib.cind_op}, que não é de operação "
                                       "com imóvel", bloqueia=False))
    if ib.reembolsos:
        total = sum((d.valor for d in ib.reembolsos), Decimal("0"))
        if total > pedido.valores.valor_servico:
            oc.append(Ocorrencia("E0953", "a soma dos reembolsos/repasses/ressarcimentos não pode superar o valor do serviço"))
        limite = date.fromisoformat(ibscbs.DATA_LIMITE_DOC_FISCAL_OUTRO)
        for i, d in enumerate(ib.reembolsos, 1):
            if d.tipo_documento == "fiscal" and d.data_competencia >= limite:
                oc.append(Ocorrencia("E0942", f"reembolso {i}: documento fiscal fora do repositório nacional só com "
                                              "competência anterior a 31/12/2025"))
    exige_tp_oper = ib.tipo_ente_governamental is not None or cod[:4] in ibscbs.SUBITENS_TP_OPER
    if exige_tp_oper and ib.tipo_operacao is None:
        oc.append(Ocorrencia("E0903", "tipo de operação é obrigatório em compra governamental e nos subitens 25.05, 15.09, "
                                      "17.12 e 10.05"))
    if not exige_tp_oper and ib.tipo_operacao is not None:
        oc.append(Ocorrencia("E0904", "tipo de operação só pode ser informado em compra governamental ou nos subitens "
                                      "25.05, 15.09, 17.12 e 10.05"))
    if ib.tipo_operacao in ibscbs.TP_OPER_COM_REFERENCIA and not ib.nfse_referenciadas:
        oc.append(Ocorrencia("E0905", f"tipo de operação {ib.tipo_operacao} exige as NFS-e referenciadas"))
    if ib.tipo_operacao not in ibscbs.TP_OPER_COM_REFERENCIA and ib.nfse_referenciadas:
        oc.append(Ocorrencia("E0906", "NFS-e referenciadas só com tipo de operação 2 ou 3"))
    return oc


def bloqueantes(ocorrencias: list[Ocorrencia]) -> list[Ocorrencia]:
    return [o for o in ocorrencias if o.bloqueia]


def avisos(ocorrencias: list[Ocorrencia]) -> list[Ocorrencia]:
    return [o for o in ocorrencias if not o.bloqueia]
