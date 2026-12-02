"""Cliente do SEFIN Nacional — envio de DPS, registro de eventos (cancelamento
e substituição) e consultas por chave ou por Id. Sem DB. A sessão mTLS vem de
`core.mtls.sessao_mtls`; os testes injetam uma `requests.Session` falsa.

Endpoints (base produção ``https://sefin.nfse.gov.br/SefinNacional``; a base da
produção restrita está em `Settings.sefin_url_restrita` — CONFIRMAR NO MANUAL se
leva ``/API/``; o doctor testa as duas variantes):

  POST /nfse                 body {"dpsXmlGZipB64": "<gzip+base64 da DPS assinada>"}
                             201 → {"chaveAcesso", "idDps", "nfseXmlGZipB64", "dataHoraProcessamento", …}
                             4xx → {"erros": [{"Codigo", "Descricao", "Complemento"}]}
  GET  /nfse/{chave}         → {"nfseXmlGZipB64": …}  (404 = não existe)
  GET  /dps/{idDps}          → {"chaveAcesso": …}      (404 = DPS nunca processada)
  POST /nfse/{chave}/eventos body {"pedidoRegistroEventoXmlGZipB64": "<gzip+base64 do pedido assinado>"}
                             201 → {"eventoXmlGZipB64", "idEvento", "nSeqEvento", …}
                             4xx → mesma lista de erros do POST /nfse
  GET  /nfse/{chave}/eventos/{tipo}  → evento já registrado (404 = nunca registrado)

Classificação dos desfechos — é ela que a fila de emissão usa para decidir:
  - `SefinRejeicao`     : o SEFIN recebeu, validou e RECUSOU (definitivo, com códigos)
  - `SefinIndisponivel` : rede/timeout/5xx — NÃO se sabe se a DPS foi processada;
                          a emissão vai para `reconciliando` e nunca é reenviada às cegas.
"""
import base64
import gzip
import json
import time
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field

import requests

from ..core.config import get_settings
from ..core.mtls import sessao_mtls

CAMPO_DPS = "dpsXmlGZipB64"
CAMPO_EVENTO = "pedidoRegistroEventoXmlGZipB64"


class SefinError(Exception):
    pass


class SefinRejeicao(SefinError):
    def __init__(self, erros: list[dict], http_status: int, bruto: dict | None = None):
        self.erros = erros
        self.http_status = http_status
        self.bruto = bruto or {}
        resumo = "; ".join(f"{e.get('codigo', '?')}: {e.get('descricao', '')}" for e in erros[:5])
        super().__init__(resumo or f"HTTP {http_status}")


class SefinIndisponivel(SefinError):
    """Desfecho desconhecido: a DPS pode ou não ter sido processada."""


@dataclass
class RespostaEvento:
    """Desfecho de um POST /nfse/{chave}/eventos aceito pelo SEFIN."""
    id_evento: str | None
    tipo_evento: str | None
    n_seq_evento: int | None
    xml_evento: bytes
    data_hora_processamento: str | None = None
    bruto: dict = field(default_factory=dict)


@dataclass
class RespostaSefin:
    chave_acesso: str
    id_dps: str | None
    xml_nfse: bytes
    data_hora_processamento: str | None = None
    bruto: dict = field(default_factory=dict)


def comprimir(xml: bytes) -> str:
    return base64.b64encode(gzip.compress(xml)).decode()


def descomprimir(b64: str) -> bytes:
    raw = base64.b64decode(b64)
    try:
        return gzip.decompress(raw)
    except (gzip.BadGzipFile, OSError):
        return raw


def _primeiro(d: dict, *chaves: str):
    for k in chaves:
        if k in d and d[k] not in (None, ""):
            return d[k]
    lower = {str(k).lower(): v for k, v in d.items()}
    for k in chaves:
        v = lower.get(k.lower())
        if v not in (None, ""):
            return v
    return None


def _json(r: requests.Response) -> dict:
    try:
        payload = r.json()
    except (ValueError, json.JSONDecodeError):
        return {}
    return payload if isinstance(payload, dict) else {"lista": payload}


