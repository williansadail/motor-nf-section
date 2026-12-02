"""Pedido de emissão — o contrato de entrada de TODOS os canais (painel, API v1,
futuros). É o que fica gravado em `solicitacoes_emissao.payload` e o que
`fiscal/dps.py` transforma no XML da DPS 1.01.

Valores são Decimal (nunca float) e já chegam normalizados: documentos só com
dígitos, código de tributação nacional com 6 dígitos, competência como data.
"""
from datetime import date
from decimal import Decimal

from pydantic import BaseModel, Field, field_validator, model_validator

D0 = Decimal("0")


def _digitos(v: str | None) -> str:
    return "".join(ch for ch in (v or "") if ch.isdigit())


def _texto(v: str | None) -> str | None:
    v = (v or "").strip()
    return v or None


def _pais_iso(v: str | None) -> str | None:
    v = (v or "").strip().upper() or None
    if v is not None and (len(v) != 2 or not v.isalpha()):
        raise ValueError("país deve ser a sigla ISO de 2 letras")
    return v


class Endereco(BaseModel):
    """`end` de tomador/intermediário: nacional (`endNac`: município IBGE + CEP) ou
    no exterior (`endExt`: país, código postal, cidade, estado/província)."""
    logradouro: str = Field(min_length=1, max_length=255)
    numero: str = Field(min_length=1, max_length=60)
    complemento: str | None = Field(default=None, max_length=156)
    bairro: str = Field(min_length=1, max_length=60)
    codigo_municipio: str | None = None   # IBGE, 7 dígitos (Brasil)
    cep: str | None = None                # 8 dígitos (Brasil)
    pais: str | None = None               # ISO2 ≠ BR → endereço no exterior
    codigo_postal: str | None = Field(default=None, max_length=11)
    cidade: str | None = Field(default=None, max_length=60)
    estado: str | None = Field(default=None, max_length=60)    # xEstProvReg

    @field_validator("codigo_municipio")
    @classmethod
    def _mun(cls, v):
        d = _digitos(v)
        if not d:
            return None
        if len(d) != 7:
            raise ValueError("código IBGE do município deve ter 7 dígitos")
        return d

    @field_validator("cep")
    @classmethod
    def _cep(cls, v):
        d = _digitos(v)
        if not d:
            return None
        if len(d) != 8:
            raise ValueError("CEP deve ter 8 dígitos")
        return d

    @field_validator("pais")
    @classmethod
    def _pais(cls, v):
        v = _pais_iso(v)
        return None if v == "BR" else v

    @field_validator("complemento", "codigo_postal", "cidade", "estado", mode="before")
    @classmethod
    def _opc(cls, v):
        return _texto(v)

    @property
    def exterior(self) -> bool:
        return self.pais is not None

    @model_validator(mode="after")
    def _coerencia(self):
        if self.exterior:
            if not (self.codigo_postal and self.cidade and self.estado):
                raise ValueError("endereço no exterior exige código postal, cidade e estado/província")
        elif not (self.codigo_municipio and self.cep):
            raise ValueError("endereço nacional exige município IBGE e CEP")
        return self


class Tomador(BaseModel):
    """Tomador ou intermediário (TCInfoPessoa). Identificação: CPF/CNPJ (Brasil) ou,
    no exterior, NIF — ou o motivo de não ter NIF (0 não informado, 1 dispensado,
    2 não exigido)."""
    documento: str | None = None   # CNPJ (14) ou CPF (11)
    nif: str | None = Field(default=None, max_length=40)
    motivo_sem_nif: str | None = None    # cNaoNIF
    nome: str = Field(min_length=1, max_length=300)
    inscricao_municipal: str | None = Field(default=None, max_length=15)
    email: str | None = Field(default=None, max_length=80)
    telefone: str | None = None
    endereco: Endereco | None = None

    @field_validator("documento")
    @classmethod
    def _doc(cls, v):
        d = _digitos(v)
        if not d:
            return None
        if len(d) not in (11, 14):
            raise ValueError("documento do tomador deve ser CPF (11) ou CNPJ (14)")
        return d

    @field_validator("nif", mode="before")
    @classmethod
    def _nif(cls, v):
        return _texto(v)

    @field_validator("motivo_sem_nif", mode="before")
    @classmethod
    def _nao_nif(cls, v):
        v = _texto(v)
        if v == "0":
            # E0226/E0286: o valor 0 ("não informado na nota de origem") só existe para
            # notas compartilhadas pelos municípios; na emissão o SEFIN rejeita
            raise ValueError("motivo de ausência do NIF deve ser 1 (dispensado) ou 2 (não exigido); "
                             "0 não é aceito na emissão")
        if v is not None and v not in ("1", "2"):
            raise ValueError("motivo de ausência do NIF deve ser 1 ou 2")
        return v

    @model_validator(mode="after")
    def _identificacao(self):
        n = sum(x is not None for x in (self.documento, self.nif, self.motivo_sem_nif))
        if n != 1:
            raise ValueError("identifique a pessoa por CPF/CNPJ, por NIF ou pelo motivo de não ter NIF (um só)")
        return self

    @field_validator("telefone")
    @classmethod
    def _fone(cls, v):
        d = _digitos(v)
        if not d:
            return None
        if not 6 <= len(d) <= 20:
            raise ValueError("telefone deve ter de 6 a 20 dígitos (DDD + número)")
        return d

    @field_validator("inscricao_municipal", "email", mode="before")
    @classmethod
    def _opc(cls, v):
        return _texto(v)

    @property
    def tipo(self) -> str:
        if self.documento is not None:
            return "CNPJ" if len(self.documento) == 14 else "CPF"
        return "NIF" if self.nif is not None else "cNaoNIF"

    @property
    def identificador(self) -> str:
        return self.documento or self.nif or self.motivo_sem_nif


