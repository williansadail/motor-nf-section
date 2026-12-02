"""Rascunhos privados, revisão concorrente e vínculo com a solicitação.

Revision ID: 0006
Revises: 0005
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "rascunhos_emissao",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("usuario_id", sa.Integer(), sa.ForeignKey("usuarios.id"), nullable=False),
        sa.Column("empresa_id", sa.Integer(), sa.ForeignKey("empresas.id"), nullable=False),
        sa.Column("chave_cliente", sa.Uuid(), nullable=False),
        sa.Column("titulo", sa.String(100), nullable=False),
        sa.Column("conteudo", postgresql.JSONB(), nullable=False),
        sa.Column("formato", sa.Integer(), nullable=False),
        sa.Column("revisao", sa.Integer(), nullable=False),
        sa.Column("solicitacao_id", sa.Integer(), sa.ForeignKey("solicitacoes_emissao.id")),
        sa.Column("arquivado_em", sa.DateTime(timezone=True)),
        sa.Column("criado_em", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("atualizado_em", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("usuario_id", "chave_cliente", name="uq_rascunho_usuario_chave"),
    )
    op.create_index("ix_rascunho_usuario_empresa_atualizado", "rascunhos_emissao", ["usuario_id", "empresa_id", "atualizado_em"])


def downgrade() -> None:
    op.drop_index("ix_rascunho_usuario_empresa_atualizado", table_name="rascunhos_emissao")
    op.drop_table("rascunhos_emissao")
