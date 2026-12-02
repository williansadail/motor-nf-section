"""Validação de XML contra os XSD oficiais do padrão nacional.

Os esquemas vivem em ``plataforma/fiscal/xsd/<versao>/`` exatamente como
distribuídos pelo gov.br/nfse (pacote NFSe-ESQUEMAS_XSD-v1.01-20260209). A
versão é escolhida pelo atributo ``versao`` da raiz do XML, então documentos
1.00 e 1.01 convivem sem configuração.

Ajuste de compatibilidade (não altera os arquivos vendorizados): o XSD 1.01
traz um ``xs:pattern`` escrito com âncoras ``^...$`` (tiposSimples, tipo da
série da DPS). Em regex de XML Schema esses caracteres são literais — o
validador .NET do SEFIN os trata como âncoras, o libxml2 segue a spec e
rejeitaria TODA NFS-e real. Por isso os esquemas são carregados de uma cópia
temporária em que as âncoras são removidas.
"""
import re
import tempfile
from functools import cache
from pathlib import Path

from lxml import etree

XSD_DIR = Path(__file__).resolve().parent / "xsd"
VERSOES = ("1.00", "1.01")
VERSAO_ATUAL = "1.01"

# tipo lógico -> nome do arquivo (o sufixo _vX.YY é acrescentado)
_ARQUIVOS = {
    "DPS": "DPS",
    "NFSe": "NFSe",
    "evento": "evento",
    "pedRegEvento": "pedRegEvento",
}

_RX_ANCORAS = re.compile(r'(<xs:pattern value=")\^?(.*?)\$?("/>)')
_tmp = tempfile.TemporaryDirectory(prefix="nfse-xsd-")   # vive enquanto o processo viver


class XsdInvalido(ValueError):
    def __init__(self, tipo: str, versao: str, erros: list[str]):
        self.tipo, self.versao, self.erros = tipo, versao, erros
        super().__init__(f"{tipo} v{versao} inválido: " + " | ".join(erros[:5]))


@cache
def _dir_corrigido(versao: str) -> Path:
    """Cópia dos XSD da versão com as âncoras ^/$ removidas dos patterns."""
    origem = XSD_DIR / versao
    destino = Path(_tmp.name) / versao
    destino.mkdir(parents=True, exist_ok=True)
    for arq in origem.glob("*.xsd"):
        txt = arq.read_text(encoding="utf-8")
        (destino / arq.name).write_text(_RX_ANCORAS.sub(r"\1\2\3", txt), encoding="utf-8")
    return destino


@cache
def _schema(tipo: str, versao: str) -> etree.XMLSchema:
    if tipo not in _ARQUIVOS:
        raise ValueError(f"Tipo de documento desconhecido: {tipo}")
    if versao not in VERSOES:
        raise ValueError(f"Versão de leiaute não suportada: {versao}")
    caminho = _dir_corrigido(versao) / f"{_ARQUIVOS[tipo]}_v{versao}.xsd"
    return etree.XMLSchema(etree.parse(str(caminho)))


def _raiz(xml: bytes | etree._Element) -> etree._Element:
    if isinstance(xml, (bytes, bytearray)):
        return etree.fromstring(bytes(xml))
    return xml


def versao_do_xml(xml: bytes | etree._Element) -> str:
    """Atributo ``versao`` da raiz (DPS, NFSe, evento, pedRegEvento)."""
    return _raiz(xml).get("versao") or VERSAO_ATUAL


def validar_xsd(xml: bytes | etree._Element, tipo: str, versao: str | None = None) -> None:
    """Levanta XsdInvalido com a lista de erros do lxml; silencioso se válido."""
    raiz = _raiz(xml)
    versao = versao or versao_do_xml(raiz)
    schema = _schema(tipo, versao)
    if not schema.validate(raiz):
        erros = [f"linha {e.line}: {e.message}" for e in schema.error_log]
        raise XsdInvalido(tipo, versao, erros)
