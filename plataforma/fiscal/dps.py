"""Montagem da DPS (Declaração de Prestação de Serviços) no leiaute nacional 1.01.

Entrada: um `PedidoEmissao` (contrato dos canais) + dados do prestador que vêm
do cadastro da empresa + numeração/ambiente decididos pelo emissor. Saída: o XML
sem assinatura, já validado contra o XSD oficial, e o `Id` da DPS.

Id da DPS (TSIdDPS, 45 caracteres):
    "DPS" + cLocEmi(7) + tpInsc(1: 1=CPF, 2=CNPJ) + inscFed(14) + serie(5) + nDPS(15)

Regras de formato que o XSD impõe e que este módulo garante:
  - decimais com ponto e exatamente 2 casas ("0", "0.00" e "12.34" são válidos);
  - dhEmi em UTC com fuso: AAAA-MM-DDThh:mm:ss-03:00;
  - série com zeros à esquerda (5), número sem zeros à esquerda;
  - `regTrib/opSimpNac`: 1 não optante, 2 MEI, 3 ME/EPP optante — derivado do regime.
"""
from dataclasses import dataclass
from datetime import UTC, date, datetime
from decimal import ROUND_HALF_UP, Decimal
from zoneinfo import ZoneInfo

from lxml import etree

from ..emissor.payload import PedidoEmissao
from . import validacao

NS = "http://www.sped.fazenda.gov.br/nfse"
VERSAO_DPS = "1.01"
FUSO_BR = ZoneInfo("America/Sao_Paulo")

# regime cadastral -> opSimpNac (TSOpSimpNac)
OP_SIMP_NAC = {"mei": "2", "simples": "3", "presumido": "1", "real": "1"}
AMBIENTE_TP_AMB = {"producao": "1", "producao_restrita": "2", "simulado": "2"}


class DpsInvalida(ValueError):
    pass


@dataclass(frozen=True)
class Prestador:
    cnpj: str
    codigo_municipio: str                 # cLocEmi (IBGE)
    regime: str | None = None             # mei | simples | presumido | real
    regime_apuracao_sn: str | None = None  # regApTribSN (1..3), só para optantes
    regime_especial: str = "0"            # regEspTrib (0 = nenhum)
    inscricao_municipal: str | None = None
    telefone: str | None = None
    email: str | None = None


def dec(v: Decimal | int | str | None) -> str:
    """Decimal no formato do XSD (2 casas, ponto, sem separador de milhar)."""
    if v is None:
        v = 0
    q = Decimal(str(v)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    if q < 0:
        raise DpsInvalida(f"valor negativo não permitido: {v}")
    return f"{q:.2f}"


def id_dps(codigo_municipio: str, documento: str, serie: str, numero: int) -> str:
    doc = "".join(ch for ch in documento if ch.isdigit())
    tp = "2" if len(doc) == 14 else "1"
    s = "".join(ch for ch in serie if ch.isdigit())
    if not s or len(s) > 5:
        raise DpsInvalida("série da DPS deve ter de 1 a 5 dígitos")
    if numero < 1 or numero > 10 ** 15 - 1:
        raise DpsInvalida("número da DPS fora do intervalo")
    return f"DPS{codigo_municipio:0>7}{tp}{doc:0>14}{int(s):05d}{numero:015d}"


def _el(pai: etree._Element, tag: str, texto: str | None = None) -> etree._Element:
    e = etree.SubElement(pai, f"{{{NS}}}{tag}")
    if texto is not None:
        e.text = texto
    return e


def _opc(pai: etree._Element, tag: str, texto: str | None) -> None:
    if texto not in (None, ""):
        _el(pai, tag, texto)


def _pessoa(pai: etree._Element, tag: str, p, *, com_im: bool = True) -> etree._Element:
    """`toma`/`interm` (TCInfoPessoa): identificação (CNPJ/CPF/NIF/cNaoNIF), IM,
    nome, endereço nacional ou no exterior, fone e e-mail — na ordem do XSD.
    `dest` (TCRTCInfoDest, do grupo IBSCBS) tem o mesmo desenho **sem** IM."""
    el = _el(pai, tag)
    _el(el, p.tipo, p.identificador)
    if com_im:
        _opc(el, "IM", p.inscricao_municipal)
    _el(el, "xNome", p.nome)
    if p.endereco is not None:
        en = p.endereco
        end = _el(el, "end")
        if en.exterior:
            ext = _el(end, "endExt")
            _el(ext, "cPais", en.pais)
            _el(ext, "cEndPost", en.codigo_postal)
            _el(ext, "xCidade", en.cidade)
            _el(ext, "xEstProvReg", en.estado)
        else:
            nac = _el(end, "endNac")
            _el(nac, "cMun", en.codigo_municipio)
            _el(nac, "CEP", en.cep)
        _el(end, "xLgr", en.logradouro)
        _el(end, "nro", en.numero)
        _opc(end, "xCpl", en.complemento)
        _el(end, "xBairro", en.bairro)
    _opc(el, "fone", p.telefone)
    _opc(el, "email", p.email)
    return el


def _endereco_simples(end: etree._Element, eo) -> None:
    """TCEnderObraEvento (obra e imóvel): CEP + logradouro, sem município."""
    _el(end, "CEP", eo.cep)
    _el(end, "xLgr", eo.logradouro)
    _el(end, "nro", eo.numero)
    _opc(end, "xCpl", eo.complemento)
    _el(end, "xBairro", eo.bairro)


def _data_hora(dt: datetime) -> str:
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=UTC)
    return dt.astimezone(FUSO_BR).isoformat(timespec="seconds")


