"""Distribuição NF-e (modelo 55), NT 2014.002 v1.40.

Fontes oficiais consultadas em 21/10/2026:
https://www.nfe.fazenda.gov.br/portal/WebServices.aspx
https://hom.nfe.fazenda.gov.br/Portal/informe.aspx?Informe=R%2F52iNPKnGs%3D&ehCTG=false
https://hom.nfe.fazenda.gov.br/PORTAL/listaConteudo.aspx?tipoConteudo=04BIflQt1aY%3D

Somente distNSU. Não envia manifestação nem altera documentos no fisco.
"""
import base64
import binascii
import io
import re
import zlib
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from gzip import GzipFile

import requests
from lxml import etree

from plataforma.core.cofre import _documento_icp_brasil, abrir_pfx, ler_certificado
from plataforma.core.config import get_settings
from plataforma.core.identificadores import normalizar_cnpj
from plataforma.core.mtls import sessao_mtls

NS = "http://www.portalfiscal.inf.br/nfe"
WSDL = f"{NS}/wsdl/NFeDistribuicaoDFe"
SOAP = "http://www.w3.org/2003/05/soap-envelope"
ENDPOINTS = {
    "producao": "https://www1.nfe.fazenda.gov.br/NFeDistribuicaoDFe/NFeDistribuicaoDFe.asmx",
    "homologacao": "https://hom1.nfe.fazenda.gov.br/NFeDistribuicaoDFe/NFeDistribuicaoDFe.asmx",
}
UFS = dict(zip(
    "RO AC AM RR PA AP TO MA PI CE RN PB PE AL SE BA MG ES RJ SP PR SC RS MS MT GO DF".split(),
    "11 12 13 14 15 16 17 21 22 23 24 25 26 27 28 29 31 32 33 35 41 42 43 50 51 52 53".split(), strict=True))
