"""empresa: telefone, email e regime especial (F3)

Revision ID: 0002
Revises: 0001
Create Date: 2026-09-18 17:10:00

"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = '0002'
down_revision: str | None = '0001'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column('empresas', sa.Column('regime_especial', sa.String(length=1), nullable=False,
                                        server_default='0'))
    op.add_column('empresas', sa.Column('telefone', sa.String(length=20), nullable=True))
    op.add_column('empresas', sa.Column('email', sa.String(length=80), nullable=True))


def downgrade() -> None:
    op.drop_column('empresas', 'email')
    op.drop_column('empresas', 'telefone')
    op.drop_column('empresas', 'regime_especial')
