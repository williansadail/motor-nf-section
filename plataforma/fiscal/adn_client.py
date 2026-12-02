"""Cliente da API do Ambiente de Dados Nacional (ADN) — distribuição de DF-e e
consultas por chave. Sem DB. A sessão mTLS vem de `core.mtls.sessao_mtls`
(chave privada nunca em disco); o objeto recebe uma `requests.Session` já
autenticada para que os testes injetem um transporte falso.

Endpoints (padrão nacional, base ``https://adn.nfse.gov.br/contribuintes``):
  GET /DFe/{nsu}[?cnpjConsulta=]      -> até 50 DF-e a partir do NSU (404 = fim da fila)
  GET /NFSe/{chave}                   -> XML de uma NFS-e (gzip+base64)
  GET /NFSe/{chave}/Eventos           -> eventos da nota (formato CONFIRMAR NO MANUAL —
                                         o parser aceita lista de itens com XML gzip+b64)
"""
import base64
import gzip
import time
from collections.abc import Iterator
from contextlib import contextmanager

import requests

from ..core.config import get_settings
from ..core.mtls import sessao_mtls


class AdnError(Exception):
    pass


def _decodificar(xml_b64: str) -> bytes:
    raw = base64.b64decode(xml_b64)
    try:
        return gzip.decompress(raw)
    except (gzip.BadGzipFile, OSError):
        return raw  # alguns retornos vêm sem gzip


def _primeiro(d: dict, *chaves: str):
    for k in chaves:
        if k in d and d[k] not in (None, ""):
            return d[k]
    lower = {str(k).lower(): v for k, v in d.items()}
    for k in chaves:
        if k.lower() in lower and lower[k.lower()] not in (None, ""):
            return lower[k.lower()]
    return None


class AdnClient:
    def __init__(self, session: requests.Session, base_url: str, cnpj_consulta: str | None = None,
                 timeout: int = 60):
        self.session = session
        self.base = base_url.rstrip("/")
        self.cnpj_consulta = cnpj_consulta
        self.timeout = timeout
        self.session.headers.setdefault("Accept", "application/json")

    # ---- transporte -------------------------------------------------------
    def _get(self, url: str, tentativas: int = 3) -> requests.Response:
        for i in range(tentativas):
            try:
                r = self.session.get(url, timeout=self.timeout)
                if r.status_code == 429:
                    time.sleep(2 ** (i + 1))
                    continue
                return r
            except requests.RequestException as e:
                if i == tentativas - 1:
                    raise AdnError(f"Falha de rede após {tentativas} tentativas: {e}") from e
                time.sleep(2 ** i)
        raise AdnError("Rate limit persistente na API do ADN")

    @staticmethod
    def _erro_http(r: requests.Response, contexto: str) -> AdnError:
        if r.status_code == 403:
            return AdnError(f"403 em {contexto} — acesso negado. Verifique se o certificado é do CNPJ "
                            "consultado (ou de CNPJ com vínculo nos documentos) e se a procuração "
                            "eletrônica está válida no e-CAC.")
        return AdnError(f"ADN respondeu {r.status_code} em {contexto}: {r.text[:300]}")

    # ---- distribuição -----------------------------------------------------
    def distribuir_dfe(self, ultimo_nsu: int) -> list[dict]:
        """Próximo lote a partir do último NSU conhecido: ``[{"nsu": int, "xml": bytes}]``.
        Lista vazia = fim da fila (estado esperado, não erro)."""
        url = f"{self.base}/DFe/{ultimo_nsu}"
        if self.cnpj_consulta:
            url += f"?cnpjConsulta={self.cnpj_consulta}"
        r = self._get(url)
        if r.status_code == 404:
            return []
        if r.status_code != 200:
            raise self._erro_http(r, f"DFe/{ultimo_nsu}")
        payload = r.json()
        lote = _primeiro(payload, "LoteDFe", "loteDFe", "documentos") or []
        docs = []
        for item in lote:
            xml_b64 = _primeiro(item, "ArquivoXml", "arquivoXml", "xml")
            if not xml_b64:
                continue
            nsu = int(_primeiro(item, "NSU", "nsu") or 0)
            docs.append({"nsu": nsu, "xml": _decodificar(xml_b64)})
        return docs

    # ---- consultas por chave ---------------------------------------------
    def nfse_por_chave(self, chave: str) -> bytes | None:
        r = self._get(f"{self.base}/NFSe/{chave}")
        if r.status_code == 404:
            return None
        if r.status_code != 200:
            raise self._erro_http(r, f"NFSe/{chave}")
        return self._xml_da_resposta(r)

    def eventos_por_chave(self, chave: str) -> list[bytes]:
        """XMLs dos eventos da nota. Tolerante ao formato (lista direta, ou
        objeto com lista sob `eventos`/`LoteDFe`/`documentos`)."""
        r = self._get(f"{self.base}/NFSe/{chave}/Eventos")
        if r.status_code == 404:
            return []
        if r.status_code != 200:
            raise self._erro_http(r, f"NFSe/{chave}/Eventos")
        payload = r.json()
        itens = payload if isinstance(payload, list) else (
            _primeiro(payload, "eventos", "Eventos", "LoteDFe", "documentos") or [])
        out = []
        for item in itens:
            b64 = item if isinstance(item, str) else _primeiro(item, "ArquivoXml", "arquivoXml", "xml")
            if b64:
                out.append(_decodificar(b64))
        return out

    @staticmethod
    def _xml_da_resposta(r: requests.Response) -> bytes:
        ct = r.headers.get("content-type", "")
        if "json" in ct:
            payload = r.json()
            b64 = _primeiro(payload, "ArquivoXml", "arquivoXml", "xml", "nfseXmlGZipB64")
            if not b64:
                raise AdnError("Resposta JSON sem XML")
            return _decodificar(b64)
        return r.content


@contextmanager
def cliente_adn(pfx: bytes, senha: str, *, ambiente: str = "producao",
                cnpj_consulta: str | None = None) -> Iterator[AdnClient]:
    """Abre uma sessão mTLS (memfd) e devolve o cliente; fecha tudo no fim."""
    with sessao_mtls(pfx, senha) as s:
        yield AdnClient(s, get_settings().adn_url(ambiente), cnpj_consulta=cnpj_consulta)
