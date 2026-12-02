"""Sessão HTTPS com autenticação mútua (mTLS) a partir de um .pfx — sem deixar a
chave privada em disco.

Linux (produção, Docker): cert e chave vão para descritores `memfd` (só RAM,
sem entrada no sistema de arquivos) e o requests os lê por /proc/self/fd/N.
Outros SOs (desenvolvimento no Windows): diretório temporário privado com
remoção garantida no `finally`. Em ambos os casos o uso é um context manager —
não existe mais "fechar() que alguém pode esquecer".
"""
import os
import shutil
import tempfile
from collections.abc import Iterator
from contextlib import contextmanager

import requests
from cryptography.hazmat.primitives.serialization import (
    Encoding,
    NoEncryption,
    PrivateFormat,
)

from .cofre import abrir_pfx


def _pem(pfx_bytes: bytes, senha: str) -> tuple[bytes, bytes]:
    key, cert, chain = abrir_pfx(pfx_bytes, senha)
    cert_pem = cert.public_bytes(Encoding.PEM) + b"".join(c.public_bytes(Encoding.PEM) for c in chain)
    key_pem = key.private_bytes(Encoding.PEM, PrivateFormat.PKCS8, NoEncryption())
    return cert_pem, key_pem


@contextmanager
def _arquivos_memfd(cert_pem: bytes, key_pem: bytes) -> Iterator[tuple[str, str]]:
    fd_cert = os.memfd_create("nfse-cert", os.MFD_CLOEXEC)
    fd_key = os.memfd_create("nfse-key", os.MFD_CLOEXEC)
    try:
        os.write(fd_cert, cert_pem)
        os.write(fd_key, key_pem)
        yield f"/proc/self/fd/{fd_cert}", f"/proc/self/fd/{fd_key}"
    finally:
        os.close(fd_cert)
        os.close(fd_key)


@contextmanager
def _arquivos_tmp(cert_pem: bytes, key_pem: bytes) -> Iterator[tuple[str, str]]:
    pasta = tempfile.mkdtemp(prefix="nfse-mtls-")
    try:
        cert_path = os.path.join(pasta, "cert.pem")
        key_path = os.path.join(pasta, "key.pem")
        with open(cert_path, "wb") as f:
            f.write(cert_pem)
        fd = os.open(key_path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "wb") as f:
            f.write(key_pem)
        yield cert_path, key_path
    finally:
        shutil.rmtree(pasta, ignore_errors=True)


def _usa_memfd() -> bool:
    return hasattr(os, "memfd_create") and os.path.isdir("/proc/self/fd")


@contextmanager
def sessao_mtls(pfx_bytes: bytes, senha: str, headers: dict | None = None) -> Iterator[requests.Session]:
    """`with sessao_mtls(pfx, senha) as s: s.get(...)` — a chave privada só
    existe em memória (Linux) ou num tmp privado removido ao sair."""
    cert_pem, key_pem = _pem(pfx_bytes, senha)
    arquivos = _arquivos_memfd if _usa_memfd() else _arquivos_tmp
    with arquivos(cert_pem, key_pem) as (cert_path, key_path):
        s = requests.Session()
        s.cert = (cert_path, key_path)
        s.headers.update({"Accept": "application/json", **(headers or {})})
        try:
            yield s
        finally:
            s.close()
            del key_pem