def _erros(payload: dict, texto: str) -> list[dict]:
    itens = _primeiro(payload, "erros", "Erros", "errors", "mensagens") or []
    out = []
    for it in itens:
        if isinstance(it, dict):
            out.append({"codigo": str(_primeiro(it, "Codigo", "codigo", "code") or ""),
                        "descricao": str(_primeiro(it, "Descricao", "descricao", "Mensagem",
                                                   "mensagem", "message") or ""),
                        "complemento": str(_primeiro(it, "Complemento", "complemento") or "")})
        else:
            out.append({"codigo": "", "descricao": str(it), "complemento": ""})
    if not out:
        msg = _primeiro(payload, "detail", "title", "mensagem", "Mensagem") or texto[:300]
        out.append({"codigo": "", "descricao": str(msg), "complemento": ""})
    return out


def _sem_base64(payload: dict) -> dict:
    """Corpo bruto para guardar em `resposta_sefin` sem o XML em base64."""
    return {k: v for k, v in payload.items()
            if not (isinstance(v, str) and len(v) > 400)}


class SefinClient:
    def __init__(self, session: requests.Session, base_url: str, timeout: int = 60):
        self.session = session
        self.base = base_url.rstrip("/")
        self.timeout = timeout
        self.session.headers.setdefault("Accept", "application/json")

    # ---- transporte -------------------------------------------------------
    def _get(self, url: str, tentativas: int = 3) -> requests.Response:
        for i in range(tentativas):
            try:
                r = self.session.get(url, timeout=self.timeout)
            except requests.RequestException as e:
                if i == tentativas - 1:
                    raise SefinIndisponivel(f"Falha de rede em GET {url}: {e}") from e
                time.sleep(2 ** i)
                continue
            if r.status_code == 429 or r.status_code >= 500:
                if i == tentativas - 1:
                    raise SefinIndisponivel(f"SEFIN respondeu {r.status_code} em GET {url}")
                time.sleep(2 ** (i + 1))
                continue
            return r
        raise SefinIndisponivel(f"GET {url} sem resposta")

    # ---- emissão ----------------------------------------------------------
    def enviar_dps(self, xml_assinado: bytes) -> RespostaSefin:
        """Um único POST — sem retentativa automática: repetir um envio cujo
        desfecho é desconhecido é o que gera nota em duplicidade."""
        url = f"{self.base}/nfse"
        try:
            r = self.session.post(url, json={CAMPO_DPS: comprimir(xml_assinado)}, timeout=self.timeout)
        except requests.RequestException as e:
            raise SefinIndisponivel(f"Falha de rede em POST /nfse: {e}") from e
        payload = _json(r)
        if r.status_code in (200, 201):
            b64 = _primeiro(payload, "nfseXmlGZipB64", "NfseXmlGZipB64", "xml")
            chave = _primeiro(payload, "chaveAcesso", "ChaveAcesso", "chave")
            if not b64 or not chave:
                raise SefinIndisponivel(f"Resposta {r.status_code} sem chave/XML: {r.text[:300]}")
            return RespostaSefin(chave_acesso=str(chave), id_dps=_primeiro(payload, "idDps", "IdDps"),
                                 xml_nfse=descomprimir(b64),
                                 data_hora_processamento=_primeiro(payload, "dataHoraProcessamento",
                                                                   "DataHoraProcessamento"),
                                 bruto=_sem_base64(payload))
        if 400 <= r.status_code < 500 and r.status_code != 429:
            raise SefinRejeicao(_erros(payload, r.text), r.status_code, _sem_base64(payload))
        raise SefinIndisponivel(f"SEFIN respondeu {r.status_code} em POST /nfse: {r.text[:300]}")

    # ---- eventos ----------------------------------------------------------
    def enviar_evento(self, chave: str, xml_assinado: bytes) -> RespostaEvento:
        """Um único POST, pela mesma razão do envio da DPS: repetir um envio de
        desfecho desconhecido registra o evento duas vezes."""
        url = f"{self.base}/nfse/{chave}/eventos"
        try:
            r = self.session.post(url, json={CAMPO_EVENTO: comprimir(xml_assinado)},
                                  timeout=self.timeout)
        except requests.RequestException as e:
            raise SefinIndisponivel(f"Falha de rede em POST /nfse/{chave}/eventos: {e}") from e
        payload = _json(r)
        if r.status_code in (200, 201):
            b64 = _primeiro(payload, "eventoXmlGZipB64", "EventoXmlGZipB64", "xml")
            if not b64:
                raise SefinIndisponivel(f"Resposta {r.status_code} sem o XML do evento: {r.text[:300]}")
            seq = _primeiro(payload, "nSeqEvento", "NSeqEvento", "sequencia")
            return RespostaEvento(
                id_evento=_primeiro(payload, "idEvento", "IdEvento"),
                tipo_evento=_primeiro(payload, "tipoEvento", "TipoEvento"),
                n_seq_evento=int(seq) if str(seq or "").isdigit() else None,
                xml_evento=descomprimir(b64),
                data_hora_processamento=_primeiro(payload, "dataHoraProcessamento",
                                                  "DataHoraProcessamento"),
                bruto=_sem_base64(payload))
        if 400 <= r.status_code < 500 and r.status_code != 429:
            raise SefinRejeicao(_erros(payload, r.text), r.status_code, _sem_base64(payload))
        raise SefinIndisponivel(f"SEFIN respondeu {r.status_code} em POST /nfse/{chave}/eventos: "
                                f"{r.text[:300]}")

    def consultar_evento(self, chave: str, tipo_evento: str) -> bytes | None:
        """XML do evento já registrado para (chave, tipo), ou None se não há.
        Base da reconciliação: diz se o pedido cujo desfecho se perdeu foi ou
        não processado, sem reenviar nada."""
        r = self._get(f"{self.base}/nfse/{chave}/eventos/{tipo_evento}")
        if r.status_code == 404:
            return None
        if r.status_code != 200:
            raise SefinIndisponivel(f"SEFIN respondeu {r.status_code} em GET /nfse/{chave}/eventos")
        ct = r.headers.get("content-type", "")
        if "json" in ct:
            payload = _json(r)
            lista = payload.get("lista") if isinstance(payload.get("lista"), list) else None
            item = (lista or [payload])[0] if (lista or payload) else None
            b64 = _primeiro(item or {}, "eventoXmlGZipB64", "EventoXmlGZipB64", "xml")
            return descomprimir(b64) if b64 else None
        return r.content or None

    # ---- consultas --------------------------------------------------------
    def consultar_dps(self, id_dps: str) -> str | None:
        """Chave de acesso da NFS-e gerada para esta DPS, ou None se o SEFIN
        nunca a processou (base da reconciliação)."""
        r = self._get(f"{self.base}/dps/{id_dps}")
        if r.status_code == 404:
            return None
        if r.status_code != 200:
            raise SefinIndisponivel(f"SEFIN respondeu {r.status_code} em GET /dps/{id_dps}")
        chave = _primeiro(_json(r), "chaveAcesso", "ChaveAcesso", "chave")
        return str(chave) if chave else None

    def consultar_nfse(self, chave: str) -> bytes | None:
        r = self._get(f"{self.base}/nfse/{chave}")
        if r.status_code == 404:
            return None
        if r.status_code != 200:
            raise SefinIndisponivel(f"SEFIN respondeu {r.status_code} em GET /nfse/{chave}")
        ct = r.headers.get("content-type", "")
        if "json" in ct:
            b64 = _primeiro(_json(r), "nfseXmlGZipB64", "NfseXmlGZipB64", "xml", "ArquivoXml")
            if not b64:
                raise SefinIndisponivel("Resposta JSON sem XML da NFS-e")
            return descomprimir(b64)
        return r.content


@contextmanager
def cliente_sefin(pfx: bytes, senha: str, *, ambiente: str) -> Iterator[SefinClient]:
    """Abre uma sessão mTLS (memfd) no ambiente pedido e devolve o cliente."""
    with sessao_mtls(pfx, senha) as s:
        yield SefinClient(s, get_settings().sefin_url(ambiente))
