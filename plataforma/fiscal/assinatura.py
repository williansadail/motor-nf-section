"""Assinatura XML-DSig enveloped dos documentos do padrão nacional (DPS e
pedidos de evento), no perfil aceito pelo SEFIN Nacional e observado nas NFS-e
reais autorizadas em 2026:

  - CanonicalizationMethod: C14N 1.0 inclusivo (REC-xml-c14n-20010315)
  - SignatureMethod: rsa-sha256
  - Reference URI="#<Id do elemento inf*>", Transforms: enveloped-signature + C14N
  - DigestMethod: sha256
  - KeyInfo/X509Data/X509Certificate: o certificado do assinante (sem cadeia)

A chave privada vem do .pfx do cofre e vive só em memória neste processo;
nada é gravado em disco. Sem xmlsec: canonicalização pelo lxml e assinatura
pela `cryptography` — o mesmo que o .NET do SEFIN faz na verificação.
"""
import base64
import hashlib

from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding, rsa
from cryptography.x509 import load_der_x509_certificate
from lxml import etree

from ..core.cofre import abrir_pfx

DS = "http://www.w3.org/2000/09/xmldsig#"
ALG_C14N = "http://www.w3.org/TR/2001/REC-xml-c14n-20010315"
ALG_RSA_SHA256 = "http://www.w3.org/2001/04/xmldsig-more#rsa-sha256"
ALG_ENVELOPED = "http://www.w3.org/2000/09/xmldsig#enveloped-signature"
ALG_SHA256 = "http://www.w3.org/2001/04/xmlenc#sha256"
ALG_EXC_C14N = "http://www.w3.org/2001/10/xml-exc-c14n#"
# (exclusivo?, com comentários?) por URI de algoritmo de canonicalização
_C14N = {
    ALG_C14N: (False, False),
    "http://www.w3.org/TR/2001/REC-xml-c14n-20010315#WithComments": (False, True),
    ALG_EXC_C14N: (True, False),
    "http://www.w3.org/2001/10/xml-exc-c14n#WithComments": (True, True),
}


class AssinaturaInvalida(ValueError):
    pass


def _c14n(el: etree._Element, alg: str = ALG_C14N) -> bytes:
    """Forma canônica do subárvore `el`, no algoritmo `alg`.

    O lxml/libxml2 (≥ 2.14) emite ``xmlns=""`` espúrios nos descendentes quando
    canonicaliza um elemento **aninhado no próprio documento** — o resultado
    diverge do xmlsec1 e do .NET do SEFIN (rejeição E0714). Serializar o
    subárvore e reparseá-lo isoladamente devolve a forma correta: a
    serialização já materializa no elemento de topo os namespaces herdados,
    que é justamente o que o C14N inclusivo exige."""
    exclusivo, comentarios = _C14N.get(alg, (False, False))
    isolado = etree.fromstring(etree.tostring(el))
    return etree.tostring(isolado, method="c14n", exclusive=exclusivo, with_comments=comentarios)


def _reparse(raiz: etree._Element) -> etree._Element:
    """Árvores montadas por API (SubElement) carregam nós de namespace que fazem
    o C14N do lxml emitir ``xmlns=""`` espúrios; serializar e reparsear
    normaliza — só depois disso digest e assinatura são calculados."""
    return etree.fromstring(etree.tostring(raiz))


def _elemento_com_id(raiz: etree._Element, tag_local: str | None) -> etree._Element:
    if tag_local:
        for el in raiz.iter():
            if etree.QName(el).localname == tag_local and el.get("Id"):
                return el
        raise AssinaturaInvalida(f"elemento <{tag_local}> com atributo Id não encontrado")
    for el in raiz.iter():
        if el.get("Id"):
            return el
    raise AssinaturaInvalida("nenhum elemento com atributo Id para referenciar")


def _digest_envelopado(raiz: etree._Element, id_alvo: str, alg: str = ALG_C14N) -> str:
    """Digest do elemento `Id=id_alvo` após o transform enveloped-signature
    (sem nenhum <Signature>) e a canonicalização `alg`, calculado numa cópia limpa."""
    doc = _reparse(raiz)
    for s in list(doc.iter(f"{{{DS}}}Signature")):
        s.getparent().remove(s)
    alvo = next((el for el in doc.iter() if el.get("Id") == id_alvo), None)
    if alvo is None:
        raise AssinaturaInvalida(f"Reference URI #{id_alvo} não aponta para um elemento")
    return base64.b64encode(hashlib.sha256(_c14n(alvo, alg)).digest()).decode()


