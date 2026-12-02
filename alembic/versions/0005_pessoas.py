"""cadastro de pessoas por empresa (tomadores, intermediários, destinatários, fornecedores)

Revision ID: 0005
Revises: 0004
Create Date: 2026-09-21 10:00:00

Uma linha por CPF/CNPJ ou NIF (`chave`) por empresa emitente, com papéis como
booleanos. Alimentada pela emissão (upsert ao enfileirar), pela importação do
histórico e pela tela. Nunca apagada: `ativo=false`.
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = '0005'
down_revision: str | None = '0004'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        'pessoas',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('empresa_id', sa.Integer(), nullable=False),
        sa.Column('chave', sa.String(length=60), nullable=False),
        sa.Column('documento', sa.String(length=14), nullable=True),
        sa.Column('nif', sa.String(length=40), nullable=True),
        sa.Column('nome', sa.String(length=300), nullable=False),
        sa.Column('nome_fantasia', sa.String(length=300), nullable=True),
        sa.Column('inscricao_municipal', sa.String(length=15), nullable=True),
        sa.Column('email', sa.String(length=80), nullable=True),
        sa.Column('telefone', sa.String(length=20), nullable=True),
        sa.Column('logradouro', sa.String(length=255), nullable=True),
        sa.Column('numero', sa.String(length=60), nullable=True),
        sa.Column('complemento', sa.String(length=156), nullable=True),
        sa.Column('bairro', sa.String(length=60), nullable=True),
        sa.Column('codigo_municipio', sa.String(length=7), nullable=True),
        sa.Column('cep', sa.String(length=8), nullable=True),
        sa.Column('pais', sa.String(length=2), nullable=True),
        sa.Column('codigo_postal', sa.String(length=11), nullable=True),
        sa.Column('cidade', sa.String(length=60), nullable=True),
        sa.Column('estado', sa.String(length=60), nullable=True),
        sa.Column('tomador', sa.Boolean(), server_default=sa.false(), nullable=False),
        sa.Column('intermediario', sa.Boolean(), server_default=sa.false(), nullable=False),
        sa.Column('destinatario', sa.Boolean(), server_default=sa.false(), nullable=False),
        sa.Column('fornecedor', sa.Boolean(), server_default=sa.false(), nullable=False),
        sa.Column('observacoes', sa.Text(), nullable=True),
        sa.Column('ativo', sa.Boolean(), server_default=sa.true(), nullable=False),
        sa.Column('origem', sa.String(length=15), nullable=False, server_default='manual'),
        sa.Column('ultima_utilizacao', sa.DateTime(timezone=True), nullable=True),
        sa.Column('criado_em', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('atualizado_em', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.ForeignKeyConstraint(['empresa_id'], ['empresas.id']),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('empresa_id', 'chave', name='uq_pessoa_empresa_chave'),
    )
    op.create_index(op.f('ix_pessoas_empresa_id'), 'pessoas', ['empresa_id'], unique=False)
    op.create_index('ix_pessoas_empresa_nome', 'pessoas', ['empresa_id', 'nome'], unique=False)


def downgrade() -> None:
    op.drop_index('ix_pessoas_empresa_nome', table_name='pessoas')
    op.drop_index(op.f('ix_pessoas_empresa_id'), table_name='pessoas')
    op.drop_table('pessoas')