MAX_XML = 8 * 1024 * 1024
MAX_COMPRIMIDO = 4 * 1024 * 1024
MAX_BASE64 = ((MAX_COMPRIMIDO + 2) // 3) * 4 + 8192
MAX_RESPOSTA = 32 * 1024 * 1024
MAX_LOTE = 50


class FalhaNfe(ValueError):
    """Erro de protocolo/credencial seguro para apresentar ao operador."""

    def __init__(self, mensagem, *, permanente=False, http_status=None, retry_after=None):
        super().__init__(mensagem)
        self.permanente = permanente
        self.http_status = http_status
        self.retry_after = retry_after


def documento_cnpj(valor: str) -> str:
    """Preserva CNPJ alfanumérico, retirando apenas a máscara conhecida."""
    try:
        return normalizar_cnpj(valor)
    except ValueError as exc:
        raise FalhaNfe("CNPJ inválido para consultar a distribuição de NF-e.") from exc


def xml_seguro(conteudo: bytes):
    if not conteudo or len(conteudo) > MAX_XML:
        raise FalhaNfe("XML vazio ou acima do limite permitido.")
    try:
        arvore = etree.fromstring(conteudo, etree.XMLParser(
            resolve_entities=False, no_network=True, load_dtd=False, huge_tree=False))
    except (etree.XMLSyntaxError, ValueError) as exc:
        raise FalhaNfe("XML fiscal inválido.") from exc
    if arvore.getroottree().docinfo.doctype:
        raise FalhaNfe("XML com DTD não é permitido.")
    return arvore


def decodificar_doczip(conteudo: bytes) -> bytes:
    """Devolve XML original sem reserializá-lo; limita base64 e expansão gzip.

    CapturaFiscal.conteudo contém exatamente o texto base64 recebido em docZip.
    Mesmo um conteúdo inválido pode ser mantido na quarentena para inspeção.
    """
    if len(conteudo) > MAX_BASE64:
        raise FalhaNfe("docZip acima do limite permitido.")
    try:
        comprimido = base64.b64decode(b"".join(conteudo.split()), validate=True)
        if len(comprimido) > MAX_COMPRIMIDO:
            raise FalhaNfe("docZip comprimido acima do limite permitido.")
        with GzipFile(fileobj=io.BytesIO(comprimido)) as arquivo:
            xml = arquivo.read(MAX_XML + 1)
    except (binascii.Error, OSError, EOFError, zlib.error) as exc:
        raise FalhaNfe("docZip não contém base64/gzip válido.") from exc
    if not xml or len(xml) > MAX_XML:
        raise FalhaNfe("XML descompactado vazio ou acima do limite permitido.")
    return xml


@dataclass(frozen=True)
class DocumentoDistribuido:
    nsu: int
    schema: str
    conteudo: bytes  # docZip base64 original


@dataclass(frozen=True)
class LoteDistribuicao:
    codigo: str
    motivo: str
    ultimo_nsu: int
    max_nsu: int
    documentos: tuple[DocumentoDistribuido, ...] = ()
    ultimo_nsu_presente: bool = True
    max_nsu_presente: bool = True


def _texto(no, nome):
    return no.findtext(f"{{{NS}}}{nome}", default="").strip()


def ler_resposta(conteudo: bytes, *, ambiente: str = "producao") -> LoteDistribuicao:
    if len(conteudo) > MAX_RESPOSTA:
        raise FalhaNfe("Resposta de distribuição acima do limite permitido.")
    # O envelope pode ser maior que um XML individual.
    try:
        raiz = etree.fromstring(conteudo, etree.XMLParser(
            resolve_entities=False, no_network=True, load_dtd=False, huge_tree=False))
    except (etree.XMLSyntaxError, ValueError) as exc:
        raise FalhaNfe("Resposta XML inválida no serviço NF-e.") from exc
    if raiz.getroottree().docinfo.doctype:
        raise FalhaNfe("Resposta XML com DTD não é permitida.")
    encontrados = [raiz] if raiz.tag == f"{{{NS}}}retDistDFeInt" else raiz.findall(f".//{{{NS}}}retDistDFeInt")
    if len(encontrados) != 1:
        raise FalhaNfe("Serviço não retornou um único resultado de distribuição NF-e.")
    ret = encontrados[0]
    if _texto(ret, "tpAmb") != ("1" if ambiente == "producao" else "2"):
        raise FalhaNfe("Ambiente da resposta de distribuição divergente.")
    codigo = _texto(ret, "cStat")
    if not re.fullmatch(r"[0-9]{3}", codigo):
        raise FalhaNfe("Código de retorno inválido no serviço NF-e.")
    def nsu(nome):
        texto = _texto(ret, nome)
        if not texto and codigo not in {"137", "138"}:
            return 0
        if not re.fullmatch(r"[0-9]{1,15}", texto):
            raise FalhaNfe("NSU inválido na resposta do serviço NF-e.")
        return int(texto)
    ultimo, maximo = nsu("ultNSU"), nsu("maxNSU")
    if codigo in {"137", "138"} and ultimo > maximo:
        raise FalhaNfe("Sequência de NSU inconsistente no serviço NF-e.")
    docs = ret.findall(f"{{{NS}}}loteDistDFeInt/{{{NS}}}docZip")
    if len(docs) > MAX_LOTE or (codigo != "138" and docs):
        raise FalhaNfe("Lote de documentos incompatível com o protocolo NF-e.")
    itens = []
    anteriores = set()
    for doc in docs:
        sequencia, schema = doc.get("NSU", ""), doc.get("schema", "")
        if not re.fullmatch(r"[0-9]{1,15}", sequencia) or not 0 < int(sequencia) <= ultimo:
            raise FalhaNfe("NSU de documento fora da sequência retornada.")
        if int(sequencia) in anteriores:
            raise FalhaNfe("NSU duplicado no lote retornado pelo serviço NF-e.")
        anteriores.add(int(sequencia))
        if not schema or len(schema) > 120 or len(doc.text or "") > MAX_BASE64:
            raise FalhaNfe("Metadados de docZip inválidos ou acima do limite.")
        itens.append(DocumentoDistribuido(int(sequencia), schema, (doc.text or "").encode("utf-8")))
    if codigo == "138" and not itens:
        raise FalhaNfe("Serviço indicou documentos, mas retornou lote vazio.")
    return LoteDistribuicao(codigo, _texto(ret, "xMotivo")[:500], ultimo, maximo, tuple(itens),
                           bool(_texto(ret, "ultNSU")), bool(_texto(ret, "maxNSU")))


def requisicao_distribuicao(cnpj: str, uf: str, ultimo_nsu: int, ambiente="producao") -> bytes:
    if ambiente not in ENDPOINTS or uf not in UFS or not 0 <= ultimo_nsu <= 999999999999999:
        raise FalhaNfe("Ambiente, UF ou cursor inválido para distribuição NF-e.", permanente=True)
    envelope = etree.Element(f"{{{SOAP}}}Envelope", nsmap={"soap12": SOAP})
    corpo = etree.SubElement(envelope, f"{{{SOAP}}}Body")
    operacao = etree.SubElement(corpo, f"{{{WSDL}}}nfeDistDFeInteresse", nsmap={None: WSDL})
    dados = etree.SubElement(operacao, f"{{{WSDL}}}nfeDadosMsg")
    consulta = etree.SubElement(dados, f"{{{NS}}}distDFeInt", versao="1.01", nsmap={None: NS})
    for nome, valor in (("tpAmb", "1" if ambiente == "producao" else "2"),
                        ("cUFAutor", UFS[uf]), ("CNPJ", documento_cnpj(cnpj))):
        etree.SubElement(consulta, f"{{{NS}}}{nome}").text = valor
    dist = etree.SubElement(consulta, f"{{{NS}}}distNSU")
    etree.SubElement(dist, f"{{{NS}}}ultNSU").text = f"{ultimo_nsu:015d}"
    return etree.tostring(envelope, xml_declaration=True, encoding="utf-8")


def validar_certificado(pfx: bytes, senha: str, cnpj: str) -> None:
    _, cert, _ = abrir_pfx(pfx, senha)
    if not cert.not_valid_before_utc <= datetime.now(UTC) <= cert.not_valid_after_utc:
        raise FalhaNfe("Certificado fora do período de validade para consulta NF-e.")
    documento = _documento_icp_brasil(cert)
    try:
        base = documento_cnpj(documento)[:8]
    except FalhaNfe as exc:
        raise FalhaNfe("O serviço NF-e exige certificado e-CNPJ do mesmo CNPJ base do consultado.") from exc
    if base != documento_cnpj(cnpj)[:8]:
        raise FalhaNfe("O certificado não pertence ao CNPJ base consultado na NF-e; procuração não substitui essa regra.")


class ClienteDistribuicaoNfe:
    def __init__(self, sessao, empresa, *, ambiente="producao"):
        self.sessao, self.empresa, self.ambiente = sessao, empresa, ambiente

    def consultar(self, ultimo_nsu: int) -> LoteDistribuicao:
        dados = requisicao_distribuicao(self.empresa.cnpj, (self.empresa.uf or "").upper(), ultimo_nsu, self.ambiente)
        try:
            endpoint = getattr(get_settings(), f"nfe_url_{self.ambiente}", ENDPOINTS[self.ambiente])
            with self.sessao.post(endpoint, data=dados, timeout=(10, 40), stream=True, allow_redirects=False,
                                 headers={"Content-Type": f'application/soap+xml; charset=utf-8; action="{WSDL}/nfeDistDFeInteresse"',
                                          "Accept": "application/soap+xml, text/xml"}) as resposta:
                status = resposta.status_code
                if 300 <= status < 400:
                    raise FalhaNfe("Redirecionamento do serviço NF-e recusado para evitar repetir a consulta. Revise o endereço configurado.",
                                   permanente=True, http_status=status)
                if status >= 400:
                    from email.utils import parsedate_to_datetime

                    valor = resposta.headers.get("Retry-After", "")
                    retry_after = None
                    try:
                        retry_after = (datetime.now(UTC) + timedelta(seconds=int(valor))
                                       if valor.isdigit() else parsedate_to_datetime(valor))
                    except (TypeError, ValueError, OverflowError):
                        pass
                    raise FalhaNfe(f"Serviço de distribuição NF-e respondeu HTTP {status}. "
                                   "A captura respeitará a espera indicada; erros de configuração exigem correção.",
                                   permanente=status not in {408, 425, 429} and status < 500,
                                   http_status=status, retry_after=retry_after)
                partes, tamanho = [], 0
                for parte in resposta.iter_content(chunk_size=65536):
                    tamanho += len(parte)
                    if tamanho > MAX_RESPOSTA:
                        raise FalhaNfe("Resposta de distribuição acima do limite permitido.")
                    partes.append(parte)
        except requests.exceptions.SSLError as exc:
            raise FalhaNfe("Falha de validação TLS no serviço NF-e. Corrija certificado, endereço ou confiança da conexão antes de tentar novamente.",
                           permanente=True) from exc
        except requests.RequestException as exc:
            # Exceções requests podem conter URL, corpo e detalhes de certificados.
            raise FalhaNfe("Falha de comunicação com a distribuição NF-e. O cursor foi preservado.") from exc
        return ler_resposta(b"".join(partes), ambiente=self.ambiente)


@contextmanager
def cliente_empresa(empresa):
    if get_settings().ui_teste:
        raise FalhaNfe("Consultas externas de NF-e estão bloqueadas no ambiente de demonstração.")
    certificado = empresa.certificado
    if certificado is None:
        raise FalhaNfe("Cadastre um certificado e-CNPJ A1 para consultar NF-e.", permanente=True)
    try:
        pfx, senha = ler_certificado(certificado.vault_ref)
        validar_certificado(pfx, senha, empresa.cnpj)
    except FalhaNfe as exc:
        raise FalhaNfe(str(exc), permanente=True) from exc
    except (ValueError, OSError) as exc:
        raise FalhaNfe("Não foi possível abrir o certificado cadastrado para consulta NF-e.", permanente=True) from exc
    try:
        with sessao_mtls(pfx, senha) as sessao:
            yield ClienteDistribuicaoNfe(sessao, empresa)
    finally:
        del pfx, senha