class EnderecoSimples(BaseModel):
    """Endereço de obra/evento (TCEnderObraEvento): CEP + logradouro, sem município."""
    cep: str
    logradouro: str = Field(min_length=1, max_length=255)
    numero: str = Field(min_length=1, max_length=60)
    complemento: str | None = Field(default=None, max_length=156)
    bairro: str = Field(min_length=1, max_length=60)

    @field_validator("cep")
    @classmethod
    def _cep(cls, v):
        d = _digitos(v)
        if len(d) != 8:
            raise ValueError("CEP da obra deve ter 8 dígitos")
        return d

    @field_validator("complemento", mode="before")
    @classmethod
    def _cpl(cls, v):
        return _texto(v)


class Obra(BaseModel):
    """`serv/obra` — serviços de construção civil (07.02, 07.05 etc.): identifica a
    obra por código municipal, CIB ou endereço (exatamente um)."""
    inscricao_imobiliaria: str | None = Field(default=None, max_length=30)   # inscImobFisc
    codigo_obra: str | None = Field(default=None, max_length=30)             # cObra
    cib: str | None = None                                                    # cCIB
    endereco: EnderecoSimples | None = None

    @field_validator("inscricao_imobiliaria", "codigo_obra", "cib", mode="before")
    @classmethod
    def _opc(cls, v):
        return _texto(v)

    @model_validator(mode="after")
    def _um_identificador(self):
        n = sum(x is not None for x in (self.codigo_obra, self.cib, self.endereco))
        if n != 1:
            raise ValueError("obra: informe exatamente um entre código da obra, CIB ou endereço")
        return self


MODOS_PRESTACAO = ("0", "1", "2", "3", "4")          # TSModoPrestacao
VINCULOS_PRESTACAO = ("0", "1", "2", "3", "4", "5", "6", "9")   # TSVincPrest
MECANISMOS_PRESTADOR = tuple(f"{i:02d}" for i in range(0, 9))    # TSMecAFComExPrest 00..08
MECANISMOS_TOMADOR = tuple(f"{i:02d}" for i in range(0, 27))     # TSMecAFComExToma 00..26
MOVIMENTACOES_BENS = ("0", "1", "2", "3")            # TSMovTempBens


