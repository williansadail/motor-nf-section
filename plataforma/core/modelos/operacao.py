"""Operação: tarefas persistentes (substituem o progresso em memória do
buscador), cursor NSU, logs de sincronização, heartbeat do worker e
configurações."""
from datetime import datetime

from sqlalchemy import Boolean, DateTime, ForeignKey, String, Text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from ..db import Base
from ._base import AtualizadoEm, CriadoEm, TimestampOpc

TIPOS_TAREFA = ("sync_empresa", "sync_carteira", "sync_selecao", "reindex", "danfse_lote", "doctor", "importar_pessoas")
STATUS_TAREFA = ("pendente", "executando", "concluida", "erro", "cancelada")


class Tarefa(Base):
    __tablename__ = "tarefas"

    id: Mapped[int] = mapped_column(primary_key=True)
    tipo: Mapped[str] = mapped_column(String(30), index=True)
    parametros: Mapped[dict | None] = mapped_column(JSONB)
    status: Mapped[str] = mapped_column(String(15), default="pendente", index=True)
    progresso: Mapped[dict | None] = mapped_column(JSONB)   # fase, detalhe, lotes, notas_novas...
    cancelar_solicitado: Mapped[bool] = mapped_column(Boolean, default=False)
    worker_id: Mapped[str | None] = mapped_column(String(80))
    heartbeat_em: Mapped[TimestampOpc]
    iniciado_em: Mapped[TimestampOpc]
    fim_em: Mapped[TimestampOpc]
    resultado: Mapped[dict | None] = mapped_column(JSONB)
    erro: Mapped[str | None] = mapped_column(Text)
    criado_por: Mapped[int | None] = mapped_column(ForeignKey("usuarios.id"))
    criado_em: Mapped[CriadoEm]


class NsuCursor(Base):
    __tablename__ = "nsu_cursor"

    id: Mapped[int] = mapped_column(primary_key=True)
    empresa_id: Mapped[int] = mapped_column(ForeignKey("empresas.id"), unique=True)
    ultimo_nsu: Mapped[int] = mapped_column(default=0)
    atualizado_em: Mapped[AtualizadoEm]


class LogSync(Base):
    __tablename__ = "log_sync"

    id: Mapped[int] = mapped_column(primary_key=True)
    empresa_id: Mapped[int] = mapped_column(ForeignKey("empresas.id"), index=True)
    tarefa_id: Mapped[int | None] = mapped_column(ForeignKey("tarefas.id"))
    inicio: Mapped[CriadoEm]
    fim: Mapped[TimestampOpc]
    notas_novas: Mapped[int] = mapped_column(default=0)
    eventos: Mapped[int] = mapped_column(default=0)
    sucesso: Mapped[bool] = mapped_column(Boolean, default=False)
    erro: Mapped[str | None] = mapped_column(Text)


class WorkerHeartbeat(Base):
    __tablename__ = "worker_heartbeat"

    worker_id: Mapped[str] = mapped_column(String(80), primary_key=True)
    visto_em: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    versao: Mapped[str | None] = mapped_column(String(40))
    jobs_ativos: Mapped[dict | None] = mapped_column(JSONB)


class Configuracao(Base):
    """Chave/valor JSON: agendamento, campos padrão de exportação etc."""
    __tablename__ = "configuracoes"

    chave: Mapped[str] = mapped_column(String(60), primary_key=True)
    valor: Mapped[dict | list | None] = mapped_column(JSONB)
    atualizado_por: Mapped[int | None] = mapped_column(ForeignKey("usuarios.id"))
    atualizado_em: Mapped[AtualizadoEm]
