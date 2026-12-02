"""Cofre de certificados e-CNPJ A1 (RF03 / RNF01).

- O .pfx entra criptografado (Fernet) em <vault_dir>/, nunca em texto puro.
- A senha do .pfx é criptografada em blob SEPARADO do arquivo.
- O banco guarda apenas a referência (vault_ref), nunca o conteúdo.
- A master key vem exclusivamente da configuração (env/secret) — sem geração
  automática, sem arquivo ao lado dos blobs (diferença para o buscador v0.3).
"""
import hashlib
import re
import secrets
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path

from cryptography import x509
from cryptography.fernet import Fernet, InvalidToken
from cryptography.hazmat.primitives.serialization import Encoding, pkcs12
from cryptography.x509.oid import NameOID

from .config import get_settings
from .identificadores import normalizar_cnpj

OID_CNPJ_ICP_BRASIL = x509.ObjectIdentifier("2.16.76.1.3.3")
OID_CPF_ICP_BRASIL = x509.ObjectIdentifier("2.16.76.1.3.1")


class CertificadoInvalido(ValueError):
    pass


@dataclass(frozen=True)
class DadosCertificado:
    titular: str                # CN
    documento: str              # CNPJ (14) ou CPF (11) extraído do certificado
    validade: date
    nao_antes: date
    impressao_digital: str      # SHA-256 do DER, hex
    emissor: str
    algoritmo_assinatura: str   # ex.: sha256WithRSAEncryption
    razao_social: str = ""      # CN sem o sufixo ":CNPJ" do padrão ICP-Brasil
    municipio: str = ""         # L do subject (localidade), quando presente
    uf: str = ""                # ST do subject


def _vault_dir() -> Path:
    d = get_settings().vault_dir
    d.mkdir(parents=True, exist_ok=True)
    return d


def _fernet(chave: bytes | None = None) -> Fernet:
    return Fernet(chave or get_settings().master_key_bytes())


def abrir_pfx(pfx_bytes: bytes, senha: str):
    """Valida o .pfx + senha e devolve (key, cert, chain). Levanta CertificadoInvalido."""
    try:
        key, cert, chain = pkcs12.load_key_and_certificates(pfx_bytes, senha.encode())
    except (ValueError, TypeError) as e:
        raise CertificadoInvalido(f"Não foi possível abrir o .pfx: senha incorreta ou "
                                  f"arquivo inválido ({e})") from e
    if cert is None or key is None:
        raise CertificadoInvalido("O .pfx não contém certificado e chave privada")
    return key, cert, chain or []


def _texto_other_name(der: bytes) -> str:
    """Lê um valor DER primitivo completo, sem tratar tag/comprimento como texto."""
    if len(der) < 2 or der[0] not in (0x04, 0x0C, 0x13, 0x16):
        return ""
    tamanho = der[1]
    inicio = 2
    if tamanho & 0x80:
        octetos = tamanho & 0x7F
        # DER não admite comprimento indefinido nem forma longa desnecessária.
        if not 1 <= octetos <= 4 or len(der) < inicio + octetos or der[inicio] == 0:
            return ""
        tamanho = int.from_bytes(der[inicio:inicio + octetos], "big")
        inicio += octetos
        if tamanho < 128:
            return ""
    if inicio + tamanho != len(der):
        return ""
    try:
        return der[inicio:].decode("utf-8" if der[0] == 0x0C else "ascii")
    except UnicodeDecodeError:
        return ""


def _documento_icp_brasil(cert: x509.Certificate) -> str:
    """CNPJ (ou CPF) do titular pelo otherName ICP-Brasil do SAN; fallback: CN 'NOME:CNPJ'."""
    try:
        san = cert.extensions.get_extension_for_class(x509.SubjectAlternativeName).value
        for on in san.get_values_for_type(x509.OtherName):
            if on.type_id == OID_CNPJ_ICP_BRASIL:
                try:
                    return normalizar_cnpj(_texto_other_name(on.value))
                except ValueError:
                    continue
        for on in san.get_values_for_type(x509.OtherName):
            if on.type_id == OID_CPF_ICP_BRASIL:
                digitos = "".join(ch for ch in _texto_other_name(on.value) if ch in "0123456789")
                # campo traz data de nascimento(8) + CPF(11) + NIS(11) + RG(15)...
                if len(digitos) >= 19:
                    return digitos[8:19]
    except x509.ExtensionNotFound:
        pass
    cn = cert.subject.get_attributes_for_oid(NameOID.COMMON_NAME)
    if cn and ":" in cn[0].value:
        sufixo = cn[0].value.rsplit(":", 1)[1]
        try:
            return normalizar_cnpj(sufixo)
        except ValueError:
            cpf = re.sub(r"[.\-\s]", "", sufixo)
            if re.fullmatch(r"[0-9]{11}", cpf):
                return cpf
    return ""