def montar_dps(pedido: PedidoEmissao, prestador: Prestador, *, ambiente: str, serie: str,
               numero: int, versao_aplicativo: str, emitido_em: datetime | None = None,
               validar: bool = True) -> tuple[bytes, str]:
    """Devolve (xml_sem_assinatura, id_dps). Levanta DpsInvalida/XsdInvalido."""
    if ambiente not in AMBIENTE_TP_AMB:
        raise DpsInvalida(f"ambiente desconhecido: {ambiente}")
    if not prestador.codigo_municipio or len(prestador.codigo_municipio) != 7:
        raise DpsInvalida("prestador sem código IBGE do município (7 dígitos)")
    emitido_em = emitido_em or datetime.now(UTC)
    competencia: date = pedido.competencia or emitido_em.astimezone(FUSO_BR).date()
    ident = id_dps(prestador.codigo_municipio, prestador.cnpj, serie, numero)

    raiz = etree.Element(f"{{{NS}}}DPS", nsmap={None: NS}, versao=VERSAO_DPS)
    inf = etree.SubElement(raiz, f"{{{NS}}}infDPS", Id=ident)
    _el(inf, "tpAmb", AMBIENTE_TP_AMB[ambiente])
    _el(inf, "dhEmi", _data_hora(emitido_em))
    _el(inf, "verAplic", versao_aplicativo[:20])
    _el(inf, "serie", f"{int(''.join(ch for ch in serie if ch.isdigit())):05d}")
    _el(inf, "nDPS", str(int(numero)))
    _el(inf, "dCompet", competencia.isoformat())
    _el(inf, "tpEmit", "1")                      # emitida pelo prestador
    _el(inf, "cLocEmi", prestador.codigo_municipio)

    if pedido.substituicao is not None:
        sub = _el(inf, "subst")
        _el(sub, "chSubstda", pedido.substituicao.chave_substituida)
        _el(sub, "cMotivo", pedido.substituicao.motivo)
        _opc(sub, "xMotivo", pedido.substituicao.descricao_motivo)

    # ---- prestador ----
    prest = _el(inf, "prest")
    _el(prest, "CNPJ" if len(prestador.cnpj) == 14 else "CPF", prestador.cnpj)
    _opc(prest, "IM", prestador.inscricao_municipal)
    _opc(prest, "fone", prestador.telefone)
    _opc(prest, "email", prestador.email)
    reg = _el(prest, "regTrib")
    op = OP_SIMP_NAC.get((prestador.regime or "").lower(), "1")
    _el(reg, "opSimpNac", op)
    if op == "3":
        # NFS-e reais do Emissor Nacional trazem sempre regApTribSN para ME/EPP; 1 = tudo pelo SN
        _el(reg, "regApTribSN", prestador.regime_apuracao_sn
            if prestador.regime_apuracao_sn in ("1", "2", "3") else "1")
    # o regime especial pode ser informado por nota (Emissor Nacional); o padrão é o do cadastro
    _el(reg, "regEspTrib", pedido.tributacao_municipal.regime_especial or prestador.regime_especial or "0")

    # ---- tomador / intermediário (TCInfoPessoa) ----
    if pedido.tomador is not None:
        _pessoa(inf, "toma", pedido.tomador)
    if pedido.intermediario is not None:
        _pessoa(inf, "interm", pedido.intermediario)

    # ---- serviço ----
    sv = pedido.servico
    serv = _el(inf, "serv")
    loc = _el(serv, "locPrest")
    if sv.pais_prestacao:
        _el(loc, "cPaisPrestacao", sv.pais_prestacao)
    else:
        _el(loc, "cLocPrestacao", sv.municipio_prestacao or prestador.codigo_municipio)
    cserv = _el(serv, "cServ")
    _el(cserv, "cTribNac", sv.codigo_tributacao_nacional)
    _opc(cserv, "cTribMun", sv.codigo_tributacao_municipal)
    _el(cserv, "xDescServ", sv.descricao)
    _opc(cserv, "cNBS", sv.nbs)
    _opc(cserv, "cIntContrib", sv.codigo_interno)
    if sv.comercio_exterior is not None:
        ce = sv.comercio_exterior
        cx = _el(serv, "comExt")
        _el(cx, "mdPrestacao", ce.modo_prestacao)
        _el(cx, "vincPrest", ce.vinculo)
        _el(cx, "tpMoeda", ce.moeda)
        _el(cx, "vServMoeda", dec(ce.valor_moeda))
        _el(cx, "mecAFComexP", ce.mecanismo_prestador)
        _el(cx, "mecAFComexT", ce.mecanismo_tomador)
        _el(cx, "movTempBens", ce.movimentacao_bens)
        _opc(cx, "nDI", ce.numero_di)
        _opc(cx, "nRE", ce.numero_re)
        _el(cx, "mdic", ce.enviar_mdic)
    if sv.obra is not None:
        ob = _el(serv, "obra")
        _opc(ob, "inscImobFisc", sv.obra.inscricao_imobiliaria)
        if sv.obra.codigo_obra:
            _el(ob, "cObra", sv.obra.codigo_obra)
        elif sv.obra.cib:
            _el(ob, "cCIB", sv.obra.cib)
        else:
            _endereco_simples(_el(ob, "end"), sv.obra.endereco)
    if (sv.responsabilidade_tecnica or sv.documento_referencia or sv.informacoes_complementares
            or sv.numero_pedido):
        ic = _el(serv, "infoCompl")
        _opc(ic, "idDocTec", sv.responsabilidade_tecnica)
        _opc(ic, "docRef", sv.documento_referencia)
        _opc(ic, "xPed", sv.numero_pedido)
        if sv.numero_pedido and sv.itens_pedido:
            gp = _el(ic, "gItemPed")
            for item in sv.itens_pedido:
                _el(gp, "xItemPed", item)
        _opc(ic, "xInfComp", sv.informacoes_complementares)

    # ---- valores ----
    v = pedido.valores
    valores = _el(inf, "valores")
    vsp = _el(valores, "vServPrest")
    if v.valor_recebido is not None:
        _el(vsp, "vReceb", dec(v.valor_recebido))
    _el(vsp, "vServ", dec(v.valor_servico))
    if v.desconto_incondicionado or v.desconto_condicionado:
        desc = _el(valores, "vDescCondIncond")
        if v.desconto_incondicionado:
            _el(desc, "vDescIncond", dec(v.desconto_incondicionado))
        if v.desconto_condicionado:
            _el(desc, "vDescCond", dec(v.desconto_condicionado))
    if v.deducao_valor is not None or v.deducao_percentual is not None or v.deducao_documentos:
        ded = _el(valores, "vDedRed")
        if v.deducao_percentual is not None:
            _el(ded, "pDR", dec(v.deducao_percentual))
        elif v.deducao_valor is not None:
            _el(ded, "vDR", dec(v.deducao_valor))
        else:
            docs = _el(ded, "documentos")
            for d in v.deducao_documentos:
                dd = _el(docs, "docDedRed")
                if d.tipo_documento == "nfse":
                    _el(dd, "chNFSe", d.chave)
                elif d.tipo_documento == "nfe":
                    _el(dd, "chNFe", d.chave)
                elif d.tipo_documento == "nfse_municipal":
                    m = _el(dd, "NFSeMun")
                    _el(m, "cMunNFSeMun", d.municipio)
                    _el(m, "nNFSeMun", d.numero.zfill(15))
                    _el(m, "cVerifNFSeMun", d.codigo_verificacao)
                elif d.tipo_documento == "nf_nfs":
                    m = _el(dd, "NFNFS")
                    _el(m, "nNFS", d.numero.zfill(7))
                    _el(m, "modNFS", d.modelo.zfill(15))
                    _el(m, "serieNFS", d.serie)
                elif d.tipo_documento == "fiscal":
                    _el(dd, "nDocFisc", d.numero)
                else:
                    _el(dd, "nDoc", d.numero)
                _el(dd, "tpDedRed", d.tipo_deducao)
                _opc(dd, "xDescOutDed", d.descricao_outras)
                _el(dd, "dtEmiDoc", d.data_emissao.isoformat())
                _el(dd, "vDedutivelRedutivel", dec(d.valor_dedutivel))
                _el(dd, "vDeducaoReducao", dec(d.valor_deducao))
                if d.fornecedor is not None:
                    _pessoa(dd, "fornec", d.fornecedor)

    trib = _el(valores, "trib")
    tm = pedido.tributacao_municipal
    tmun = _el(trib, "tribMun")
    _el(tmun, "tribISSQN", tm.tributacao_issqn)
    _opc(tmun, "cPaisResult", tm.pais_resultado)
    _opc(tmun, "tpImunidade", tm.tipo_imunidade)
    if tm.exigibilidade_suspensa is not None:
        ex = _el(tmun, "exigSusp")
        _el(ex, "tpSusp", tm.exigibilidade_suspensa.tipo)
        _el(ex, "nProcesso", tm.exigibilidade_suspensa.processo)
    if tm.beneficio_municipal is not None:
        bm = _el(tmun, "BM")
        _el(bm, "nBM", tm.beneficio_municipal.numero)
        if tm.beneficio_municipal.reducao_valor is not None:
            _el(bm, "vRedBCBM", dec(tm.beneficio_municipal.reducao_valor))
        elif tm.beneficio_municipal.reducao_percentual is not None:
            _el(bm, "pRedBCBM", dec(tm.beneficio_municipal.reducao_percentual))
    _el(tmun, "tpRetISSQN", tm.tipo_retencao_issqn)
    if tm.aliquota is not None:
        _el(tmun, "pAliq", dec(tm.aliquota))

    tf = pedido.tributacao_federal
    if tf is not None and not tf.vazia():
        tfed = _el(trib, "tribFed")
        if tf.pis_cofins is not None:
            pc = tf.pis_cofins
            p = _el(tfed, "piscofins")
            _el(p, "CST", pc.cst)
            for tag, val in (("vBCPisCofins", pc.base_calculo), ("pAliqPis", pc.aliquota_pis),
                             ("pAliqCofins", pc.aliquota_cofins), ("vPis", pc.valor_pis),
                             ("vCofins", pc.valor_cofins)):
                if val is not None:
                    _el(p, tag, dec(val))
            _opc(p, "tpRetPisCofins", pc.tipo_retencao)
        for tag, val in (("vRetCP", tf.retencao_inss), ("vRetIRRF", tf.retencao_irrf),
                         ("vRetCSLL", tf.retencao_csll)):
            if val is not None:
                _el(tfed, tag, dec(val))

    tt = pedido.total_tributos
    tot = _el(trib, "totTrib")
    if tt.modo == "valores":
        g = _el(tot, "vTotTrib")
        _el(g, "vTotTribFed", dec(tt.federal))
        _el(g, "vTotTribEst", dec(tt.estadual))
        _el(g, "vTotTribMun", dec(tt.municipal))
    elif tt.modo == "percentuais":
        g = _el(tot, "pTotTrib")
        _el(g, "pTotTribFed", dec(tt.federal))
        _el(g, "pTotTribEst", dec(tt.estadual))
        _el(g, "pTotTribMun", dec(tt.municipal))
    elif tt.modo == "percentual_sn":
        _el(tot, "pTotTribSN", dec(tt.percentual_sn))
    else:
        _el(tot, "indTotTrib", "0")

    # IBSCBS é o último elemento de infDPS no XSD (depois de valores); opcional
    if pedido.ibscbs is not None:
        ib = pedido.ibscbs
        g = _el(inf, "IBSCBS")
        _el(g, "finNFSe", "0")                       # TSRTCFinNFSe só admite 0 (regular)
        _opc(g, "indFinal", ib.ind_final)
        _el(g, "cIndOp", ib.cind_op)
        _opc(g, "tpOper", ib.tipo_operacao)
        if ib.nfse_referenciadas:
            ref = _el(g, "gRefNFSe")
            for chave in ib.nfse_referenciadas:
                _el(ref, "refNFSe", chave)
        _opc(g, "tpEnteGov", ib.tipo_ente_governamental)
        _el(g, "indDest", ib.ind_dest)
        if ib.ind_dest == "1" and ib.destinatario is not None:
            _pessoa(g, "dest", ib.destinatario, com_im=False)
        if ib.imovel is not None:
            im = _el(g, "imovel")
            _opc(im, "inscImobFisc", ib.imovel.inscricao_imobiliaria)
            if ib.imovel.cib:
                _el(im, "cCIB", ib.imovel.cib)
            else:
                _endereco_simples(_el(im, "end"), ib.imovel.endereco)
        vals = _el(g, "valores")
        if ib.reembolsos:
            gr = _el(vals, "gReeRepRes")
            for d in ib.reembolsos:
                doc = _el(gr, "documentos")
                if d.tipo_documento == "dfe":
                    df = _el(doc, "dFeNacional")
                    _el(df, "tipoChaveDFe", d.tipo_chave)
                    _opc(df, "xTipoChaveDFe", d.descricao_chave)
                    _el(df, "chaveDFe", d.chave)
                elif d.tipo_documento == "fiscal":
                    f = _el(doc, "docFiscalOutro")
                    _el(f, "cMunDocFiscal", d.municipio)
                    _el(f, "nDocFiscal", d.numero)
                    _el(f, "xDocFiscal", d.descricao)
                else:
                    o = _el(doc, "docOutro")
                    _el(o, "nDoc", d.numero)
                    _el(o, "xDoc", d.descricao)
                if d.fornecedor is not None:            # TCRTCListaDocFornec: só identificação e nome
                    fo = _el(doc, "fornec")
                    _el(fo, d.fornecedor.tipo, d.fornecedor.identificador)
                    _el(fo, "xNome", d.fornecedor.nome[:150])
                _el(doc, "dtEmiDoc", d.data_emissao.isoformat())
                _el(doc, "dtCompDoc", d.data_competencia.isoformat())
                _el(doc, "tpReeRepRes", d.tipo)
                _opc(doc, "xTpReeRepRes", d.descricao_tipo)
                _el(doc, "vlrReeRepRes", dec(d.valor))
        trib_ib = _el(vals, "trib")
        gi = _el(trib_ib, "gIBSCBS")
        _el(gi, "CST", ib.cst)
        _el(gi, "cClassTrib", ib.cclass_trib)

    xml = etree.tostring(raiz, xml_declaration=True, encoding="UTF-8")
    if validar:
        validacao.validar_xsd(xml, "DPS", VERSAO_DPS)
    return xml, ident


def id_da_dps(xml: bytes) -> str:
    """Lê o atributo Id de infDPS de um XML de DPS."""
    raiz = etree.fromstring(xml)
    inf = raiz.find(f"{{{NS}}}infDPS")
    if inf is None or not inf.get("Id"):
        raise DpsInvalida("XML sem infDPS/@Id")
    return inf.get("Id")
