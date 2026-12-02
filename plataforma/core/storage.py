"""Storage de documentos fiscais em disco + registro em `documentos_fiscais`.

Layout: ``<raiz>/<cnpj da empresa>/<AAAA>/<MM>/<arquivo>`` onde a raiz é
``storage/`` (produção) ou ``storage_homolog/`` (produção restrita / simulado) e
AAAA/MM vêm da **chave de acesso** (não da data de emissão) — assim um evento
que chega antes da nota já cai na pasta certa.
"""
import hashlib
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..fiscal import chave as chave_mod
from .config import get_settings
from .modelos import DocumentoFiscal


def raiz(ambiente: str = "producao") -> Path:
    s = get_settings()
    return s.storage_dir if ambiente == "producao" else s.storage_homolog_dir


def ambiente_do_caminho(caminho: Path | str) -> str:
    """Inverso de `raiz`: descobre o ambiente pela pasta onde o arquivo está."""
    p = Path(caminho).resolve()
    try:
        p.relative_to(get_settings().storage_homolog_dir.resolve())
        return "producao_restrita"
    except ValueError:
        return "producao"


def pasta_da_chave(cnpj_empresa: str, chave: str, ambiente: str = "producao") -> Path:
    ano, mes = chave_mod.ano_mes(chave)
    return raiz(ambiente) / cnpj_empresa / f"{ano:04d}" / f"{mes:02d}"


def caminho_nota(cnpj_empresa: str, chave: str, ambiente: str = "producao") -> Path:
    return pasta_da_chave(cnpj_empresa, chave, ambiente) / f"{chave_mod.normalizar(chave)}.xml"


def caminho_evento(cnpj_empresa: str, chave: str, tipo_evento: str, n_seq: int,
                   ambiente: str = "producao") -> Path:
    c = chave_mod.normalizar(chave)
    return pasta_da_chave(cnpj_empresa, chave, ambiente) / f"{c}-evt-{tipo_evento}-{n_seq:03d}.xml"


def caminho_dps(cnpj_empresa: str, chave: str, ambiente: str = "producao") -> Path:
    """DPS enviada: fica ao lado da nota quando a chave já é conhecida."""
    return pasta_da_chave(cnpj_empresa, chave, ambiente) / f"{chave_mod.normalizar(chave)}-dps.xml"


def caminho_danfse(cnpj_empresa: str, chave: str, ambiente: str = "producao") -> Path:
    """DANFSe em PDF, ao lado da nota. É derivado do XML, então pode ser
    apagado e regerado sem perda."""
    return pasta_da_chave(cnpj_empresa, chave, ambiente) / f"{chave_mod.normalizar(chave)}.pdf"


def caminho_dps_pendente(cnpj_empresa: str, id_dps: str, ambiente: str = "producao") -> Path:
    """DPS assinada ANTES da autorização (a chave ainda não existe): fica em
    ``<raiz>/<cnpj>/dps/<Id>.xml`` e é copiada para junto da nota ao autorizar."""
    return raiz(ambiente) / cnpj_empresa / "dps" / f"{id_dps}.xml"


def eh_arquivo_evento(caminho: Path | str) -> bool:
    return "-evt-" in Path(caminho).name


def gravar(caminho: Path, conteudo: bytes) -> bool:
    """Grava se o arquivo não existir ou tiver conteúdo diferente. Devolve True se escreveu."""
    caminho.parent.mkdir(parents=True, exist_ok=True)
    if caminho.exists() and caminho.read_bytes() == conteudo:
        return False
    tmp = caminho.with_suffix(caminho.suffix + ".tmp")
    tmp.write_bytes(conteudo)
    tmp.replace(caminho)
    return True


def sha256(conteudo: bytes) -> str:
    return hashlib.sha256(conteudo).hexdigest()


def registrar_documento(db: Session, *, caminho: Path | str, conteudo: bytes, tipo: str,
                        empresa_id: int | None = None, chave_acesso: str | None = None,
                        ambiente: str = "producao", origem: str | None = None,
                        versao_layout: str | None = None) -> DocumentoFiscal:
    """Upsert por caminho (único). Não faz commit."""
    caminho_s = str(caminho)
    doc = db.scalar(select(DocumentoFiscal).where(DocumentoFiscal.caminho == caminho_s))
    if doc is None:
        doc = DocumentoFiscal(caminho=caminho_s, tipo=tipo, empresa_id=empresa_id,
                              chave_acesso=chave_acesso, ambiente=ambiente, origem=origem)
        db.add(doc)
    doc.sha256 = sha256(conteudo)
    doc.tamanho = len(conteudo)
    doc.versao_layout = versao_layout or doc.versao_layout
    if empresa_id and not doc.empresa_id:
        doc.empresa_id = empresa_id
    if chave_acesso and not doc.chave_acesso:
        doc.chave_acesso = chave_acesso
    db.flush()
    return doc


def relativo(caminho: Path | str | None) -> str:
    """Caminho relativo ao data_dir para exibição (não vaza o layout do host)."""
    if not caminho:
        return ""
    try:
        return Path(caminho).resolve().relative_to(get_settings().data_dir.resolve()).as_posix()
    except ValueError:
        return str(caminho)
