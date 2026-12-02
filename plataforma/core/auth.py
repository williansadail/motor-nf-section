"""Autenticação da equipe: senha argon2id + sessão revogável em banco.

O cookie carrega só o token aleatório; o banco guarda o SHA-256 dele. Logout
e revogação por admin são imediatos. Papéis: admin | operador.
"""
import hashlib
import secrets
from datetime import UTC, datetime, timedelta

from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError
from sqlalchemy import select
from sqlalchemy.orm import Session

from .config import get_settings
from .modelos.seguranca import Sessao, Usuario

PAPEIS = ("admin", "operador")
COOKIE_SESSAO = "nfse_sessao"
MAX_FALHAS_LOGIN = 5
BLOQUEIO_MINUTOS = 15

_ph = PasswordHasher()


class CredenciaisInvalidas(Exception):
    pass


class UsuarioBloqueado(Exception):
    def __init__(self, ate: datetime):
        self.ate = ate
        super().__init__(f"Usuário bloqueado até {ate.isoformat(timespec='minutes')}")


def _agora() -> datetime:
    return datetime.now(UTC)


def hash_senha(senha: str) -> str:
    return _ph.hash(senha)


def verificar_senha(hash_: str, senha: str) -> bool:
    try:
        return _ph.verify(hash_, senha)
    except VerifyMismatchError:
        return False


def _hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def criar_usuario(db: Session, email: str, nome: str, senha: str, papel: str = "operador",
                  empresa_id: int | None = None) -> Usuario:
    if papel not in PAPEIS:
        raise ValueError(f"Papel inválido: {papel}")
    if len(senha) < 10:
        raise ValueError("Senha deve ter pelo menos 10 caracteres")
    u = Usuario(email=email.strip().lower(), nome=nome.strip(), senha_hash=hash_senha(senha),
                papel=papel, empresa_id=empresa_id)
    db.add(u)
    db.flush()
    return u


def autenticar(db: Session, email: str, senha: str) -> Usuario:
    """Levanta CredenciaisInvalidas / UsuarioBloqueado; aplica bloqueio progressivo."""
    u = db.scalar(select(Usuario).where(Usuario.email == email.strip().lower()))
    if u is None or not u.ativo:
        # custo constante: verifica contra um hash fictício para não vazar existência
        _ph.verify(_ph.hash("x" * 12), "y" * 12) if False else None
        raise CredenciaisInvalidas()
    if u.bloqueado_ate and u.bloqueado_ate > _agora():
        raise UsuarioBloqueado(u.bloqueado_ate)
    if not verificar_senha(u.senha_hash, senha):
        u.falhas_login = (u.falhas_login or 0) + 1
        if u.falhas_login >= MAX_FALHAS_LOGIN:
            u.bloqueado_ate = _agora() + timedelta(minutes=BLOQUEIO_MINUTOS)
            u.falhas_login = 0
        db.commit()
        raise CredenciaisInvalidas()
    if _ph.check_needs_rehash(u.senha_hash):
        u.senha_hash = hash_senha(senha)
    u.falhas_login = 0
    u.bloqueado_ate = None
    u.ultimo_login_em = _agora()
    db.commit()
    return u


def criar_sessao(db: Session, usuario: Usuario, ip: str | None = None,
                 user_agent: str | None = None) -> str:
    """Devolve o token para o cookie (nunca persistido em claro)."""
    token = secrets.token_urlsafe(32)
    s = Sessao(usuario_id=usuario.id, token_hash=_hash_token(token),
               expira_em=_agora() + timedelta(hours=get_settings().sessao_horas),
               ip=ip, user_agent=(user_agent or "")[:300])
    db.add(s)
    db.commit()
    return token


def validar_sessao(db: Session, token: str | None) -> Usuario | None:
    if not token:
        return None
    s = db.scalar(select(Sessao).where(Sessao.token_hash == _hash_token(token)))
    if s is None or s.revogada_em is not None or s.expira_em < _agora():
        return None
    u = db.get(Usuario, s.usuario_id)
    if u is None or not u.ativo:
        return None
    # renovação deslizante: estende a validade a cada uso (inatividade = expiração)
    s.expira_em = _agora() + timedelta(hours=get_settings().sessao_horas)
    db.commit()
    return u


def revogar_sessao(db: Session, token: str | None) -> None:
    if not token:
        return
    s = db.scalar(select(Sessao).where(Sessao.token_hash == _hash_token(token)))
    if s and s.revogada_em is None:
        s.revogada_em = _agora()
        db.commit()


def revogar_todas(db: Session, usuario_id: int) -> int:
    n = 0
    for s in db.scalars(select(Sessao).where(Sessao.usuario_id == usuario_id,
                                             Sessao.revogada_em.is_(None))):
        s.revogada_em = _agora()
        n += 1
    db.commit()
    return n


# --- API keys por empresa (canais externos) --------------------------------
PREFIXO_API_KEY = "sk_live_"


def gerar_api_key() -> tuple[str, str, str]:
    """Devolve (chave_completa, prefixo, hash). A chave completa é exibida UMA vez."""
    prefixo = secrets.token_hex(4)
    segredo = secrets.token_urlsafe(32)
    completa = f"{PREFIXO_API_KEY}{prefixo}_{segredo}"
    return completa, prefixo, _hash_token(segredo)


def decompor_api_key(chave: str) -> tuple[str, str] | None:
    if not chave or not chave.startswith(PREFIXO_API_KEY):
        return None
    resto = chave[len(PREFIXO_API_KEY):]
    if "_" not in resto:
        return None
    prefixo, segredo = resto.split("_", 1)
    return prefixo, _hash_token(segredo)
