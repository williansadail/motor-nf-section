"""empresa: controle explícito do envio de prest/IM na DPS (rejeição E0120)

Revision ID: 0004
Revises: 0003
Create Date: 2026-09-20 13:10:00

O SEFIN recusa com E0120 a DPS que informa a inscrição municipal do prestador
quando o município emissor não tem informações complementares registradas no
CNC NFS-e. Belo Horizonte é um desses casos. O padrão passa a ser NÃO enviar;
quem precisar liga a chave por empresa.
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = '0004'
down_revision: str | None = '0003'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column('empresas', sa.Column('informar_im', sa.Boolean(), nullable=False,
                                        server_default=sa.false()))


def downgrade() -> None:
    op.drop_column('empresas', 'informar_im')
