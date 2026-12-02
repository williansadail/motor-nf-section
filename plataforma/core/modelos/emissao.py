"""Emissão: fila de solicitações, numeração de DPS, tentativas de emissão e
pedidos de evento (cancelamento/substituição)."""
from datetime import datetime
from uuid import UUID

from sqlalchemy import DateTime, ForeignKey, Index, String, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from ..db import Base
from ._base import AtualizadoEm, CriadoEm, TimestampOpc

STATUS_SOLICITACAO = ("recebida", "na_fila", "processando", "autorizada", "rejeitada",
                      "erro", "reconciliando", "simulada")
STATUS_EMISSAO = ("rascunho", "assinando", "enviando", "autorizada", "rejeitada",
                  "erro", "reconciliando", "simulada")
STATUS_PEDIDO_EVENTO = ("pendente", "assinando", "enviando", "registrado", "rejeitado",
                        "erro", "reconciliando")


class RascunhoEmissao(Base):
    """Preenchimento incompleto, privado ao usuário; nunca reivindicado pelo worker."""
    __tablename__ = "rascunhos_emissao"
    __table_args__ = (
        UniqueConstraint("usuario_id", "chave_cliente", name="uq_rascunho_usuario_chave"),
        Index("ix_rascunho_usuario_empresa_atualizado", "usuario_id", "empresa_id", "atualizado_em"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    usuario_id: Mapped[int] = mapped_column(ForeignKey("usuarios.id"))
    empresa_id: Mapped[int] = mapped_column(ForeignKey("empresas.id"))
    chave_cliente: Mapped[UUID]
    titulo: Mapped[str] = mapped_column(String(100))
    conteudo: Mapped[dict] = mapped_column(JSONB)
    formato: Mapped[int] = mapped_column(default=1)
    revisao: Mapped[int] = mapped_column(default=1)
    solicitacao_id: Mapped[int | None] = mapped_column(ForeignKey("solicitacoes_emissao.id"))
    arquivado_em: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), default=None)
    criado_em: Mapped[CriadoEm]
    atualizado_em: Mapped[AtualizadoEm]


