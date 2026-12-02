"""empresa: endereço do cartão CNPJ (CEP, logradouro, número, complemento, bairro)

Revision ID: 0003
Revises: 0002
Create Date: 2026-09-20 10:20:00

"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = '0003'
down_revision: str | None = '0002'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

COLUNAS = (
    ('cep', sa.String(length=8)),
    ('logradouro', sa.String(length=255)),
    ('numero', sa.String(length=60)),
    ('complemento', sa.String(length=156)),
    ('bairro', sa.String(length=120)),
)


def upgrade() -> None:
    for nome, tipo in COLUNAS:
        op.add_column('empresas', sa.Column(nome, tipo, nullable=True))


def downgrade() -> None:
    for nome, _ in reversed(COLUNAS):
        op.drop_column('empresas', nome)