class ComercioExterior(BaseModel):
    """`serv/comExt` — obrigatório em exportação de serviço (E0330: tribISSQN=3,
    tomador ou intermediário no exterior, ou país da prestação)."""
    modo_prestacao: str                       # mdPrestacao 0..4 (1 transfronteiriço, 2 consumo no Brasil…)
    vinculo: str = "0"                        # vincPrest 0 sem vínculo … 9 desconhecido
    moeda: str                                # tpMoeda: código numérico ISO 4217 (840 USD, 978 EUR)
    valor_moeda: Decimal = Field(gt=D0)       # vServMoeda
    mecanismo_prestador: str = "01"           # mecAFComexP (01 nenhum)
    mecanismo_tomador: str = "01"             # mecAFComexT (01 nenhum)
    movimentacao_bens: str = "1"              # movTempBens (1 não)
    numero_di: str | None = Field(default=None, max_length=12)   # nDI
    numero_re: str | None = Field(default=None, max_length=12)   # nRE
    enviar_mdic: str = "0"                    # mdic 0/1

    @field_validator("numero_di", "numero_re", mode="before")
    @classmethod
    def _opc(cls, v):
        return _texto(v)

    @field_validator("moeda", mode="before")
    @classmethod
    def _moeda(cls, v):
        d = _digitos(str(v) if v is not None else "")
        if len(d) != 3:
            raise ValueError("moeda deve ser o código numérico ISO 4217 de 3 dígitos (ex.: 840 = dólar)")
        return d

    @model_validator(mode="after")
    def _codigos(self):
        for nome, valor, aceitos in (("modo de prestação", self.modo_prestacao, MODOS_PRESTACAO),
                                     ("vínculo entre as partes", self.vinculo, VINCULOS_PRESTACAO),
                                     ("mecanismo de apoio do prestador", self.mecanismo_prestador, MECANISMOS_PRESTADOR),
                                     ("mecanismo de apoio do tomador", self.mecanismo_tomador, MECANISMOS_TOMADOR),
                                     ("movimentação temporária de bens", self.movimentacao_bens, MOVIMENTACOES_BENS),
                                     ("envio ao MDIC", self.enviar_mdic, ("0", "1"))):
            if valor not in aceitos:
                raise ValueError(f"comércio exterior: {nome} inválido ({valor})")
        return self


class Servico(BaseModel):
    codigo_tributacao_nacional: str            # cTribNac (6 dígitos; aceita "01.01.01")
    codigo_tributacao_municipal: str | None = Field(default=None, max_length=3)
    descricao: str = Field(min_length=1, max_length=2000)   # xDescServ
    nbs: str | None = None                      # cNBS (9 dígitos)
    codigo_interno: str | None = Field(default=None, max_length=20)   # cIntContrib
    municipio_prestacao: str | None = None      # cLocPrestacao; padrão = município da empresa
    pais_prestacao: str | None = None           # cPaisPrestacao (serviço prestado no exterior)
    comercio_exterior: ComercioExterior | None = None   # comExt (exportação de serviço)
    informacoes_complementares: str | None = Field(default=None, max_length=2000)   # xInfComp
    documento_referencia: str | None = Field(default=None, max_length=255)          # docRef
    responsabilidade_tecnica: str | None = Field(default=None, max_length=40)       # idDocTec (ART/RRT/DRT)
    numero_pedido: str | None = Field(default=None, max_length=60)                  # xPed (B2B)
    itens_pedido: list[str] = Field(default_factory=list)                           # gItemPed/xItemPed (até 99)
    obra: Obra | None = None                    # obrigatória em serviços de construção (BH: 07.02/07.05…)

    @field_validator("codigo_tributacao_nacional")
    @classmethod
    def _ctrib(cls, v):
        d = _digitos(v)
        if len(d) != 6:
            raise ValueError("código de tributação nacional deve ter 6 dígitos (ex.: 010101)")
        return d

    @field_validator("nbs")
    @classmethod
    def _nbs(cls, v):
        d = _digitos(v)
        if not d:
            return None
        if len(d) != 9:
            raise ValueError("código NBS deve ter 9 dígitos")
        return d

    @field_validator("municipio_prestacao")
    @classmethod
    def _mun(cls, v):
        d = _digitos(v)
        if not d:
            return None
        if len(d) != 7:
            raise ValueError("município da prestação deve ser o código IBGE de 7 dígitos")
        return d

    @field_validator("pais_prestacao")
    @classmethod
    def _pais(cls, v):
        v = _pais_iso(v)
        return None if v == "BR" else v

    @field_validator("codigo_tributacao_municipal", "codigo_interno", "informacoes_complementares",
                     "documento_referencia", "responsabilidade_tecnica", "numero_pedido", mode="before")
    @classmethod
    def _opc(cls, v):
        return _texto(v)

    @field_validator("itens_pedido", mode="before")
    @classmethod
    def _itens(cls, v):
        if v is None:
            return []
        if isinstance(v, str):
            v = v.split(",")
        itens = [str(x).strip() for x in v if str(x).strip()]
        if len(itens) > 99:
            raise ValueError("no máximo 99 itens do pedido")
        if any(len(x) > 60 for x in itens):
            raise ValueError("cada item do pedido tem no máximo 60 caracteres")
        return itens

    @model_validator(mode="after")
    def _local(self):
        if self.pais_prestacao and self.municipio_prestacao:
            raise ValueError("local da prestação: município IBGE OU país no exterior, não ambos")
        if self.itens_pedido and not self.numero_pedido:
            raise ValueError("itens do pedido exigem o número do pedido")
        return self


