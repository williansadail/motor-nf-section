"""Trilha de auditoria (RF20/RNF09) com usuário real, entidade afetada e
antes/depois — substitui o log_acesso do buscador, cujo usuário era sempre
a string fixa "painel"."""
from typing import Any

from sqlalchemy.orm import Session

from .modelos.seguranca import Auditoria


def registrar(db: Session, acao: str, *, usuario_id: int | None = None,
              api_key_id: int | None = None, empresa_id: int | None = None,
              entidade: str | None = None, entidade_id: str | int | None = None,
              antes: dict[str, Any] | None = None, depois: dict[str, Any] | None = None,
              filtros: dict[str, Any] | None = None, quantidade: int | None = None,
              ip: str | None = None, commit: bool = True) -> Auditoria:
    reg = Auditoria(acao=acao, usuario_id=usuario_id, api_key_id=api_key_id,
                    empresa_id=empresa_id, entidade=entidade,
                    entidade_id=str(entidade_id) if entidade_id is not None else None,
                    antes=antes, depois=depois, filtros=filtros, quantidade=quantidade, ip=ip)
    db.add(reg)
    if commit:
        db.commit()
    else:
        db.flush()
    return reg


def snapshot(obj, campos: list[str]) -> dict[str, Any]:
    """Dicionário serializável dos campos informados de um modelo."""
    out = {}
    for c in campos:
        v = getattr(obj, c, None)
        out[c] = v if isinstance(v, (str, int, float, bool)) or v is None else str(v)
    return out
