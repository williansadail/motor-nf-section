"""Cria (ou redefine a senha de) um usuário administrador.

    python -m scripts.criar_admin --email admin@section.com.br --nome "Admin" [--senha ...]

Sem --senha, a senha é lida do terminal sem eco.
"""
import argparse
import getpass

from sqlalchemy import select

from plataforma.core import auth
from plataforma.core.db import session_scope
from plataforma.core.modelos import Usuario


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--email", required=True)
    ap.add_argument("--nome", required=True)
    ap.add_argument("--senha", help="se omitido, pergunta sem eco")
    ap.add_argument("--papel", default="admin", choices=auth.PAPEIS)
    args = ap.parse_args()
    senha = args.senha or getpass.getpass("Senha: ")

    with session_scope() as db:
        u = db.scalar(select(Usuario).where(Usuario.email == args.email.lower()))
        if u:
            u.senha_hash = auth.hash_senha(senha)
            u.papel = args.papel
            u.ativo = True
            u.falhas_login = 0
            u.bloqueado_ate = None
            print(f"Usuário {u.email} atualizado (papel={u.papel})")
        else:
            u = auth.criar_usuario(db, args.email, args.nome, senha, args.papel)
            print(f"Usuário {u.email} criado (papel={u.papel})")


if __name__ == "__main__":
    main()
