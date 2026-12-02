"""Configuração e captura de outras famílias de DF-e, sem alterar o emissor NFS-e."""
from datetime import datetime
from decimal import Decimal

from sqlalchemy import (
    BigInteger,
    DateTime,
    ForeignKey,
    Index,
    LargeBinary,
    Numeric,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from ..db import Base
from ._base import AtualizadoEm, CriadoEm, TimestampOpc


class EmpresaDocumentosControlados(Base):
    """Ausência significa configuração legada NFS-e; [] é pausa explícita."""
    __tablename__ = "empresa_documentos_controlados"

    empresa_id: Mapped[int] = mapped_column(ForeignKey("empresas.id"), primary_key=True)
    tipos: Mapped[list[str]] = mapped_column(JSONB)
    atualizado_em: Mapped[AtualizadoEm]


class Dfe(Base):
    __tablename__ = "dfes"
    __table_args__ = (
        UniqueConstraint("familia", "ambiente", "chave_acesso", name="uq_dfe_identidade"),
        Index("ix_dfes_familia_emissao", "familia", "data_emissao"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    familia: Mapped[str] = mapped_column(String(10))
    ambiente: Mapped[str] = mapped_column(String(20))
    chave_acesso: Mapped[str] = mapped_column(String(60))
    numero: Mapped[str | None] = mapped_column(String(20))
    serie: Mapped[str | None] = mapped_column(String(10))
    data_emissao: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    emitente_documento: Mapped[str | None] = mapped_column(String(14))
    emitente_nome: Mapped[str | None] = mapped_column(String(300))
    destinatario_documento: Mapped[str | None] = mapped_column(String(14))
    destinatario_nome: Mapped[str | None] = mapped_column(String(300))
    valor_total: Mapped[Decimal | None] = mapped_column(Numeric(18, 2))
    situacao: Mapped[str] = mapped_column(String(30), default="autorizada")
    nivel_informacao: Mapped[str] = mapped_column(String(15), default="resumo")
    versao_layout: Mapped[str | None] = mapped_column(String(15))
    criado_em: Mapped[CriadoEm]
    atualizado_em: Mapped[AtualizadoEm]


class DfeEmpresa(Base):
    __tablename__ = "dfe_empresas"
    __table_args__ = (UniqueConstraint("dfe_id", "empresa_id", "papel", name="uq_dfe_empresa_papel"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    dfe_id: Mapped[int] = mapped_column(ForeignKey("dfes.id"), index=True)
    empresa_id: Mapped[int] = mapped_column(ForeignKey("empresas.id"), index=True)
    papel: Mapped[str] = mapped_column(String(30))


class DfeEvento(Base):
    __tablename__ = "dfe_eventos"
    __table_args__ = (UniqueConstraint("empresa_id", "familia", "ambiente", "chave_acesso", "tipo", "sequencia", name="uq_dfe_evento_empresa_identidade"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    dfe_id: Mapped[int | None] = mapped_column(ForeignKey("dfes.id"), index=True)
    empresa_id: Mapped[int] = mapped_column(ForeignKey("empresas.id"), index=True)
    familia: Mapped[str] = mapped_column(String(10))
    ambiente: Mapped[str] = mapped_column(String(20))
    chave_acesso: Mapped[str] = mapped_column(String(60), index=True)
    tipo: Mapped[str] = mapped_column(String(10))
    sequencia: Mapped[int] = mapped_column(default=1)
    protocolo: Mapped[str | None] = mapped_column(String(30))
    data_evento: Mapped[TimestampOpc]
    detalhe: Mapped[dict | None] = mapped_column(JSONB)
    criado_em: Mapped[CriadoEm]


class CapturaFiscal(Base):
    """Original recebido antes do processamento, reprocessável e idempotente."""
    __tablename__ = "capturas_fiscais"
    __table_args__ = (
        UniqueConstraint("empresa_id", "fonte", "ambiente", "nsu", name="uq_captura_empresa_fonte_nsu"),
        Index("ix_captura_empresa_fonte_hash", "empresa_id", "fonte", "ambiente", "sha256"),
        Index("ix_capturas_fiscais_empresa_status", "empresa_id", "status"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    empresa_id: Mapped[int] = mapped_column(ForeignKey("empresas.id"))
    fonte: Mapped[str] = mapped_column(String(40))
    familia: Mapped[str] = mapped_column(String(10))
    ambiente: Mapped[str] = mapped_column(String(20))
    nsu: Mapped[int | None] = mapped_column(BigInteger)
    schema: Mapped[str | None] = mapped_column(String(150))
    sha256: Mapped[str] = mapped_column(String(64))
    conteudo: Mapped[bytes] = mapped_column(LargeBinary)
    codificacao: Mapped[str] = mapped_column(String(30), default="doczip_base64")
    capturado_em: Mapped[CriadoEm]
    status: Mapped[str] = mapped_column(String(20), default="pendente")
    erro: Mapped[str | None] = mapped_column(Text)
    dfe_id: Mapped[int | None] = mapped_column(ForeignKey("dfes.id"), index=True)
    evento_id: Mapped[int | None] = mapped_column(ForeignKey("dfe_eventos.id"))


class CursorFiscal(Base):
    __tablename__ = "cursores_fiscais"
    __table_args__ = (UniqueConstraint("empresa_id", "fonte", "ambiente", "documento_consultado", name="uq_cursor_fiscal_fluxo"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    empresa_id: Mapped[int] = mapped_column(ForeignKey("empresas.id"), index=True)
    fonte: Mapped[str] = mapped_column(String(40))
    ambiente: Mapped[str] = mapped_column(String(20))
    documento_consultado: Mapped[str] = mapped_column(String(14))
    ultimo_nsu: Mapped[int] = mapped_column(BigInteger, default=0)
    max_nsu: Mapped[int] = mapped_column(BigInteger, default=0)
    proxima_consulta_em: Mapped[TimestampOpc]
    ultimo_codigo: Mapped[str | None] = mapped_column(String(10))
    ultimo_erro: Mapped[str | None] = mapped_column(Text)
    ultima_consulta_em: Mapped[TimestampOpc]
    lease_token: Mapped[str | None] = mapped_column(String(64))
    lease_ate: Mapped[TimestampOpc]
    controle_consulta: Mapped[dict | None] = mapped_column(JSONB)
    atualizado_em: Mapped[AtualizadoEm]


class ConsultaFiscal(Base):
    """Intenção durável e resultado da consulta externa, separados do cursor confirmado."""
    __tablename__ = "consultas_fiscais"

    id: Mapped[int] = mapped_column(primary_key=True)
    cursor_id: Mapped[int] = mapped_column(ForeignKey("cursores_fiscais.id"), index=True)
    nsu_solicitado: Mapped[int] = mapped_column(BigInteger)
    iniciado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    respondido_em: Mapped[TimestampOpc]
    codigo_retorno: Mapped[str | None] = mapped_column(String(20))
    motivo: Mapped[str | None] = mapped_column(Text)
    nsu_retornado: Mapped[int | None] = mapped_column(BigInteger)
    max_nsu_retornado: Mapped[int | None] = mapped_column(BigInteger)
    estado: Mapped[str] = mapped_column(String(20), default="iniciada", server_default="iniciada")
    http_status: Mapped[int | None]