def dados_certificado(pfx_bytes: bytes, senha: str) -> DadosCertificado:
    _key, cert, _chain = abrir_pfx(pfx_bytes, senha)
    cn = cert.subject.get_attributes_for_oid(NameOID.COMMON_NAME)
    emissor = cert.issuer.get_attributes_for_oid(NameOID.COMMON_NAME)
    nao_depois: datetime = getattr(cert, "not_valid_after_utc", None) or cert.not_valid_after
    nao_antes: datetime = getattr(cert, "not_valid_before_utc", None) or cert.not_valid_before
    titular = cn[0].value if cn else ""
    # ICP-Brasil: CN = "RAZAO SOCIAL:CNPJ" (e-CNPJ) ou "NOME:CPF" (e-CPF)
    razao_social = titular.rsplit(":", 1)[0].strip() if ":" in titular else titular.strip()
    local = cert.subject.get_attributes_for_oid(NameOID.LOCALITY_NAME)
    estado = cert.subject.get_attributes_for_oid(NameOID.STATE_OR_PROVINCE_NAME)
    return DadosCertificado(
        titular=titular,
        razao_social=razao_social,
        municipio=(local[0].value if local else "").strip(),
        uf=(estado[0].value if estado else "").strip().upper()[:2],
        documento=_documento_icp_brasil(cert),
        validade=nao_depois.date(),
        nao_antes=nao_antes.date(),
        impressao_digital=hashlib.sha256(cert.public_bytes(Encoding.DER)).hexdigest(),
        emissor=emissor[0].value if emissor else "",
        algoritmo_assinatura=cert.signature_algorithm_oid._name,
    )


def guardar_certificado(pfx_bytes: bytes, senha: str) -> str:
    """Criptografa e armazena o .pfx + senha. Retorna o vault_ref."""
    ref = secrets.token_hex(16)
    f = _fernet()
    d = _vault_dir()
    (d / f"{ref}.pfx.enc").write_bytes(f.encrypt(pfx_bytes))
    (d / f"{ref}.pwd.enc").write_bytes(f.encrypt(senha.encode()))
    return ref


def ler_certificado(vault_ref: str, chave: bytes | None = None) -> tuple[bytes, str]:
    """Devolve (pfx_bytes, senha). Uso exclusivo de quem precisa assinar/conectar."""
    f = _fernet(chave)
    d = _vault_dir()
    try:
        pfx = f.decrypt((d / f"{vault_ref}.pfx.enc").read_bytes())
        pwd = f.decrypt((d / f"{vault_ref}.pwd.enc").read_bytes()).decode()
    except InvalidToken as e:
        raise CertificadoInvalido("Master key não abre este blob do cofre (chave trocada?)") from e
    return pfx, pwd


def remover_certificado(vault_ref: str) -> None:
    d = _vault_dir()
    for suf in (".pfx.enc", ".pwd.enc"):
        p = d / f"{vault_ref}{suf}"
        if p.exists():
            p.unlink()


def reencriptar(vault_ref: str, chave_antiga: bytes, chave_nova: bytes | None = None) -> str:
    """Lê com a chave antiga e regrava com a nova (importação do legado /
    rotação da master key). Devolve o NOVO vault_ref; o antigo é removido."""
    pfx, pwd = ler_certificado(vault_ref, chave_antiga)
    f = _fernet(chave_nova)
    ref = secrets.token_hex(16)
    d = _vault_dir()
    (d / f"{ref}.pfx.enc").write_bytes(f.encrypt(pfx))
    (d / f"{ref}.pwd.enc").write_bytes(f.encrypt(pwd.encode()))
    remover_certificado(vault_ref)
    return ref
