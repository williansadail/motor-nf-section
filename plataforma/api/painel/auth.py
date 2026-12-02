from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from pydantic import BaseModel, EmailStr
from slowapi import Limiter
from slowapi.util import get_remote_address
from sqlalchemy.orm import Session

from ...core import auditoria, auth
from ...core.config import get_settings
from ...core.modelos import Usuario
from ..deps import get_db, ip_de, usuario_atual

router = APIRouter(prefix="/auth", tags=["auth"])
limiter = Limiter(key_func=get_remote_address)


class LoginIn(BaseModel):
    email: EmailStr
    senha: str


def _set_cookie(resp: Response, token: str) -> None:
    s = get_settings()
    resp.set_cookie(auth.COOKIE_SESSAO, token, httponly=True, secure=s.cookie_seguro,
                    samesite="strict", max_age=s.sessao_horas * 3600, path="/")


@router.post("/login")
@limiter.limit("5/minute")
def login(request: Request, dados: LoginIn, response: Response, db: Session = Depends(get_db)):
    try:
        u = auth.autenticar(db, dados.email, dados.senha)
    except auth.UsuarioBloqueado as e:
        auditoria.registrar(db, "login.bloqueado", ip=ip_de(request),
                            depois={"email": dados.email, "ate": e.ate.isoformat()})
        raise HTTPException(status.HTTP_423_LOCKED, str(e)) from e
    except auth.CredenciaisInvalidas:
        auditoria.registrar(db, "login.falha", ip=ip_de(request), depois={"email": dados.email})
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "E-mail ou senha inválidos") from None
    token = auth.criar_sessao(db, u, ip=ip_de(request), user_agent=request.headers.get("user-agent"))
    auditoria.registrar(db, "login", usuario_id=u.id, ip=ip_de(request))
    _set_cookie(response, token)
    return {"id": u.id, "nome": u.nome, "email": u.email, "papel": u.papel}


@router.post("/logout")
def logout(request: Request, response: Response, db: Session = Depends(get_db),
           u: Usuario = Depends(usuario_atual)):
    auth.revogar_sessao(db, request.cookies.get(auth.COOKIE_SESSAO))
    auditoria.registrar(db, "logout", usuario_id=u.id, ip=ip_de(request))
    response.delete_cookie(auth.COOKIE_SESSAO, path="/")
    return {"ok": True}


@router.get("/me")
def me(u: Usuario = Depends(usuario_atual)):
    return {"id": u.id, "nome": u.nome, "email": u.email, "papel": u.papel,
            "empresa_id": u.empresa_id}
