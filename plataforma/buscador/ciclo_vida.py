"""Ciclo de vida da nota — o ÚNICO lugar que muta `nfse.situacao`.

Transições monotônicas a partir de `autorizada`:
  - `cancelada`   ← eventos 101101 / 105104 / 305101
  - `substituida` ← evento 105102, ou nota substituta indexada com `subst/chSubstda`

Regras:
  - Evento que chega ANTES da nota é sempre gravado (`status='pendente'`, XML ao
    lado de onde a nota vai ficar); ao indexar a nota, `aplicar_eventos_pendentes`
    o aplica. Tipos que não mudam a situação ficam `ignorado` com XML gravado.
  - Nada aqui faz commit: quem chama (coletor, reindex, emissor) controla a
    transação por lote.
"""
from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..core import storage
from ..core.modelos import Empresa, EventoNfse, Nfse
from ..fiscal import chave as chave_mod
from ..fiscal.parser import (
    SITUACAO_APOS_EVENTO,
    EventoParsed,
    NfseParsed,
    para_nfse_kwargs,
    parse_evento,
    parse_nfse,
)


class DocumentoInvalido(ValueError):
    pass


def _agora() -> datetime:
    return datetime.now(UTC)


def nota_por_chave(db: Session, chave: str) -> Nfse | None:
    return db.scalar(select(Nfse).where(Nfse.chave_acesso == chave))


# ---------------------------------------------------------------------------
# Notas
# ---------------------------------------------------------------------------
def indexar_nota(db: Session, empresa: Empresa, xml: bytes, *, origem: str = "dfe",
                 nsu: int | None = None, ambiente: str = "producao",
                 xml_path: Path | None = None, parsed: NfseParsed | None = None) -> tuple[Nfse, bool]:
    """Grava o XML (se ainda não estiver em disco), registra em documentos_fiscais,
    insere em `nfse` se a chave for nova e aplica eventos pendentes.
    Devolve (nota, nova?)."""
    p = parsed or parse_nfse(xml)
    if not p.chave_acesso or not p.data_emissao:
        raise DocumentoInvalido("XML sem chave de acesso ou data de emissão")
    chave = chave_mod.normalizar(p.chave_acesso)
    caminho = xml_path or storage.caminho_nota(empresa.cnpj, chave, ambiente)
    if xml_path is None:
        storage.gravar(caminho, xml)
    storage.registrar_documento(db, caminho=caminho, conteudo=xml, tipo="nfse", empresa_id=empresa.id,
                                chave_acesso=chave, ambiente=ambiente, origem=origem,
                                versao_layout=p.xml_versao or None)

    nota = nota_por_chave(db, chave)
    if nota is not None:
        if not nota.xml_path:
            nota.xml_path = str(caminho)
        if nsu and not nota.nsu:
            nota.nsu = nsu
        return nota, False

    kw = para_nfse_kwargs(p, empresa.id, empresa.cnpj, str(caminho), nsu)
    kw.update(origem=origem, ambiente=ambiente)
    nota = Nfse(**kw)
    db.add(nota)
    db.flush()

    # esta nota substitui outra já indexada
    if p.chave_substituida:
        marcar_substituida(db, p.chave_substituida, por=chave,
                           quando=datetime.combine(p.data_emissao, datetime.min.time(), UTC))
    # outra nota já indexada declarou substituir esta (chegou antes)
    substituta = db.scalar(select(Nfse).where(Nfse.substitui_chave == chave))
    if substituta is not None:
        marcar_substituida(db, chave, por=substituta.chave_acesso,
                           quando=datetime.combine(substituta.data_emissao, datetime.min.time(), UTC))

    aplicar_eventos_pendentes(db, chave)
    return nota, True


def marcar_substituida(db: Session, chave_antiga: str, *, por: str, quando: datetime | None) -> bool:
    antiga = nota_por_chave(db, chave_mod.normalizar(chave_antiga))
    if antiga is None:
        return False
    if antiga.situacao == "autorizada":
        antiga.situacao = "substituida"
        antiga.data_situacao = quando or _agora()
    if not antiga.substituida_por_chave:
        antiga.substituida_por_chave = por
    db.flush()
    return True


# ---------------------------------------------------------------------------
# Eventos
# ---------------------------------------------------------------------------
def _detalhe(ev: EventoParsed) -> dict:
    return {k: v for k, v in {
        "descricao_tipo": ev.descricao_tipo, "codigo_motivo": ev.codigo_motivo, "motivo": ev.motivo,
        "descricao": ev.descricao, "chave_substituta": ev.chave_substituta or None,
        "autor_doc": ev.autor_doc, "ambiente": ev.ambiente, "numero_dfse": ev.numero_dfse,
        "id_pedido": ev.id_pedido, "versao": ev.versao,
    }.items() if v}