TIPOS_DEDUCAO = ("1", "2", "3", "4", "5", "6", "7", "8", "9", "99")
TIPOS_DOC_DEDUCAO = ("nfse", "nfe", "nfse_municipal", "nf_nfs", "fiscal", "nao_fiscal")


class FornecedorDeducao(Tomador):
    """`docDedRed/fornec` é um TCInfoPessoa completo (ANEXO I E0492: com CNPJ/CPF, o
    endereço nacional é obrigatório)."""


class DocumentoDeducao(BaseModel):
    """Um `docDedRed`: dedução "por documentos" (exigida por BH nos subitens 7.02,
    7.05, 9.01, 10.01-10.05, 10.08 e 17.06). `tipo_documento` escolhe o
    identificador: chave da NFS-e nacional (50), chave da NF-e (44), NFS-e
    municipal (município + número + código de verificação), NF/NFS em papel
    (número + modelo + série), outro documento fiscal ou não fiscal."""
    tipo_documento: str
    chave: str | None = None                     # chNFSe (50) | chNFe (44)
    municipio: str | None = None                 # NFSeMun/cMunNFSeMun
    numero: str | None = None                    # NFSeMun/nNFSeMun | NFNFS/nNFS | nDocFisc | nDoc
    codigo_verificacao: str | None = None        # NFSeMun/cVerifNFSeMun
    modelo: str | None = None                    # NFNFS/modNFS
    serie: str | None = None                     # NFNFS/serieNFS
    tipo_deducao: str                            # tpDedRed: 1 alimentação… 2 materiais… 8 subempreitada… 99 outras
    descricao_outras: str | None = Field(default=None, max_length=150)   # xDescOutDed (tpDedRed=99)
    data_emissao: date                           # dtEmiDoc
    valor_dedutivel: Decimal = Field(gt=D0)      # vDedutivelRedutivel (valor do documento)
    valor_deducao: Decimal = Field(gt=D0)        # vDeducaoReducao (parcela deduzida nesta nota)
    fornecedor: FornecedorDeducao | None = None

    @field_validator("chave", "municipio", "numero", "codigo_verificacao", "modelo", "serie",
                     "descricao_outras", mode="before")
    @classmethod
    def _opc(cls, v):
        return _texto(v)

    @model_validator(mode="after")
    def _coerencia(self):
        if self.tipo_documento not in TIPOS_DOC_DEDUCAO:
            raise ValueError(f"tipo de documento de dedução deve ser um de {TIPOS_DOC_DEDUCAO}")
        if self.tipo_deducao not in TIPOS_DEDUCAO:
            raise ValueError("tipo de dedução deve ser 1 a 9 ou 99")
        if self.tipo_deducao == "99" and not self.descricao_outras:
            raise ValueError("descreva a dedução quando o tipo é 99 (outras)")
        if self.valor_deducao > self.valor_dedutivel:
            raise ValueError("valor deduzido não pode superar o valor do documento")
        t = self.tipo_documento
        if t in ("nfse", "nfe"):
            d = _digitos(self.chave)
            esperado = 50 if t == "nfse" else 44
            if len(d) != esperado:
                raise ValueError(f"chave da {'NFS-e' if t == 'nfse' else 'NF-e'} deve ter {esperado} dígitos")
            self.chave = d
        elif t == "nfse_municipal":
            if len(_digitos(self.municipio)) != 7 or not _digitos(self.numero) or not self.codigo_verificacao:
                raise ValueError("NFS-e municipal exige município IBGE, número e código de verificação")
            self.municipio, self.numero = _digitos(self.municipio), _digitos(self.numero)
        elif t == "nf_nfs":
            if not _digitos(self.numero) or not _digitos(self.modelo) or not self.serie:
                raise ValueError("NF/NFS exige número, modelo e série")
            self.numero, self.modelo = _digitos(self.numero), _digitos(self.modelo)
        elif not self.numero:
            raise ValueError("informe o número do documento")
        return self


class Valores(BaseModel):
    valor_servico: Decimal = Field(gt=D0)                 # vServ
    valor_recebido: Decimal | None = Field(default=None, ge=D0)     # vReceb
    desconto_incondicionado: Decimal = Field(default=D0, ge=D0)     # vDescIncond
    desconto_condicionado: Decimal = Field(default=D0, ge=D0)       # vDescCond
    deducao_valor: Decimal | None = Field(default=None, ge=D0)      # vDedRed/vDR
    deducao_percentual: Decimal | None = Field(default=None, ge=D0, le=Decimal("100"))  # pDR
    deducao_documentos: list[DocumentoDeducao] = Field(default_factory=list)        # vDedRed/documentos

    @model_validator(mode="after")
    def _deducao(self):
        formas = sum(1 for x in (self.deducao_valor, self.deducao_percentual, self.deducao_documentos or None)
                     if x is not None)
        if formas > 1:
            raise ValueError("informe a dedução em valor, em percentual OU por documentos — só uma forma")
        if len(self.deducao_documentos) > 1000:
            raise ValueError("no máximo 1000 documentos de dedução")
        if (self.desconto_incondicionado + self.desconto_condicionado) >= self.valor_servico:
            raise ValueError("descontos devem ser menores que o valor do serviço")
        return self


