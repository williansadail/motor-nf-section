"""Segurança: usuários, sessões, API keys, auditoria e outbox de notificações."""
import uuid
from datetime import datetime

from sqlalchemy import Boolean, DateTime, ForeignKey, String, Text, Uuid
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from ..db import Base
from ._base import CriadoEm, TimestampOpc


class Usuario(Base):
    __tablename__ = "usuarios"

    id: Mapped[int] = mapped_column(primary_key=True)
    email: Mapped[str] = mapped_column(String(200), unique=True)
    nome: Mapped[str] = mapped_column(String(120))
    senha_hash: Mapped[str] = mapped_column(String(300))
    papel: Mapped[str] = mapped_column(String(15), default="operador")   # admin | operador
    # null = equipe Section (vê tudo); preenchido = usuário do portal de uma empresa (futuro)
    empresa_id: Mapped[int | None] = mapped_column(ForeignKey("empresas.id"))
    ativo: Mapped[bool] = mapped_column(Boolean, default=True)
    falhas_login: Mapped[int] = mapped_column(default=0)
    bloqueado_ate: Mapped[TimestampOpc]
    ultimo_login_em: Mapped[TimestampOpc]
    criado_em: Mapped[CriadoEm]


class Sessao(Base):
    __tablename__ = "sessoes"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    usuario_id: Mapped[int] = mapped_column(ForeignKey("usuarios.id"), index=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    criado_em: Mapped[CriadoEm]
    expira_em: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    ip: Mapped[str | None] = mapped_column(String(64))
    user_agent: Mapped[str | None] = mapped_column(String(300))
    revogada_em: Mapped[TimestampOpc]


class ApiKey(Base):
    __tablename__ = "api_keys"

    id: Mapped[int] = mapped_column(primary_key=True)
    empresa_id: Mapped[int] = mapped_column(ForeignKey("empresas.id"), index=True)
    nome: Mapped[str] = mapped_column(String(80))
    prefixo: Mapped[str] = mapped_column(String(8), index=True)
    chave_hash: Mapped[str] = mapped_column(String(64), unique=True)
    escopos: Mapped[list] = mapped_column(JSONB, default=list)
    ativo: Mapped[bool] = mapped_column(Boolean, default=True)
    criado_por: Mapped[int | None] = mapped_column(ForeignKey("usuarios.id"))
    criado_em: Mapped[CriadoEm]
    ultimo_uso_em: Mapped[TimestampOpc]
    revogada_em: Mapped[TimestampOpc]


class Auditoria(Base):
    __tablename__ = "auditoria"

    id: Mapped[int] = mapped_column(primary_key=True)
    quando: Mapped[CriadoEm]
    usuario_id: Mapped[int | None] = mapped_column(ForeignKey("usuarios.id"), index=True)
    api_key_id: Mapped[int | None] = mapped_column(ForeignKey("api_keys.id"))
    empresa_id: Mapped[int | None] = mapped_column(ForeignKey("empresas.id"), index=True)
    acao: Mapped[str] = mapped_column(String(60), index=True)
    entidade: Mapped[str | None] = mapped_column(String(40))
    entidade_id: Mapped[str | None] = mapped_column(String(80))
    antes: Mapped[dict | None] = mapped_column(JSONB)
    depois: Mapped[dict | None] = mapped_column(JSONB)
    filtros: Mapped[dict | None] = mapped_column(JSONB)
    quantidade: Mapped[int | None]
    ip: Mapped[str | None] = mapped_column(String(64))


class Notificacao(Base):
    """Outbox: escrita no mesmo commit do fato; entregue pelo worker."""
    __tablename__ = "notificacoes"

    id: Mapped[int] = mapped_column(primary_key=True)
    evento: Mapped[str] = mapped_column(String(40), index=True)
    empresa_id: Mapped[int | None] = mapped_column(ForeignKey("empresas.id"))
    destino_tipo: Mapped[str] = mapped_column(String(15))   # webhook | log | email | whatsapp
    destino: Mapped[str | None] = mapped_column(String(400))
    payload: Mapped[dict] = mapped_column(JSONB)
    status: Mapped[str] = mapped_column(String(15), default="pendente", index=True)
    tentativas: Mapped[int] = mapped_column(default=0)
    proxima_tentativa_em: Mapped[TimestampOpc]
    ultima_resposta: Mapped[str | None] = mapped_column(Text)
    criado_em: Mapped[CriadoEm]
    enviada_em: Mapped[TimestampOpc]
