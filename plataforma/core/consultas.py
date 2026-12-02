"""Consultas públicas de apoio ao cadastro: CNPJ (cartão CNPJ) e CEP.

São conveniências de preenchimento, nunca fonte de verdade fiscal: o operador
confere e pode sobrescrever tudo. Por isso toda falha é tolerada — a tela
continua funcionando com digitação manual.

Fontes:
  - CNPJ: ``minhareceita.org`` (base aberta do CNPJ da Receita Federal).
  - CEP: ``viacep.com.br`` — devolve também o código IBGE de 7 dígitos, que é
    o ``cLocEmi``/``cLocPrestacao`` exigido pelo padrão nacional.

O único dado que sai daqui é o próprio CNPJ ou CEP consultado.
"""
import json
import re
import urllib.error
import urllib.request

UA = "nfse-plataforma/1.0"
TIMEOUT = 12
URL_CNPJ = "https://minhareceita.org/{}"
URL_CEP = "https://viacep.com.br/ws/{}/json/"


class ConsultaIndisponivel(RuntimeError):
    """A fonte externa não respondeu ou respondeu fora do previsto."""


class NaoEncontrado(LookupError):
    pass


def _digitos(v: str) -> str:
    return re.sub(r"\D", "", v or "")


def _buscar(url: str) -> dict:
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT) as r:  # noqa: S310 (URL fixa, https)
            dados = json.load(r)
    except urllib.error.HTTPError as e:
        if e.code == 404:
            raise NaoEncontrado("não encontrado na base pública") from e
        raise ConsultaIndisponivel(f"a base pública respondeu {e.code}") from e
    except (urllib.error.URLError, TimeoutError, ValueError, json.JSONDecodeError) as e:
        raise ConsultaIndisponivel(f"não foi possível consultar agora: {e}") from e
    if not isinstance(dados, dict):
        raise ConsultaIndisponivel("resposta inesperada da base pública")
    return dados


def _telefone(d: dict) -> str | None:
    for chave in ("ddd_telefone_1", "ddd_telefone_2"):
        fone = _digitos(d.get(chave) or "")
        if 10 <= len(fone) <= 11:
            return fone
    return None


def _regime(d: dict) -> str | None:
    if d.get("opcao_pelo_mei"):
        return "mei"
    if d.get("opcao_pelo_simples"):
        return "simples"
    return None


def cnpj(valor: str) -> dict:
    """Dados cadastrais do CNPJ, no formato do cadastro de empresas."""
    num = _digitos(valor)
    if len(num) != 14:
        raise ValueError("CNPJ deve ter 14 dígitos")
    d = _buscar(URL_CNPJ.format(num))
    tipo = (d.get("descricao_tipo_de_logradouro") or "").strip()
    rua = (d.get("logradouro") or "").strip()
    ibge = _digitos(str(d.get("codigo_municipio_ibge") or ""))
    return {
        "cnpj": num,
        "razao_social": (d.get("razao_social") or "").strip() or None,
        "nome_fantasia": (d.get("nome_fantasia") or "").strip() or None,
        "situacao": (d.get("descricao_situacao_cadastral") or "").strip() or None,
        "cep": _digitos(d.get("cep") or "") or None,
        "logradouro": (f"{tipo} {rua}".strip() if tipo else rua) or None,
        "numero": (str(d.get("numero") or "").strip()) or None,
        "complemento": (d.get("complemento") or "").strip() or None,
        "bairro": (d.get("bairro") or "").strip() or None,
        "municipio": (d.get("municipio") or "").strip().title() or None,
        "uf": (d.get("uf") or "").strip().upper() or None,
        "codigo_municipio": ibge if len(ibge) == 7 else None,
        "telefone": _telefone(d),
        "email": (d.get("email") or "").strip().lower() or None,
        "regime": _regime(d),
    }


def cep(valor: str) -> dict:
    """Endereço do CEP, com o código IBGE do município (7 dígitos)."""
    num = _digitos(valor)
    if len(num) != 8:
        raise ValueError("CEP deve ter 8 dígitos")
    d = _buscar(URL_CEP.format(num))
    if d.get("erro"):
        raise NaoEncontrado("CEP não encontrado")
    ibge = _digitos(d.get("ibge") or "")
    return {
        "cep": num,
        "logradouro": (d.get("logradouro") or "").strip() or None,
        "complemento": (d.get("complemento") or "").strip() or None,
        "bairro": (d.get("bairro") or "").strip() or None,
        "municipio": (d.get("localidade") or "").strip() or None,
        "uf": (d.get("uf") or "").strip().upper() or None,
        "codigo_municipio": ibge if len(ibge) == 7 else None,
    }
