"""Tipos e colunas comuns aos modelos."""
from datetime import datetime
from typing import Annotated

from sqlalchemy import DateTime, func
from sqlalchemy.orm import mapped_column

# timestamp com fuso, preenchido pelo banco na inserção
CriadoEm = Annotated[datetime, mapped_column(DateTime(timezone=True), server_default=func.now(),
                                             nullable=False)]
# timestamp com fuso, atualizado a cada UPDATE via ORM
AtualizadoEm = Annotated[datetime, mapped_column(DateTime(timezone=True), server_default=func.now(),
                                                 onupdate=func.now(), nullable=False)]
TimestampOpc = Annotated[datetime | None, mapped_column(DateTime(timezone=True))]