class DpsSequencial(Base):
    """Numeração de DPS por (empresa, série, ambiente). Único escritor:
    emissor/numeracao.py, com SELECT ... FOR UPDATE."""
    __tablename__ = "dps_sequencial"
    __table_args__ = (UniqueConstraint("empresa_id", "serie", "ambiente",
                                       name="uq_seq_empresa_serie_ambiente"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    empresa_id: Mapped[int] = mapped_column(ForeignKey("empresas.id"))
    serie: Mapped[str] = mapped_column(String(5), default="1")
    ambiente: Mapped[str] = mapped_column(String(20))
    ultimo_numero: Mapped[int] = mapped_column(default=0)
    atualizado_em: Mapped[AtualizadoEm]


class SolicitacaoEmissao(Base):
    """Entrada única da fila. Qualquer canal (painel, API v1, WhatsApp) só
    insere aqui; quem processa é o worker. O status espelha o desfecho para o
    canal que pediu."""
    __tablename__ = "solicitacoes_emissao"
    __table_args__ = (UniqueConstraint("empresa_id", "idempotency_key",
                                       name="uq_solicitacao_idempotencia"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    canal: Mapped[str] = mapped_column(String(20), default="painel")
    empresa_id: Mapped[int] = mapped_column(ForeignKey("empresas.id"), index=True)
    api_key_id: Mapped[int | None] = mapped_column(ForeignKey("api_keys.id"))
    usuario_id: Mapped[int | None] = mapped_column(ForeignKey("usuarios.id"))
    idempotency_key: Mapped[str | None] = mapped_column(String(80))
    referencia_externa: Mapped[str | None] = mapped_column(String(120))
    payload: Mapped[dict] = mapped_column(JSONB)
    status: Mapped[str] = mapped_column(String(15), default="na_fila", index=True)
    erro: Mapped[str | None] = mapped_column(Text)
    emissao_id: Mapped[int | None] = mapped_column(ForeignKey("emissoes.id"))
    lease_ate: Mapped[TimestampOpc]
    worker_id: Mapped[str | None] = mapped_column(String(80))
    tentativas: Mapped[int] = mapped_column(default=0)
    webhook_url: Mapped[str | None] = mapped_column(String(400))
    resultado: Mapped[dict | None] = mapped_column(JSONB)
    criado_em: Mapped[CriadoEm]
    atualizado_em: Mapped[AtualizadoEm]


class Emissao(Base):
    """UMA tentativa de emissão (fonte da verdade de "já tentei enviar isso?")."""
    __tablename__ = "emissoes"
    __table_args__ = (UniqueConstraint("empresa_id", "ambiente", "serie_dps", "numero_dps",
                                       name="uq_emissao_numeracao"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    empresa_id: Mapped[int] = mapped_column(ForeignKey("empresas.id"), index=True)
    tipo: Mapped[str] = mapped_column(String(15), default="normal")   # normal | substituta
    serie_dps: Mapped[str] = mapped_column(String(5), default="1")
    numero_dps: Mapped[int]
    id_dps: Mapped[str | None] = mapped_column(String(45))
    idempotency_key: Mapped[str | None] = mapped_column(String(80), unique=True)
    status: Mapped[str] = mapped_column(String(15), default="rascunho", index=True)
    payload: Mapped[dict | None] = mapped_column(JSONB)
    xml_dps_path: Mapped[str | None] = mapped_column(String(400))
    xml_nfse_path: Mapped[str | None] = mapped_column(String(400))
    pdf_path: Mapped[str | None] = mapped_column(String(400))
    chave_acesso: Mapped[str | None] = mapped_column(String(50), index=True)
    chave_substituida: Mapped[str | None] = mapped_column(String(50))
    ambiente: Mapped[str] = mapped_column(String(20))   # producao | producao_restrita | simulado
    mensagem_erro: Mapped[str | None] = mapped_column(Text)
    resposta_sefin: Mapped[dict | None] = mapped_column(JSONB)   # corpo bruto sem o base64
    tentativas: Mapped[int] = mapped_column(default=0)
    confirmada_em: Mapped[TimestampOpc]                 # GET /nfse/{chave} conferido
    criado_em: Mapped[CriadoEm]
    atualizado_em: Mapped[AtualizadoEm]


class EmissaoLog(Base):
    __tablename__ = "emissao_log"

    id: Mapped[int] = mapped_column(primary_key=True)
    emissao_id: Mapped[int] = mapped_column(ForeignKey("emissoes.id"), index=True)
    momento: Mapped[CriadoEm]
    fase: Mapped[str] = mapped_column(String(30))
    detalhe: Mapped[str | None] = mapped_column(Text)


class PedidoEvento(Base):
    """Cancelamento (101101) ou cancelamento por substituição (105102) pedido
    por nós; processado pelo worker como a fila de emissão."""
    __tablename__ = "pedidos_evento"

    id: Mapped[int] = mapped_column(primary_key=True)
    empresa_id: Mapped[int] = mapped_column(ForeignKey("empresas.id"), index=True)
    chave_acesso: Mapped[str] = mapped_column(String(50), index=True)
    tipo_evento: Mapped[str] = mapped_column(String(6))
    n_pedido: Mapped[int] = mapped_column(default=1)
    id_evento: Mapped[str | None] = mapped_column(String(70))
    motivo_codigo: Mapped[str | None] = mapped_column(String(5))
    motivo_texto: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(15), default="pendente", index=True)
    xml_pedido_path: Mapped[str | None] = mapped_column(String(400))
    xml_retorno_path: Mapped[str | None] = mapped_column(String(400))
    resposta: Mapped[dict | None] = mapped_column(JSONB)
    mensagem_erro: Mapped[str | None] = mapped_column(Text)
    lease_ate: Mapped[TimestampOpc]
    worker_id: Mapped[str | None] = mapped_column(String(80))
    tentativas: Mapped[int] = mapped_column(default=0)
    criado_por: Mapped[int | None] = mapped_column(ForeignKey("usuarios.id"))
    criado_em: Mapped[CriadoEm]
    atualizado_em: Mapped[AtualizadoEm]