def registrar_evento(db: Session, xml: bytes, *, origem: str = "dfe", nsu: int | None = None,
                     empresa: Empresa | None = None, ambiente: str = "producao",
                     xml_path: Path | None = None,
                     parsed: EventoParsed | None = None) -> tuple[EventoNfse, bool]:
    """Sempre grava o XML e o registro; aplica à nota se ela já existir.
    Devolve (evento, novo?)."""
    ev = parsed or parse_evento(xml)
    if ev is None or not ev.chave_acesso or not ev.tipo_evento:
        raise DocumentoInvalido("XML não é um evento de NFS-e reconhecível")
    chave = chave_mod.normalizar(ev.chave_acesso)
    seq = ev.n_seq_evento or 1

    nota = nota_por_chave(db, chave)
    if empresa is None and nota is not None:
        empresa = db.get(Empresa, nota.empresa_id)
    cnpj_pasta = empresa.cnpj if empresa else chave_mod.decompor(chave).documento

    caminho = xml_path or storage.caminho_evento(cnpj_pasta, chave, ev.tipo_evento, seq, ambiente)
    if xml_path is None:
        storage.gravar(caminho, xml)
    storage.registrar_documento(db, caminho=caminho, conteudo=xml, tipo="evento",
                                empresa_id=empresa.id if empresa else None, chave_acesso=chave,
                                ambiente=ambiente, origem=origem, versao_layout=ev.versao or None)

    existente = db.scalar(select(EventoNfse).where(
        EventoNfse.chave_acesso == chave, EventoNfse.tipo_evento == ev.tipo_evento,
        EventoNfse.n_seq_evento == seq))
    if existente is None and ev.id_evento:
        existente = db.scalar(select(EventoNfse).where(EventoNfse.id_evento == ev.id_evento))
    if existente is not None:
        if existente.status == "pendente" and nota is not None:
            aplicar_evento(db, nota, existente)
        return existente, False

    evento = EventoNfse(chave_acesso=chave, empresa_id=empresa.id if empresa else None,
                        tipo_evento=ev.tipo_evento, n_seq_evento=seq, id_evento=ev.id_evento or None,
                        data_evento=ev.data_evento, origem=origem, nsu=nsu, xml_path=str(caminho),
                        status="pendente", detalhe=_detalhe(ev))
    db.add(evento)
    db.flush()
    if nota is not None:
        aplicar_evento(db, nota, evento)
    return evento, True


def aplicar_evento(db: Session, nota: Nfse, evento: EventoNfse) -> str | None:
    """Aplica um evento à nota. Devolve a nova situação (ou None se o tipo não muta)."""
    agora = _agora()
    nova = SITUACAO_APOS_EVENTO.get(evento.tipo_evento)
    if evento.empresa_id is None:
        evento.empresa_id = nota.empresa_id
    if nova is None:
        evento.status, evento.aplicado_em = "ignorado", agora
        db.flush()
        return None
    if nota.situacao == "autorizada":
        nota.situacao = nova
        nota.data_situacao = evento.data_evento or agora
    if nova == "substituida":
        ch = (evento.detalhe or {}).get("chave_substituta")
        if ch and not nota.substituida_por_chave:
            nota.substituida_por_chave = ch
    evento.status, evento.aplicado_em = "aplicado", agora
    db.flush()
    return nota.situacao


def aplicar_eventos_pendentes(db: Session, chave: str | None = None) -> int:
    """Aplica eventos `pendente` cujas notas já existem. Devolve quantos aplicou."""
    q = (select(EventoNfse).where(EventoNfse.status == "pendente")
         .order_by(EventoNfse.chave_acesso, EventoNfse.data_evento.nulls_last(),
                   EventoNfse.n_seq_evento, EventoNfse.id))
    if chave:
        q = q.where(EventoNfse.chave_acesso == chave)
    n = 0
    cache: dict[str, Nfse | None] = {}
    for ev in db.scalars(q).all():
        if ev.chave_acesso not in cache:
            cache[ev.chave_acesso] = nota_por_chave(db, ev.chave_acesso)
        nota = cache[ev.chave_acesso]
        if nota is None:
            continue
        aplicar_evento(db, nota, ev)
        n += 1
    return n


# ---------------------------------------------------------------------------
# Roteamento
# ---------------------------------------------------------------------------
def processar_documento(db: Session, empresa: Empresa, xml: bytes, *, origem: str,
                        nsu: int | None = None, ambiente: str = "producao",
                        xml_path: Path | None = None) -> tuple[str, Nfse | EventoNfse, bool]:
    """Evento → registrar_evento; nota → indexar_nota. Devolve (tipo, objeto, novo?)."""
    ev = parse_evento(xml)
    if ev is not None:
        obj, novo = registrar_evento(db, xml, origem=origem, nsu=nsu, empresa=empresa,
                                     ambiente=ambiente, xml_path=xml_path, parsed=ev)
        return "evento", obj, novo
    obj, novo = indexar_nota(db, empresa, xml, origem=origem, nsu=nsu, ambiente=ambiente,
                             xml_path=xml_path)
    return "nota", obj, novo
