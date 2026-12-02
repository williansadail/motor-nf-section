"""Documentos fiscais indexados: NFS-e, eventos, arquivos do storage e o
monitor de eventos das notas emitidas por nós."""
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import (
    Boolean,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Numeric,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from ..db import Base
from ._base import CriadoEm, TimestampOpc

SITUACOES = ("autorizada", "cancelada", "substituida")
ORIGENS = ("dfe", "emissao_propria", "sefin", "adn_chave", "propria", "reindex")


class Nfse(Base):
    __tablename__ = "nfse"
    __table_args__ = (
        # índices SEPARADOS: cada filtro de data opera de forma independente (RF11)
        Index("ix_nfse_data_emissao", "data_emissao"),
        Index("ix_nfse_data_competencia", "data_competencia"),
        Index("ix_nfse_empresa_situacao", "empresa_id", "situacao"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    chave_acesso: Mapped[str] = mapped_column(String(50), unique=True)
    empresa_id: Mapped[int] = mapped_column(ForeignKey("empresas.id"), index=True)
    # identificação
    numero: Mapped[str | None] = mapped_column(String(20))
    numero_dfse: Mapped[str | None] = mapped_column(String(20))
    situacao: Mapped[str] = mapped_column(String(15), default="autorizada", index=True)
    ambiente: Mapped[str] = mapped_column(String(20), default="producao", index=True)
    origem: Mapped[str] = mapped_column(String(20), default="dfe")
    ambiente_gerador: Mapped[str | None] = mapped_column(String(10))
    tipo_emissao: Mapped[str | None] = mapped_column(String(10))
    processo_emissao: Mapped[str | None] = mapped_column(String(10))
    versao_aplicativo: Mapped[str | None] = mapped_column(String(30))
    data_processamento: Mapped[date | None] = mapped_column(Date)
    xml_versao: Mapped[str | None] = mapped_column(String(5))
    # DPS
    serie_dps: Mapped[str | None] = mapped_column(String(10))
    numero_dps: Mapped[str | None] = mapped_column(String(20))
    ator: Mapped[str | None] = mapped_column(String(15))   # prestador | tomador | intermediario | None
    data_emissao: Mapped[date] = mapped_column(Date)
    data_competencia: Mapped[date] = mapped_column(Date)
    competencia_inferida: Mapped[bool] = mapped_column(Boolean, default=False)
    tipo_emitente: Mapped[str | None] = mapped_column(String(10))
    municipio_emissao: Mapped[str | None] = mapped_column(String(20))
    # prestador
    prestador_cnpj: Mapped[str | None] = mapped_column(String(14), index=True)
    prestador_im: Mapped[str | None] = mapped_column(String(20))
    prestador_nome: Mapped[str | None] = mapped_column(String(255))
    prestador_fantasia: Mapped[str | None] = mapped_column(String(255))
    prestador_municipio: Mapped[str | None] = mapped_column(String(20))
    prestador_uf: Mapped[str | None] = mapped_column(String(10))
    prestador_fone: Mapped[str | None] = mapped_column(String(20))
    prestador_email: Mapped[str | None] = mapped_column(String(120))
    prestador_simples: Mapped[str | None] = mapped_column(String(10))
    prestador_reg_esp: Mapped[str | None] = mapped_column(String(10))
    # tomador
    tomador_doc: Mapped[str | None] = mapped_column(String(20), index=True)
    tomador_im: Mapped[str | None] = mapped_column(String(20))
    tomador_nome: Mapped[str | None] = mapped_column(String(255))
    tomador_municipio: Mapped[str | None] = mapped_column(String(20))
    tomador_uf: Mapped[str | None] = mapped_column(String(10))
    tomador_fone: Mapped[str | None] = mapped_column(String(20))
    tomador_email: Mapped[str | None] = mapped_column(String(120))
    # intermediário
    interm_doc: Mapped[str | None] = mapped_column(String(20))
    interm_nome: Mapped[str | None] = mapped_column(String(255))
    # serviço
    municipio_prestacao: Mapped[str | None] = mapped_column(String(20))
    pais_prestacao: Mapped[str | None] = mapped_column(String(10))
    codigo_servico: Mapped[str | None] = mapped_column(String(15))
    codigo_servico_municipal: Mapped[str | None] = mapped_column(String(20))
    nbs: Mapped[str | None] = mapped_column(String(12))
    discriminacao: Mapped[str | None] = mapped_column(Text)
    codigo_interno: Mapped[str | None] = mapped_column(String(60))
    # valores / ISSQN
    valor_recebido: Mapped[Decimal | None] = mapped_column(Numeric(15, 2))
    valor_servico: Mapped[Decimal | None] = mapped_column(Numeric(15, 2))
    descontos: Mapped[Decimal | None] = mapped_column(Numeric(15, 2))
    deducoes: Mapped[Decimal | None] = mapped_column(Numeric(15, 2))
    base_calculo: Mapped[Decimal | None] = mapped_column(Numeric(15, 2))
    aliquota_iss: Mapped[Decimal | None] = mapped_column(Numeric(9, 4))
    valor_iss: Mapped[Decimal | None] = mapped_column(Numeric(15, 2))
    iss_retido: Mapped[bool] = mapped_column(Boolean, default=False)
    tipo_retencao_iss: Mapped[str | None] = mapped_column(String(10))
    tributacao_issqn: Mapped[str | None] = mapped_column(String(10))
    exigibilidade: Mapped[str | None] = mapped_column(String(10))
    municipio_incidencia: Mapped[str | None] = mapped_column(String(20))
    tipo_imunidade: Mapped[str | None] = mapped_column(String(10))
    beneficio_municipal: Mapped[str | None] = mapped_column(String(30))
    # tributação federal
    cst_pis_cofins: Mapped[str | None] = mapped_column(String(10))
    bc_pis_cofins: Mapped[Decimal | None] = mapped_column(Numeric(15, 2))
    aliquota_pis: Mapped[Decimal | None] = mapped_column(Numeric(9, 4))
    aliquota_cofins: Mapped[Decimal | None] = mapped_column(Numeric(9, 4))
    valor_pis: Mapped[Decimal | None] = mapped_column(Numeric(15, 2))
    valor_cofins: Mapped[Decimal | None] = mapped_column(Numeric(15, 2))
    tipo_retencao_pis_cofins: Mapped[str | None] = mapped_column(String(10))
    retencao_inss: Mapped[Decimal | None] = mapped_column(Numeric(15, 2))
    retencao_irrf: Mapped[Decimal | None] = mapped_column(Numeric(15, 2))
    retencao_csll: Mapped[Decimal | None] = mapped_column(Numeric(15, 2))
    total_tributos: Mapped[Decimal | None] = mapped_column(Numeric(15, 2))
    # totais
    retencoes_federais: Mapped[Decimal | None] = mapped_column(Numeric(15, 2), default=0)
    total_retencoes: Mapped[Decimal | None] = mapped_column(Numeric(15, 2))
    valor_liquido: Mapped[Decimal | None] = mapped_column(Numeric(15, 2))
    # ciclo de vida
    substitui_chave: Mapped[str | None] = mapped_column(String(50))         # esta nota substitui aquela
    substituida_por_chave: Mapped[str | None] = mapped_column(String(50))   # esta nota foi substituída por
    data_situacao: Mapped[TimestampOpc]                                      # quando cancelada/substituída
    # controle
    xml_path: Mapped[str | None] = mapped_column(String(400))
    pdf_path: Mapped[str | None] = mapped_column(String(400))
    pdf_gerado_em: Mapped[TimestampOpc]
    nsu: Mapped[int | None]
    importado_em: Mapped[CriadoEm]


class EventoNfse(Base):
    """Todo evento recebido (DFe, consulta por chave, reindex) ou gerado por
    nós. `status='pendente'` = chegou antes da nota; aplicado ao indexá-la."""
    __tablename__ = "eventos_nfse"
    __table_args__ = (UniqueConstraint("chave_acesso", "tipo_evento", "n_seq_evento",
                                       name="uq_evento_chave_tipo_seq"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    chave_acesso: Mapped[str] = mapped_column(String(50), index=True)
    empresa_id: Mapped[int | None] = mapped_column(ForeignKey("empresas.id"), index=True)
    tipo_evento: Mapped[str] = mapped_column(String(6))          # código oficial: 101101, 105102...
    n_seq_evento: Mapped[int] = mapped_column(default=1)
    id_evento: Mapped[str | None] = mapped_column(String(70), unique=True)
    data_evento: Mapped[TimestampOpc]                             # dhEvento (do XML)
    data_recepcao: Mapped[CriadoEm]                               # quando chegou aqui
    origem: Mapped[str] = mapped_column(String(20))               # dfe|sefin|adn_chave|propria|reindex
    nsu: Mapped[int | None]
    xml_path: Mapped[str | None] = mapped_column(String(400))
    status: Mapped[str] = mapped_column(String(15), default="pendente", index=True)  # pendente|aplicado|ignorado
    aplicado_em: Mapped[TimestampOpc]
    detalhe: Mapped[dict | None] = mapped_column(JSONB)           # cMotivo, xMotivo, chSubstituta...


class DocumentoFiscal(Base):
    """Registro de TODO arquivo gravado no storage (XML de nota, DPS, evento,
    DANFSe) — permite auditar e reconstruir o índice a partir do disco."""
    __tablename__ = "documentos_fiscais"

    id: Mapped[int] = mapped_column(primary_key=True)
    empresa_id: Mapped[int | None] = mapped_column(ForeignKey("empresas.id"), index=True)
    chave_acesso: Mapped[str | None] = mapped_column(String(50), index=True)
    tipo: Mapped[str] = mapped_column(String(15))                 # nfse|dps|evento|danfse
    versao_layout: Mapped[str | None] = mapped_column(String(5))
    ambiente: Mapped[str] = mapped_column(String(20), default="producao")
    caminho: Mapped[str] = mapped_column(String(400), unique=True)
    sha256: Mapped[str] = mapped_column(String(64))
    tamanho: Mapped[int]
    origem: Mapped[str | None] = mapped_column(String(20))
    criado_em: Mapped[CriadoEm]


class MonitorEvento(Base):
    """Polling de eventos por chave para notas emitidas por nós (o DFe do ADN
    não distribui os próprios documentos emitidos)."""
    __tablename__ = "monitor_eventos"

    chave_acesso: Mapped[str] = mapped_column(String(50), primary_key=True)
    empresa_id: Mapped[int] = mapped_column(ForeignKey("empresas.id"), index=True)
    ambiente: Mapped[str] = mapped_column(String(20))
    proxima_consulta: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    tentativas: Mapped[int] = mapped_column(default=0)
    ultimo_n_eventos: Mapped[int] = mapped_column(default=0)
    ultima_consulta_em: Mapped[TimestampOpc]
    encerrado_em: Mapped[TimestampOpc]
    motivo_encerramento: Mapped[str | None] = mapped_column(String(60))
