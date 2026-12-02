"""Gestão de usuários da equipe (só admin)."""
from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from pydantic import BaseModel, EmailStr
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from ...core import auditoria, auth
from ...core.modelos import Usuario
from ..deps import exige_papel, get_db, ip_de

router = APIRouter(prefix="/usuarios", tags=["usuarios"])


class UsuarioIn(BaseModel):
    email: EmailStr
    nome: str
    senha: str
    papel: str = "operador"


class UsuarioUpdate(BaseModel):
    nome: str | None = None
    papel: str | None = None
    ativo: bool | None = None
    nova_senha: str | None = None


def _ser(u: Usuario) -> dict:
    return {"id": u.id, "email": u.email, "nome": u.nome, "papel": u.papel, "ativo": u.ativo,
            "ultimo_login_em": u.ultimo_login_em, "bloqueado_ate": u.bloqueado_ate,
            "criado_em": u.criado_em}


@router.get("")
def listar(q: str = Query("", max_length=120), limite: int = Query(25, ge=1, le=100),
           offset: int = Query(0, ge=0), com_total: bool = False,
           db: Session = Depends(get_db), _: Usuario = Depends(exige_papel("admin"))):
    sel = select(Usuario).order_by(Usuario.nome, Usuario.id)
    if q.strip():
        termo = f"%{q.strip()}%"
        sel = sel.where(or_(Usuario.nome.ilike(termo), Usuario.email.ilike(termo)))
    if not com_total:
        return [_ser(u) for u in db.scalars(sel)]
    total = db.scalar(select(func.count()).select_from(sel.order_by(None).subquery())) or 0
    itens = [_ser(u) for u in db.scalars(sel.limit(limite).offset(offset))]
    return {"total": total, "limite": limite, "offset": offset, "itens": itens}


@router.post("", status_code=status.HTTP_201_CREATED)
def criar(dados: UsuarioIn, request: Request, db: Session = Depends(get_db),
          admin: Usuario = Depends(exige_papel("admin"))):
    if db.scalar(select(Usuario).where(Usuario.email == dados.email.lower())):
        raise HTTPException(status.HTTP_409_CONFLICT, "E-mail já cadastrado")
    try:
        u = auth.criar_usuario(db, dados.email, dados.nome, dados.senha, dados.papel)
    except ValueError as e:
        raise HTTPException(422, str(e)) from e
    auditoria.registrar(db, "usuario.criar", usuario_id=admin.id, entidade="usuario",
                        entidade_id=u.id, depois={"email": u.email, "papel": u.papel}, ip=ip_de(request))
    return _ser(u)


@router.put("/{usuario_id}")
def atualizar(usuario_id: int, dados: UsuarioUpdate, request: Request,
              db: Session = Depends(get_db), admin: Usuario = Depends(exige_papel("admin"))):
    u = db.get(Usuario, usuario_id)
    if u is None:
        raise HTTPException(404, "Usuário não encontrado")
    antes = {"nome": u.nome, "papel": u.papel, "ativo": u.ativo}
    if dados.papel is not None:
        if dados.papel not in auth.PAPEIS:
            raise HTTPException(422, f"Papel deve ser um de {auth.PAPEIS}")
        if u.id == admin.id and dados.papel != "admin":
            raise HTTPException(422, "Você não pode rebaixar o próprio papel")
        u.papel = dados.papel
    if dados.nome is not None:
        u.nome = dados.nome.strip()
    if dados.ativo is not None:
        if u.id == admin.id and not dados.ativo:
            raise HTTPException(422, "Você não pode desativar a si mesmo")
        u.ativo = dados.ativo
        if not dados.ativo:
            auth.revogar_todas(db, u.id)
    if dados.nova_senha:
        if len(dados.nova_senha) < 10:
            raise HTTPException(422, "Senha deve ter pelo menos 10 caracteres")
        u.senha_hash = auth.hash_senha(dados.nova_senha)
        u.falhas_login = 0
        u.bloqueado_ate = None
        auth.revogar_todas(db, u.id)
    db.flush()
    auditoria.registrar(db, "usuario.editar", usuario_id=admin.id, entidade="usuario",
                        entidade_id=u.id, antes=antes,
                        depois={"nome": u.nome, "papel": u.papel, "ativo": u.ativo,
                                "senha_redefinida": bool(dados.nova_senha)}, ip=ip_de(request))
    return _ser(u)
