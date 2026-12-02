"""Catálogo de captura independente das permissões e configurações de emissão."""
from sqlalchemy.orm import Session

from .modelos.documentos import EmpresaDocumentosControlados

_CATALOGO = (
    ("nfse", "NFS-e — Serviços", True),
    ("nfe", "NF-e — Mercadorias", True),
    ("cte", "CT-e — Transporte", False),
    ("mdfe", "MDF-e — Manifesto", False),
)


def catalogo_tipos() -> list[dict]:
    return [{"codigo": codigo, "rotulo": rotulo, "disponivel": disponivel}
            for codigo, rotulo, disponivel in _CATALOGO]


def validar_tipos(tipos: list[str]) -> list[str]:
    if not isinstance(tipos, list) or any(not isinstance(t, str) for t in tipos):
        raise ValueError("Documentos controlados deve ser uma lista de códigos")
    disponiveis = {codigo for codigo, _, disponivel in _CATALOGO if disponivel}
    invalidos = [t for t in tipos if t not in disponiveis]
    if invalidos:
        raise ValueError("Documento fiscal desconhecido ou ainda indisponível: " + ", ".join(invalidos))
    # Ordem estável e sem duplicação, tanto para API como para o agendador.
    return [codigo for codigo, _, _ in _CATALOGO if codigo in tipos]


def tipos_controlados(db: Session, empresa_id: int) -> list[str]:
    configuracao = db.get(EmpresaDocumentosControlados, empresa_id)
    return list(configuracao.tipos) if configuracao is not None else ["nfse"]


def configurar_tipos(db: Session, empresa_id: int, tipos: list[str]) -> list[str]:
    tipos = validar_tipos(tipos)
    configuracao = db.get(EmpresaDocumentosControlados, empresa_id)
    if configuracao is None:
        db.add(EmpresaDocumentosControlados(empresa_id=empresa_id, tipos=tipos))
    else:
        configuracao.tipos = tipos
    db.flush()
    return list(tipos)