def assinar(xml: bytes, pfx: bytes, senha: str, *, tag: str = "infDPS") -> bytes:
    """Assina o primeiro elemento `<tag Id=...>` e devolve o XML com o
    <Signature> como último filho da raiz."""
    chave, cert, _cadeia = abrir_pfx(pfx, senha)
    if not isinstance(chave, rsa.RSAPrivateKey):
        raise AssinaturaInvalida("o certificado não possui chave RSA")
    raiz = etree.fromstring(xml)
    alvo = _elemento_com_id(raiz, tag)
    for antiga in raiz.findall(f"{{{DS}}}Signature"):
        raiz.remove(antiga)
    id_alvo = alvo.get("Id")
    digest = _digest_envelopado(raiz, id_alvo)

    sig = etree.SubElement(raiz, f"{{{DS}}}Signature", nsmap={None: DS})
    si = etree.SubElement(sig, f"{{{DS}}}SignedInfo")
    etree.SubElement(si, f"{{{DS}}}CanonicalizationMethod", Algorithm=ALG_C14N)
    etree.SubElement(si, f"{{{DS}}}SignatureMethod", Algorithm=ALG_RSA_SHA256)
    ref = etree.SubElement(si, f"{{{DS}}}Reference", URI=f"#{id_alvo}")
    tr = etree.SubElement(ref, f"{{{DS}}}Transforms")
    etree.SubElement(tr, f"{{{DS}}}Transform", Algorithm=ALG_ENVELOPED)
    etree.SubElement(tr, f"{{{DS}}}Transform", Algorithm=ALG_C14N)
    etree.SubElement(ref, f"{{{DS}}}DigestMethod", Algorithm=ALG_SHA256)
    etree.SubElement(ref, f"{{{DS}}}DigestValue").text = digest
    etree.SubElement(sig, f"{{{DS}}}SignatureValue")
    ki = etree.SubElement(sig, f"{{{DS}}}KeyInfo")
    x509 = etree.SubElement(ki, f"{{{DS}}}X509Data")
    etree.SubElement(x509, f"{{{DS}}}X509Certificate").text = base64.b64encode(
        cert.public_bytes(serialization.Encoding.DER)).decode()

    doc = _reparse(raiz)
    si_limpo = doc.find(f"{{{DS}}}Signature/{{{DS}}}SignedInfo")
    valor = chave.sign(_c14n(si_limpo), padding.PKCS1v15(), hashes.SHA256())
    doc.find(f"{{{DS}}}Signature/{{{DS}}}SignatureValue").text = base64.b64encode(valor).decode()
    return etree.tostring(doc, xml_declaration=True, encoding="UTF-8")


def verificar(xml: bytes) -> bool:
    """Confere digest e assinatura com o certificado embutido, honrando os
    algoritmos de canonicalização declarados (o SEFIN assina a NFS-e com
    C14N exclusivo com comentários; a DPS, com C14N inclusivo). Levanta
    AssinaturaInvalida com a razão quando não confere."""
    raiz = etree.fromstring(xml)
    sig = raiz.find(f"{{{DS}}}Signature")
    if sig is None:
        raise AssinaturaInvalida("XML sem <Signature>")
    si = sig.find(f"{{{DS}}}SignedInfo")
    alg_si = si.find(f"{{{DS}}}CanonicalizationMethod").get("Algorithm", ALG_C14N)
    ref = si.find(f"{{{DS}}}Reference")
    uri = (ref.get("URI") or "").lstrip("#")
    alg_ref = ALG_C14N
    for t in ref.iter(f"{{{DS}}}Transform"):
        if t.get("Algorithm") in _C14N:
            alg_ref = t.get("Algorithm")
    esperado = ref.findtext(f"{{{DS}}}DigestValue", "").strip()
    if _digest_envelopado(raiz, uri, alg_ref) != esperado:
        raise AssinaturaInvalida("DigestValue não confere com o conteúdo assinado")
    cert_b64 = sig.findtext(f".//{{{DS}}}X509Certificate", "").strip()
    cert = load_der_x509_certificate(base64.b64decode(cert_b64))
    valor = base64.b64decode(sig.findtext(f"{{{DS}}}SignatureValue", "").strip())
    try:
        cert.public_key().verify(valor, _c14n(si, alg_si), padding.PKCS1v15(), hashes.SHA256())
    except Exception as e:  # noqa: BLE001
        raise AssinaturaInvalida(f"SignatureValue inválido: {e}") from e
    return True


def certificado_da_assinatura(xml: bytes):
    """Certificado X.509 embutido no <Signature> (para exibir titular/validade)."""
    raiz = etree.fromstring(xml)
    b64 = raiz.findtext(f".//{{{DS}}}X509Certificate", "").strip()
    if not b64:
        return None
    return load_der_x509_certificate(base64.b64decode(b64))
