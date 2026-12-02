"""Controle preventivo e histórico durável das consultas fiscais.

Revision ID: 0008
Revises: 0007
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0008"
down_revision = "0007"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("cursores_fiscais", sa.Column("controle_consulta", postgresql.JSONB()))
    op.create_table(
        "consultas_fiscais",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("cursor_id", sa.Integer(), sa.ForeignKey("cursores_fiscais.id"), nullable=False),
        sa.Column("nsu_solicitado", sa.BigInteger(), nullable=False),
        sa.Column("iniciado_em", sa.DateTime(timezone=True), nullable=False),
        sa.Column("respondido_em", sa.DateTime(timezone=True)),
        sa.Column("codigo_retorno", sa.String(20)),
        sa.Column("motivo", sa.Text()),
        sa.Column("nsu_retornado", sa.BigInteger()),
        sa.Column("max_nsu_retornado", sa.BigInteger()),
        sa.Column("estado", sa.String(20), nullable=False, server_default="iniciada"),
        sa.Column("http_status", sa.Integer()),
    )
    op.create_index("ix_consultas_fiscais_cursor_id", "consultas_fiscais", ["cursor_id"])


def downgrade() -> None:
    op.drop_table("consultas_fiscais")
    op.drop_column("cursores_fiscais", "controle_consulta")
