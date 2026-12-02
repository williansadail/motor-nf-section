"""Dependências FastAPI: sessão de banco, usuário autenticado, papéis, guarda
CSRF e identificação de API key (canais externos)."""
from collections.abc import Callable
from datetime import UTC, datetime

from fastapi import Depends, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..core.auth import COOKIE_SESSAO, decompor_api_key, validar_sessao
from ..core.db import get_session
from ..core.modelos import ApiKey, Usuario

get_db = get_session

MUTADORES = {"POST", "PUT", "PATCH", "DELETE"}


def ip_de(request: Request) -> str | None:
    xff = request.headers.get("x-forwarded-for")
    if xff:
        return xff.split(",")[0].strip()[:64]
    return request.client.host[:64] if request.client else None


def csrf_guard(request: Request) -> None:
    """Sessão por cookie + SameSite=Strict já bloqueia a maioria dos CSRF; a
    exigência de um header custom em métodos mutadores fecha o resto (forms
    HTML simples não conseguem enviá-lo)."""
    if request.method in MUTADORES and request.cookies.get(COOKIE_SESSAO):
        if not (request.headers.get("hx-request") or request.headers.get("x-requested-with")):
            raise HTTPException(status.HTTP_403_FORBIDDEN,
                                "Requisição sem header X-Requested-With/HX-Request")


def usuario_opcional(request: Request, db: Session = Depends(get_db)) -> Usuario | None:
    return validar_sessao(db, request.cookies.get(COOKIE_SESSAO))


def usuario_atual(u: Usuario | None = Depends(usuario_opcional)) -> Usuario:
    if u is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Sessão inválida ou expirada")
    return u


def exige_papel(*papeis: str) -> Callable:
    def _dep(u: Usuario = Depends(usuario_atual)) -> Usuario:
        if u.papel not in papeis:
            raise HTTPException(status.HTTP_403_FORBIDDEN,
                                f"Ação restrita a: {', '.join(papeis)}")
        return u
    return _dep


def empresa_autorizada(u: Usuario, empresa_id: int) -> None:
    """Equipe Section (empresa_id nulo) vê tudo; usuário de portal só a sua empresa."""
    if u.empresa_id is not None and u.empresa_id != empresa_id:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Empresa fora do seu escopo")


def api_key_atual(request: Request, db: Session = Depends(get_db)) -> ApiKey:
    dec = decompor_api_key(request.headers.get("x-api-key", ""))
    if not dec:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "API key ausente ou malformada")
    prefixo, h = dec
    k = db.scalar(select(ApiKey).where(ApiKey.prefixo == prefixo, ApiKey.chave_hash == h))
    if k is None or not k.ativo or k.revogada_em is not None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "API key inválida ou revogada")
    k.ultimo_uso_em = datetime.now(UTC)
    db.commit()
    return k
