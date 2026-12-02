from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ...core.modelos import Auditoria, Usuario
from ..deps import get_db, usuario_atual

router = APIRouter(prefix="/auditoria", tags=["auditoria"])


@router.get("")
def listar(db: Session = Depends(get_db), u: Usuario = Depends(usuario_atual),
           limite: int = Query(100, le=1000), offset: int = Query(0, ge=0), acao: str | None = None,
           empresa_id: int | None = None, com_total: bool = False):
    """Lista (mais recentes primeiro). Com `com_total=true` devolve {total, limite, offset, itens}
    para paginar; sem ele, a lista simples de sempre."""
    q = select(Auditoria, Usuario.nome).outerjoin(Usuario, Usuario.id == Auditoria.usuario_id)
    if acao:
        q = q.where(Auditoria.acao.like(f"{acao}%"))
    if empresa_id:
        q = q.where(Auditoria.empresa_id == empresa_id)
    if u.empresa_id is not None:
        q = q.where(Auditoria.empresa_id == u.empresa_id)
    total = db.scalar(select(func.count()).select_from(q.order_by(None).subquery())) if com_total else None
    q = q.order_by(Auditoria.id.desc()).limit(limite).offset(offset)
    itens = [{"id": a.id, "quando": a.quando, "usuario": nome, "usuario_id": a.usuario_id,
              "api_key_id": a.api_key_id, "empresa_id": a.empresa_id, "acao": a.acao,
              "entidade": a.entidade, "entidade_id": a.entidade_id, "antes": a.antes,
              "depois": a.depois, "filtros": a.filtros, "quantidade": a.quantidade, "ip": a.ip}
             for a, nome in db.execute(q)]
    if com_total:
        return {"total": total or 0, "limite": limite, "offset": offset, "itens": itens}
    return itens
