"""Numeração da DPS por (empresa, série, ambiente) — o ÚNICO escritor de
`dps_sequencial`. Cada número é obtido com lock de linha, então réplicas do
worker nunca disputam o mesmo número. Rejeições consomem número (o padrão
nacional não exige sequência sem lacunas nem "inutilização").
"""
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from ..core.modelos import DpsSequencial


def _garantir_linha(db: Session, empresa_id: int, serie: str, ambiente: str) -> None:
    stmt = insert(DpsSequencial).values(empresa_id=empresa_id, serie=serie, ambiente=ambiente,
                                        ultimo_numero=0)
    db.execute(stmt.on_conflict_do_nothing(constraint="uq_seq_empresa_serie_ambiente"))


def proximo_numero(db: Session, empresa_id: int, serie: str, ambiente: str) -> int:
    """Reserva e devolve o próximo número. Não faz commit: o número só é
    definitivo quando a transação da emissão for confirmada."""
    _garantir_linha(db, empresa_id, serie, ambiente)
    seq = db.scalar(select(DpsSequencial).where(
        DpsSequencial.empresa_id == empresa_id, DpsSequencial.serie == serie,
        DpsSequencial.ambiente == ambiente).with_for_update())
    seq.ultimo_numero += 1
    db.flush()
    return seq.ultimo_numero


def ultimo_numero(db: Session, empresa_id: int, serie: str, ambiente: str) -> int:
    seq = db.scalar(select(DpsSequencial).where(
        DpsSequencial.empresa_id == empresa_id, DpsSequencial.serie == serie,
        DpsSequencial.ambiente == ambiente))
    return seq.ultimo_numero if seq else 0


def ajustar(db: Session, empresa_id: int, serie: str, ambiente: str, ultimo: int) -> None:
    """Reposiciona o sequencial (ex.: empresa que já emitia por outro sistema).
    Só avança — nunca volta para trás de um número já usado."""
    _garantir_linha(db, empresa_id, serie, ambiente)
    seq = db.scalar(select(DpsSequencial).where(
        DpsSequencial.empresa_id == empresa_id, DpsSequencial.serie == serie,
        DpsSequencial.ambiente == ambiente).with_for_update())
    if ultimo > seq.ultimo_numero:
        seq.ultimo_numero = ultimo
        db.flush()
