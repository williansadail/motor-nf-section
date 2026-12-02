"""Configuração central — tudo por variável de ambiente (prefixo NFSE_) ou
arquivo .env. Nenhum estado de configuração em arquivos de dados (os antigos
data/ambiente.txt e ambiente_emissao.txt deixam de existir: o ambiente de
emissão é atributo de cada empresa).

Em produção a master key do cofre é OBRIGATÓRIA (NFSE_MASTER_KEY ou
NFSE_MASTER_KEY_FILE apontando para um Docker secret). O processo se recusa a
subir sem ela — nunca gera uma chave sozinho.
"""
from functools import lru_cache
from pathlib import Path

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class MasterKeyAusente(RuntimeError):
    pass


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="NFSE_", env_file=".env",
                                      env_file_encoding="utf-8", extra="ignore")

    # banco e arquivos
    database_url: str = "postgresql+psycopg://nfse:nfse@127.0.0.1:5434/nfse"
    data_dir: Path = Path("data")          # storage/, storage_homolog/, vault/ ficam aqui

    # cofre
    master_key: SecretStr | None = None
    master_key_file: Path | None = None

    # SEFIN Nacional (emissão) — a URL restrita com /API/ é a documentada em
    # 2026; o doctor.py testa as duas variantes (CONFIRMAR NO MANUAL)
    sefin_url_producao: str = "https://sefin.nfse.gov.br/SefinNacional"
    sefin_url_restrita: str = "https://sefin.producaorestrita.nfse.gov.br/API/SefinNacional"
    # ADN (distribuição/consulta)
    adn_url_producao: str = "https://adn.nfse.gov.br/contribuintes"
    adn_url_restrita: str = "https://adn.producaorestrita.nfse.gov.br/contribuintes"
    # Distribuição NF-e independente do ambiente de emissão da empresa.
    nfe_url_producao: str = "https://www1.nfe.fazenda.gov.br/NFeDistribuicaoDFe/NFeDistribuicaoDFe.asmx"
    nfe_url_homologacao: str = "https://hom1.nfe.fazenda.gov.br/NFeDistribuicaoDFe/NFeDistribuicaoDFe.asmx"
    nfe_lotes_por_execucao: int = 20

    # web
    dominio: str = "localhost"
    sessao_horas: int = 12
    cookie_seguro: bool = True             # False só em desenvolvimento sem TLS
    log_nivel: str = "INFO"
    ui_teste: bool = False                # aviso visível no ambiente de aceite com dados fictícios

    # fiscal
    versao_aplicativo: str = "SectionEmissor 1.0"   # verAplic gravado em cada DPS
    sync_lote_max: int = 50                # o ADN devolve até 50 DF-e por chamada
    alerta_cert_dias: int = 30

    @property
    def storage_dir(self) -> Path:
        return self.data_dir / "storage"

    @property
    def storage_homolog_dir(self) -> Path:
        return self.data_dir / "storage_homolog"

    @property
    def vault_dir(self) -> Path:
        return self.data_dir / "vault"

    def sefin_url(self, ambiente: str) -> str:
        return {"producao": self.sefin_url_producao,
                "producao_restrita": self.sefin_url_restrita}[ambiente]

    def adn_url(self, ambiente: str = "producao") -> str:
        return {"producao": self.adn_url_producao,
                "producao_restrita": self.adn_url_restrita}[ambiente]

    def master_key_bytes(self) -> bytes:
        if self.master_key:
            return self.master_key.get_secret_value().strip().encode()
        if self.master_key_file and self.master_key_file.exists():
            return self.master_key_file.read_bytes().strip()
        raise MasterKeyAusente(
            "Master key do cofre ausente: defina NFSE_MASTER_KEY ou NFSE_MASTER_KEY_FILE "
            "(gere uma com: python -c \"from cryptography.fernet import Fernet; "
            "print(Fernet.generate_key().decode())\")")

    def criar_diretorios(self) -> None:
        for d in (self.storage_dir, self.storage_homolog_dir, self.vault_dir):
            d.mkdir(parents=True, exist_ok=True)


@lru_cache
def get_settings() -> Settings:
    return Settings()