class ExigibilidadeSuspensa(BaseModel):
    tipo: str            # tpSusp: 1 = decisão judicial, 2 = processo administrativo
    processo: str        # nProcesso: o XSD exige 30 dígitos — completado com zeros à esquerda

    @field_validator("processo")
    @classmethod
    def _proc(cls, v):
        d = _digitos(v)
        if not d or len(d) > 30:
            raise ValueError("número do processo deve ter de 1 a 30 dígitos (só dígitos são enviados)")
        return d.rjust(30, "0")

    @field_validator("tipo")
    @classmethod
    def _tp(cls, v):
        if v not in ("1", "2"):
            raise ValueError("tipo de suspensão deve ser 1 (judicial) ou 2 (administrativa)")
        return v


class BeneficioMunicipal(BaseModel):
    """`tribMun/BM`: identificador do benefício concedido pelo município (BH: p.ex.
    alíquota de 3% das cooperativas, ID 31062000200002 em produção)."""
    numero: str                                          # nBM
    reducao_valor: Decimal | None = Field(default=None, ge=D0)         # vRedBCBM
    reducao_percentual: Decimal | None = Field(default=None, ge=D0, le=Decimal("100"))   # pRedBCBM

    @field_validator("numero")
    @classmethod
    def _n(cls, v):
        d = _digitos(v)
        if not d:
            raise ValueError("informe o identificador do benefício municipal")
        return d

    @model_validator(mode="after")
    def _uma_reducao(self):
        if self.reducao_valor is not None and self.reducao_percentual is not None:
            raise ValueError("redução da base: valor OU percentual")
        return self


class TributacaoMunicipal(BaseModel):
    # tribISSQN: 1 tributável, 2 imunidade, 3 exportação de serviço, 4 não incidência
    tributacao_issqn: str = "1"
    # tpRetISSQN: 1 não retido, 2 retido pelo tomador, 3 retido pelo intermediário
    tipo_retencao_issqn: str = "1"
    aliquota: Decimal | None = Field(default=None, ge=D0, lt=Decimal("10"))   # pAliq (%)
    tipo_imunidade: str | None = None          # tpImunidade 0..5 (quando tribISSQN = 2)
    exigibilidade_suspensa: ExigibilidadeSuspensa | None = None
    pais_resultado: str | None = None          # cPaisResult (exportação)
    beneficio_municipal: BeneficioMunicipal | None = None
    regime_especial: str | None = None         # regEspTrib desta nota; vazio = o do cadastro da empresa

    @field_validator("tributacao_issqn")
    @classmethod
    def _trib(cls, v):
        if v not in ("1", "2", "3", "4"):
            raise ValueError("tributação do ISSQN deve ser 1, 2, 3 ou 4")
        return v

    @field_validator("tipo_retencao_issqn")
    @classmethod
    def _ret(cls, v):
        if v not in ("1", "2", "3"):
            raise ValueError("tipo de retenção do ISSQN deve ser 1, 2 ou 3")
        return v

    @field_validator("regime_especial", mode="before")
    @classmethod
    def _reg_esp(cls, v):
        v = _texto(str(v)) if v is not None else None
        if v is not None and v not in ("0", "1", "2", "3", "4", "5", "6", "9"):
            raise ValueError("regime especial deve ser 0, 1, 2, 3, 4, 5, 6 ou 9")
        return v

    @field_validator("tipo_imunidade")
    @classmethod
    def _imun(cls, v):
        v = _texto(v)
        if v is not None and v not in ("0", "1", "2", "3", "4", "5"):
            raise ValueError("tipo de imunidade deve ser de 0 a 5")
        return v

    @field_validator("pais_resultado")
    @classmethod
    def _pais(cls, v):
        v = (v or "").strip().upper() or None
        if v is not None and (len(v) != 2 or not v.isalpha()):
            raise ValueError("país do resultado deve ser a sigla ISO de 2 letras")
        return v

    @model_validator(mode="after")
    def _coerencia(self):
        if self.tributacao_issqn == "2" and self.tipo_imunidade is None:
            raise ValueError("imunidade (tribISSQN=2) exige o tipo de imunidade")
        if self.tributacao_issqn != "2" and self.tipo_imunidade is not None:
            raise ValueError("tipo de imunidade só se aplica a tribISSQN=2")
        return self


