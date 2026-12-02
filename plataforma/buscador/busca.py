"""Busca com filtros (RF10–RF13). `data_emissao` e `data_competencia` são
filtros INDEPENDENTES e combináveis. Por padrão só notas de `producao`
aparecem; `ambiente="todos"` inclui as de produção restrita."""
from collections.abc import Iterator
from datetime import date
from decimal import Decimal

from pydantic import BaseModel, Field
from sqlalchemy import Select, func, select
from sqlalchemy.orm import Session

from ..core.modelos import EventoNfse, Nfse
from ..fiscal.parser import TIPOS_EVENTO
from . import catalogo

LIMITE_MAX = 1000


class FiltrosBusca(BaseModel):
    empresa_id: int | None = None
    ator: str | None = None                 # prestador | tomador | intermediario
    situacao: str | None = None             # autorizada | cancelada | substituida
    ambiente: str = "producao"              # producao | producao_restrita | todos
    emissao_de: date | None = None
    emissao_ate: date | None = None
    competencia_de: date | None = None
    competencia_ate: date | None = None
    valor_min: Decimal | None = None
    valor_max: Decimal | None = None
    chave: str | None = None
    numero: str | None = None
    municipio: str | None = None            # município de incidência do ISSQN
    tomador_doc: str | None = None
    prestador_cnpj: str | None = None
    texto: str | None = Field(default=None, max_length=120)   # trecho da discriminação
    origem: str | None = None

    def descricao(self) -> dict:
        return {k: (v.isoformat() if isinstance(v, date) else (str(v) if isinstance(v, Decimal) else v))
                for k, v in self.model_dump().items() if v not in (None, "")}


def _aplicar(q: Select, f: FiltrosBusca) -> Select:
    if f.empresa_id:
        q = q.where(Nfse.empresa_id == f.empresa_id)
    if f.ator:
        q = q.where(Nfse.ator == f.ator)
    if f.situacao:
        q = q.where(Nfse.situacao == f.situacao)
    if f.ambiente and f.ambiente != "todos":
        q = q.where(Nfse.ambiente == f.ambiente)
    if f.emissao_de:
        q = q.where(Nfse.data_emissao >= f.emissao_de)
    if f.emissao_ate:
        q = q.where(Nfse.data_emissao <= f.emissao_ate)
    if f.competencia_de:
        q = q.where(Nfse.data_competencia >= f.competencia_de)
    if f.competencia_ate:
        q = q.where(Nfse.data_competencia <= f.competencia_ate)
    if f.valor_min is not None:
        q = q.where(Nfse.valor_servico >= f.valor_min)
    if f.valor_max is not None:
        q = q.where(Nfse.valor_servico <= f.valor_max)
    if f.chave:
        q = q.where(Nfse.chave_acesso == "".join(ch for ch in f.chave if ch.isdigit()))
    if f.numero:
        q = q.where(Nfse.numero == f.numero.lstrip("0") or Nfse.numero == f.numero)
    if f.municipio:
        q = q.where(Nfse.municipio_incidencia == f.municipio)
    if f.tomador_doc:
        q = q.where(Nfse.tomador_doc == "".join(ch for ch in f.tomador_doc if ch.isdigit()))
    if f.prestador_cnpj:
        q = q.where(Nfse.prestador_cnpj == "".join(ch for ch in f.prestador_cnpj if ch.isdigit()))
    if f.texto:
        q = q.where(Nfse.discriminacao.ilike(f"%{f.texto}%"))
    if f.origem:
        q = q.where(Nfse.origem == f.origem)
    return q


def buscar(db: Session, f: FiltrosBusca, *, limite: int = 100, offset: int = 0) -> tuple[int, list[Nfse]]:
    limite = max(1, min(limite, LIMITE_MAX))
    base = _aplicar(select(Nfse), f)
    total = db.scalar(select(func.count()).select_from(base.subquery())) or 0
    notas = list(db.scalars(base.order_by(Nfse.data_emissao.desc(), Nfse.id.desc())
                            .limit(limite).offset(offset)))
    return total, notas


def contar(db: Session, f: FiltrosBusca) -> int:
    return db.scalar(select(func.count()).select_from(_aplicar(select(Nfse), f).subquery())) or 0


def iterar(db: Session, f: FiltrosBusca, *, lote: int = 500) -> Iterator[Nfse]:
    """Streaming para exportações grandes (yield_per)."""
    q = _aplicar(select(Nfse), f).order_by(Nfse.data_emissao.desc(), Nfse.id.desc())
    yield from db.scalars(q.execution_options(yield_per=lote))


def eventos_da_nota(db: Session, chave: str) -> list[EventoNfse]:
    return list(db.scalars(select(EventoNfse).where(EventoNfse.chave_acesso == chave)
                           .order_by(EventoNfse.data_evento.nulls_last(), EventoNfse.n_seq_evento, EventoNfse.id)))


def resumo(n: Nfse) -> dict:
    return {
        "id": n.id, "chave_acesso": n.chave_acesso, "numero": n.numero, "situacao": n.situacao,
        "ambiente": n.ambiente, "origem": n.origem, "ator": n.ator, "empresa_id": n.empresa_id,
        "data_emissao": n.data_emissao.isoformat() if n.data_emissao else None,
        "data_competencia": n.data_competencia.isoformat() if n.data_competencia else None,
        "competencia_inferida": n.competencia_inferida,
        "prestador": n.prestador_nome or n.prestador_cnpj, "prestador_cnpj": n.prestador_cnpj,
        "tomador": n.tomador_nome or n.tomador_doc, "tomador_doc": n.tomador_doc,
        "valor_servico": float(n.valor_servico or 0), "valor_iss": float(n.valor_iss or 0),
        "valor_liquido": float(n.valor_liquido or 0), "iss_retido": n.iss_retido,
        "substitui_chave": n.substitui_chave, "substituida_por_chave": n.substituida_por_chave,
        "data_situacao": n.data_situacao, "xml_versao": n.xml_versao, "tem_xml": bool(n.xml_path),
    }


def detalhe(n: Nfse) -> dict:
    """Todos os campos do catálogo, formatados e crus, agrupados."""
    grupos: dict[str, list[dict]] = {}
    for campo, rotulo, tag, grupo in catalogo.CATALOGO:
        if campo == "xml_path":
            continue
        bruto = getattr(n, campo, None)
        grupos.setdefault(grupo, []).append({
            "campo": campo, "rotulo": rotulo, "tag": tag,
            "valor": catalogo.formatar_campo(n, campo),
            "bruto": float(bruto) if isinstance(bruto, Decimal) else (
                bruto.isoformat() if hasattr(bruto, "isoformat") else bruto)})
    return {**resumo(n), "grupos": grupos}


def evento_dict(e: EventoNfse) -> dict:
    return {
        "id": e.id, "chave_acesso": e.chave_acesso, "empresa_id": e.empresa_id,
        "tipo_evento": e.tipo_evento, "descricao_tipo": TIPOS_EVENTO.get(e.tipo_evento, e.tipo_evento),
        "n_seq_evento": e.n_seq_evento, "id_evento": e.id_evento, "data_evento": e.data_evento,
        "data_recepcao": e.data_recepcao, "origem": e.origem, "nsu": e.nsu, "status": e.status,
        "aplicado_em": e.aplicado_em, "detalhe": e.detalhe or {}, "tem_xml": bool(e.xml_path),
    }
