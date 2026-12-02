"""Normalização de identificadores do cadastro, sem conversão destrutiva."""
import re


def normalizar_cnpj(valor: str) -> str:
    """Aceita pontuação de apresentação e preserva os caracteres do novo CNPJ.

    Confere a forma, sem substituir a validação cadastral da fonte oficial.
    Não calcula dígitos verificadores, mantendo a compatibilidade do cadastro.
    """
    if not isinstance(valor, str):
        raise ValueError("CNPJ deve ser informado como texto")
    cnpj = re.sub(r"[./\-\s]", "", valor).upper()
    if not re.fullmatch(r"[A-Z0-9]{12}[0-9]{2}", cnpj):
        raise ValueError("CNPJ deve ter 14 caracteres: 12 alfanuméricos e 2 dígitos verificadores")
    return cnpj