class PisCofins(BaseModel):
    cst: str                       # 2 dígitos (00, 01, 02, 03, 04, 05, 06, 07, 08, 09, 49, 99)
    base_calculo: Decimal | None = Field(default=None, ge=D0)
    aliquota_pis: Decimal | None = Field(default=None, ge=D0)
    aliquota_cofins: Decimal | None = Field(default=None, ge=D0)
    valor_pis: Decimal | None = Field(default=None, ge=D0)
    valor_cofins: Decimal | None = Field(default=None, ge=D0)
    # tpRetPisCofins: 0 PIS/COFINS/CSLL não retidos, 1 PIS/COFINS retidos, 2 PIS/COFINS não retidos,
    # 3 PIS/COFINS/CSLL retidos, 4..9 combinações (ver TSTipoRetPISCofins)
    tipo_retencao: str | None = None

    @field_validator("cst")
    @classmethod
    def _cst(cls, v):
        d = _digitos(v)
        if len(d) != 2:
            raise ValueError("CST de PIS/COFINS deve ter 2 dígitos")
        return d

    @field_validator("tipo_retencao")
    @classmethod
    def _ret(cls, v):
        v = _texto(v)
        if v is not None and v not in tuple("0123456789"):
            raise ValueError("tipo de retenção de PIS/COFINS deve ser um código de 0 a 9")
        return v


class TributacaoFederal(BaseModel):
    pis_cofins: PisCofins | None = None
    retencao_inss: Decimal | None = Field(default=None, ge=D0)     # vRetCP
    retencao_irrf: Decimal | None = Field(default=None, ge=D0)
    retencao_csll: Decimal | None = Field(default=None, ge=D0)

    def vazia(self) -> bool:
        return (self.pis_cofins is None and self.retencao_inss is None
                and self.retencao_irrf is None and self.retencao_csll is None)


class TotalTributos(BaseModel):
    """`totTrib` é obrigatório no leiaute: escolha UMA forma de informar a
    carga tributária aproximada (Lei 12.741/2012)."""
    modo: str = "nao_informar"     # nao_informar | percentual_sn | valores | percentuais
    percentual_sn: Decimal | None = Field(default=None, ge=D0, le=Decimal("99.99"))  # pTotTribSN
    federal: Decimal | None = Field(default=None, ge=D0)
    estadual: Decimal | None = Field(default=None, ge=D0)
    municipal: Decimal | None = Field(default=None, ge=D0)

    @model_validator(mode="after")
    def _coerencia(self):
        if self.modo not in ("nao_informar", "percentual_sn", "valores", "percentuais"):
            raise ValueError("modo de total de tributos inválido")
        if self.modo == "percentual_sn" and self.percentual_sn is None:
            raise ValueError("informe o percentual do Simples Nacional")
        if self.modo in ("valores", "percentuais") and None in (self.federal, self.estadual, self.municipal):
            raise ValueError("informe os três valores (federal, estadual e municipal)")
        return self


TIPOS_REEMBOLSO = ("01", "02", "03", "04", "99")           # TSRTCTpReeRepRes
TIPOS_CHAVE_DFE = {"1": 50, "2": 44, "3": 44, "9": None}   # TSRTCTipoChaveDFe → tamanho da chave (E0940)


class DocumentoReembolso(BaseModel):
    """Um documento de `IBSCBS/valores/gReeRepRes`: valor recebido por conta e ordem de
    terceiro (reembolso, repasse ou ressarcimento) que não integra a base do IBS/CBS.
    Identificado por chave do repositório nacional (NFS-e, NF-e, CT-e, outro), por
    documento fiscal fora do repositório ou por documento não fiscal."""
    tipo_documento: str                    # dfe | fiscal | nao_fiscal
    tipo_chave: str | None = None          # tipoChaveDFe: 1 NFS-e, 2 NF-e, 3 CT-e, 9 outro
    descricao_chave: str | None = Field(default=None, max_length=255)   # xTipoChaveDFe (só tipo 9)
    chave: str | None = None               # chaveDFe
    municipio: str | None = None           # cMunDocFiscal (IBGE)
    numero: str | None = Field(default=None, max_length=255)     # nDocFiscal | nDoc
    descricao: str | None = Field(default=None, max_length=255)  # xDocFiscal | xDoc
    fornecedor: Tomador | None = None      # fornec: só identificação e nome vão no XML
    data_emissao: date                     # dtEmiDoc
    data_competencia: date                 # dtCompDoc
    tipo: str                              # tpReeRepRes 01..04, 99
    descricao_tipo: str | None = Field(default=None, max_length=150)   # xTpReeRepRes (só 99)
    valor: Decimal = Field(gt=D0)          # vlrReeRepRes

    @field_validator("tipo_chave", "descricao_chave", "chave", "municipio", "numero", "descricao",
                     "descricao_tipo", mode="before")
    @classmethod
    def _opc(cls, v):
        return _texto(str(v)) if v is not None else None

    @model_validator(mode="after")
    def _coerencia(self):
        if self.tipo not in TIPOS_REEMBOLSO:
            raise ValueError("tipo de reembolso/repasse/ressarcimento deve ser 01, 02, 03, 04 ou 99")
        if (self.tipo == "99") != (self.descricao_tipo is not None):
            raise ValueError("a descrição do tipo de reembolso é obrigatória com o tipo 99 e proibida nos demais")
        if self.data_emissao < self.data_competencia:
            raise ValueError("data de emissão do documento deve ser igual ou posterior à competência")
        t = self.tipo_documento
        if t == "dfe":
            if self.tipo_chave not in TIPOS_CHAVE_DFE:
                raise ValueError("tipo da chave deve ser 1 (NFS-e), 2 (NF-e), 3 (CT-e) ou 9 (outro)")
            d = _digitos(self.chave)
            esperado = TIPOS_CHAVE_DFE[self.tipo_chave]
            if esperado and len(d) != esperado:
                raise ValueError(f"chave do documento tipo {self.tipo_chave} deve ter {esperado} dígitos")
            if not d or len(d) > 50:
                raise ValueError("chave do documento deve ter de 1 a 50 dígitos")
            self.chave = d
            if (self.tipo_chave == "9") != (self.descricao_chave is not None):
                raise ValueError("a descrição da chave só se informa (e é obrigatória) com o tipo 9")
        elif t == "fiscal":
            if len(_digitos(self.municipio)) != 7 or not self.numero or not self.descricao:
                raise ValueError("documento fiscal fora do repositório exige município IBGE, número e descrição")
            self.municipio = _digitos(self.municipio)
        elif t == "nao_fiscal":
            if not self.numero or not self.descricao:
                raise ValueError("documento não fiscal exige número e descrição")
        else:
            raise ValueError("tipo de documento deve ser dfe, fiscal ou nao_fiscal")
        return self


class Imovel(BaseModel):
    """`IBSCBS/imovel` — exigido quando o indicador de operação é de imóvel
    (020101, 020201, 020301 — E0931) e proibido nos demais (E0932): CIB ou
    endereço (exatamente um), inscrição imobiliária opcional."""
    inscricao_imobiliaria: str | None = Field(default=None, max_length=30)   # inscImobFisc
    cib: str | None = None                                                    # cCIB (7 + DV)
    endereco: EnderecoSimples | None = None

    @field_validator("inscricao_imobiliaria", "cib", mode="before")
    @classmethod
    def _opc(cls, v):
        return _texto(v)

    @model_validator(mode="after")
    def _um_identificador(self):
        if (self.cib is None) == (self.endereco is None):
            raise ValueError("imóvel: informe o CIB ou o endereço (um só)")
        if self.cib is not None and len(self.cib) != 8:
            raise ValueError("CIB deve ter 8 caracteres (7 + dígito verificador)")
        return self


TIPOS_ENTE_GOV = ("1", "2", "3", "4")       # TSRTCTpEnteGov: União, Estado, DF, Município
TIPOS_OPERACAO = ("1", "2", "3", "4", "5")  # TSRTCTpOper


class IbsCbs(BaseModel):
    """Grupo `IBSCBS` da DPS 1.01 (reforma tributária). Opcional no leiaute e,
    para o Simples Nacional, opcional na prática — mas os campos existem.

    O que decorre do pedido (CST e cClassTrib pelo `tribISSQN`/imunidade; `cIndOp`
    pelo subitem) é sugerido por `fiscal/ibscbs.sugerir`; aqui só se valida o
    formato que o XSD exige. Os códigos vêm das tabelas oficiais em `docs/oficial/`.
    Os cruzamentos com o resto do pedido (E0187/E0234, E0903–E0906, E0931/E0932)
    ficam em `fiscal/regras.py`."""
    cind_op: str                                   # cIndOp (6 dígitos, Anexo VII)
    cst: str                                       # CST (3 dígitos)
    cclass_trib: str                               # cClassTrib (6 dígitos)
    ind_dest: str = "0"                            # 0 = destinatário é o próprio tomador
    ind_final: str | None = None                   # 1 = uso ou consumo pessoal (art. 57)
    destinatario: Tomador | None = None            # dest, quando ind_dest = 1
    tipo_ente_governamental: str | None = None     # tpEnteGov (compra governamental)
    tipo_operacao: str | None = None               # tpOper (compra governamental ou 25.05/15.09/17.12/10.05)
    nfse_referenciadas: list[str] = Field(default_factory=list)   # gRefNFSe/refNFSe (tpOper 2 ou 3)
    imovel: Imovel | None = None                   # imovel (cIndOp de imóvel)
    reembolsos: list[DocumentoReembolso] = Field(default_factory=list)   # valores/gReeRepRes (até 1000)

    @field_validator("cind_op", "cclass_trib")
    @classmethod
    def _seis(cls, v):
        d = _digitos(v)
        if len(d) != 6:
            raise ValueError("deve ter 6 dígitos")
        return d

    @field_validator("tipo_ente_governamental", "tipo_operacao", mode="before")
    @classmethod
    def _codigo(cls, v, info):
        v = _texto(str(v) if v is not None else None)
        aceitos = TIPOS_ENTE_GOV if info.field_name == "tipo_ente_governamental" else TIPOS_OPERACAO
        if v is not None and v not in aceitos:
            raise ValueError(f"deve ser um de {', '.join(aceitos)}")
        return v

    @field_validator("nfse_referenciadas", mode="before")
    @classmethod
    def _chaves(cls, v):
        if v is None:
            return []
        if isinstance(v, str):
            v = v.replace(";", ",").split(",")
        chaves = []
        for x in v:
            d = _digitos(str(x))
            if not d:
                continue
            if len(d) != 50:
                raise ValueError("chave de NFS-e referenciada deve ter 50 dígitos")
            chaves.append(d)
        if len(chaves) > 99:
            raise ValueError("no máximo 99 NFS-e referenciadas")
        return chaves

    @field_validator("cst")
    @classmethod
    def _tres(cls, v):
        d = _digitos(v)
        if len(d) != 3:
            raise ValueError("CST deve ter 3 dígitos")
        return d

    @field_validator("ind_dest", "ind_final")
    @classmethod
    def _bit(cls, v):
        if v is None:
            return v
        v = str(v).strip()
        if v not in ("0", "1"):
            raise ValueError("deve ser 0 ou 1")
        return v

    @model_validator(mode="after")
    def _dest(self):
        if len(self.reembolsos) > 1000:
            raise ValueError("no máximo 1000 documentos de reembolso/repasse/ressarcimento")
        if self.ind_dest == "1" and self.destinatario is None:
            raise ValueError("ind_dest = 1 exige o destinatário da operação")
        if self.ind_dest == "0":
            self.destinatario = None
        return self


class Substituicao(BaseModel):
    chave_substituida: str
    motivo: str                    # cMotivo: 1 desenvolvimento de sistema, 2 erro de preenchimento…
    descricao_motivo: str | None = Field(default=None, max_length=255)

    @field_validator("chave_substituida")
    @classmethod
    def _ch(cls, v):
        d = _digitos(v)
        if len(d) != 50:
            raise ValueError("chave substituída deve ter 50 dígitos")
        return d


class PedidoEmissao(BaseModel):
    tomador: Tomador | None = None
    intermediario: Tomador | None = None       # `interm` — só quando há intermediação real
    servico: Servico
    valores: Valores
    tributacao_municipal: TributacaoMunicipal = Field(default_factory=TributacaoMunicipal)
    tributacao_federal: TributacaoFederal | None = None
    total_tributos: TotalTributos = Field(default_factory=TotalTributos)
    competencia: date | None = None            # dCompet; padrão = data da emissão
    substituicao: Substituicao | None = None   # F4: DPS substituta
    ibscbs: IbsCbs | None = None                # grupo IBSCBS (reforma tributária), opcional
    referencia_externa: str | None = Field(default=None, max_length=120)
    idempotency_key: str | None = Field(default=None, max_length=80)
    webhook_url: str | None = Field(default=None, max_length=400)

    @field_validator("referencia_externa", "idempotency_key", "webhook_url", mode="before")
    @classmethod
    def _opc(cls, v):
        return _texto(v)

    def como_dict(self) -> dict:
        """Forma serializável (JSONB) — Decimals como strings, datas ISO."""
        return self.model_dump(mode="json", exclude_none=True)
