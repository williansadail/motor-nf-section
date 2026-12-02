"""Busca, detalhe, XML, eventos e exportações de NFS-e (RF10–RF17).
Toda busca/exportação é auditada com filtros e quantidade (RF20)."""
from datetime import UTC, datetime
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from fastapi.responses import HTMLResponse, Response, StreamingResponse
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ...buscador import busca, catalogo, exportacao
from ...buscador.busca import FiltrosBusca
from ...core import auditoria, configuracoes, storage
from ...core.modelos import Empresa, EventoNfse, Nfse, Usuario
from ...emissor import eventos as fila_eventos
from ...fiscal import danfse
from ...fiscal import evento as evento_mod
from ..deps import empresa_autorizada, get_db, ip_de, usuario_atual
from .auth import limiter

router = APIRouter(prefix="/nfse", tags=["notas"])
LIMITE_EXPORTACAO = 100_000


def _filtros(f: FiltrosBusca = Depends(), u: Usuario = Depends(usuario_atual)) -> FiltrosBusca:
    if u.empresa_id is not None:          # usuário de portal só vê a própria empresa
        f.empresa_id = u.empresa_id
    return f


def _auditar(db: Session, request: Request, u: Usuario, acao: str, f: FiltrosBusca, qtd: int) -> None:
    auditoria.registrar(db, acao, usuario_id=u.id, empresa_id=f.empresa_id, filtros=f.descricao(),
                        quantidade=qtd, ip=ip_de(request))


def _campos(db: Session, campos: str | None) -> list[str] | None:
    if campos:
        return catalogo.campos_validos([c.strip() for c in campos.split(",") if c.strip()])
    return (configuracoes.ler(db, "campos_exportacao") or {}).get("campos")


@router.get("")
def buscar(request: Request, f: FiltrosBusca = Depends(_filtros), limite: int = Query(100, le=busca.LIMITE_MAX),
           offset: int = Query(0, ge=0), db: Session = Depends(get_db), u: Usuario = Depends(usuario_atual)):
    total, notas = busca.buscar(db, f, limite=limite, offset=offset)
    _auditar(db, request, u, "busca", f, total)
    return {"total": total, "limite": limite, "offset": offset, "notas": [busca.resumo(n) for n in notas]}


# ---- exportações (antes de /{nfse_id} para não colidir com o path param) ----
@router.get("/exportar/csv")
@limiter.limit("10/minute")
def exportar_csv(request: Request, campos: str | None = None, f: FiltrosBusca = Depends(_filtros),
                 db: Session = Depends(get_db), u: Usuario = Depends(usuario_atual)):
    total = busca.contar(db, f)
    if total > LIMITE_EXPORTACAO:
        raise HTTPException(413, f"Refine os filtros: {total} notas (máx. {LIMITE_EXPORTACAO})")
    _auditar(db, request, u, "export_planilha", f, total)
    gerador = exportacao.csv_linhas(busca.iterar(db, f), _campos(db, campos))
    return StreamingResponse(gerador, media_type="text/csv; charset=utf-8",
                             headers={"Content-Disposition": "attachment; filename=nfse.csv"})


@router.get("/exportar/xml-zip")
@limiter.limit("10/minute")
def exportar_xml_zip(request: Request, f: FiltrosBusca = Depends(_filtros), db: Session = Depends(get_db),
                     u: Usuario = Depends(usuario_atual)):
    total = busca.contar(db, f)
    if total > LIMITE_EXPORTACAO:
        raise HTTPException(413, f"Refine os filtros: {total} notas (máx. {LIMITE_EXPORTACAO})")
    arq, n = exportacao.zip_xml(busca.iterar(db, f))
    _auditar(db, request, u, "export_xml", f, n)
    return StreamingResponse(exportacao.iterar_arquivo(arq), media_type="application/zip",
                             headers={"Content-Disposition": "attachment; filename=nfse-xml.zip"})


@router.get("/relatorio", response_class=HTMLResponse)
@limiter.limit("10/minute")
def relatorio(request: Request, campos: str | None = None, f: FiltrosBusca = Depends(_filtros),
              db: Session = Depends(get_db), u: Usuario = Depends(usuario_atual)):
    total, notas = busca.buscar(db, f, limite=busca.LIMITE_MAX)
    if total > busca.LIMITE_MAX:
        raise HTTPException(413,
                            f"Relatório limitado a {busca.LIMITE_MAX} notas ({total} no filtro) — use a planilha")
    _auditar(db, request, u, "relatorio", f, total)
    return exportacao.relatorio_html(notas, f.descricao(), _campos(db, campos))


@router.get("/catalogo")
def campos_catalogo(u: Usuario = Depends(usuario_atual)):
    return [{"campo": c, "rotulo": r, "tag": t, "grupo": g} for c, r, t, g in catalogo.CATALOGO]


# ---- nota individual --------------------------------------------------------
def _nota(db: Session, nfse_id: int, u: Usuario) -> Nfse:
    n = db.get(Nfse, nfse_id)
    if n is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "NFS-e não encontrada")
    empresa_autorizada(u, n.empresa_id)
    return n


@router.get("/{nfse_id}")
def detalhar(nfse_id: int, db: Session = Depends(get_db), u: Usuario = Depends(usuario_atual)):
    n = _nota(db, nfse_id, u)
    eventos = busca.eventos_da_nota(db, n.chave_acesso)
    return {**busca.detalhe(n), "eventos": [busca.evento_dict(e) for e in eventos],
            **_pode_cancelar(db, n, u)}


def _pode_cancelar(db: Session, n: Nfse, u: Usuario) -> dict:
    """Roda as mesmas guardas da fila de eventos, só para a tela decidir se
    mostra o botão e por que não — sem duplicar a regra em JavaScript."""
    if u.papel not in ("admin", "operador"):
        return {"pode_cancelar": False, "motivo_nao_cancelar": "seu papel não registra eventos"}
    e = db.get(Empresa, n.empresa_id)
    if e is None:
        return {"pode_cancelar": False, "motivo_nao_cancelar": "empresa não encontrada"}
    try:
        fila_eventos.validar(db, e, n, evento_mod.CANCELAMENTO)
    except fila_eventos.EventoRecusado as ex:
        return {"pode_cancelar": False, "motivo_nao_cancelar": str(ex)}
    return {"pode_cancelar": True, "motivo_nao_cancelar": None}


@router.get("/{nfse_id}/xml")
def baixar_xml(nfse_id: int, request: Request, db: Session = Depends(get_db), u: Usuario = Depends(usuario_atual)):
    n = _nota(db, nfse_id, u)
    if not n.xml_path or not Path(n.xml_path).exists():
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Arquivo XML desta nota não foi encontrado em disco")
    auditoria.registrar(db, "export_xml_unico", usuario_id=u.id, empresa_id=n.empresa_id, entidade="nfse",
                        entidade_id=n.id, quantidade=1, ip=ip_de(request))
    return Response(Path(n.xml_path).read_bytes(), media_type="application/xml",
                    headers={"Content-Disposition": f"attachment; filename={n.chave_acesso}.xml"})


@router.get("/{nfse_id}/danfse")
def baixar_danfse(nfse_id: int, request: Request, regerar: bool = False,
                  db: Session = Depends(get_db), u: Usuario = Depends(usuario_atual)):
    """DANFSe em PDF. É derivado do XML, então fica em cache no disco ao lado
    da nota e é regerado quando o arquivo some ou quando `regerar=true` — por
    exemplo depois de um cancelamento, que muda a tarja do documento."""
    n = _nota(db, nfse_id, u)
    if not n.xml_path or not Path(n.xml_path).exists():
        raise HTTPException(status.HTTP_404_NOT_FOUND,
                            "XML desta nota não foi encontrado em disco; o DANFSe sai dele")
    destino = storage.caminho_danfse(n.prestador_cnpj or "sem-cnpj", n.chave_acesso,
                                     n.ambiente or "producao")
    # o PDF envelhece quando a nota muda de situação (cancelada, substituída):
    # a tarja faz parte do documento, então o cache é descartado. Sem registro
    # de quando foi gerado — arquivo de um reindex, por exemplo — não dá para
    # saber se está velho, e aí se refaz uma vez para passar a saber.
    velho = n.pdf_gerado_em is None or (n.data_situacao is not None
                                        and n.pdf_gerado_em < n.data_situacao)
    if regerar or velho or not destino.exists():
        try:
            pdf = danfse.gerar(Path(n.xml_path).read_bytes(), situacao=n.situacao)
        except danfse.DanfseInvalido as ex:
            raise HTTPException(422, f"Não foi possível montar o DANFSe: {ex}") from ex
        storage.gravar(destino, pdf)
        n.pdf_path = str(destino)
        n.pdf_gerado_em = datetime.now(UTC)
        db.flush()
    else:
        pdf = destino.read_bytes()
    auditoria.registrar(db, "danfse", usuario_id=u.id, empresa_id=n.empresa_id, entidade="nfse",
                        entidade_id=n.id, quantidade=1, ip=ip_de(request))
    return Response(pdf, media_type="application/pdf",
                    headers={"Content-Disposition": f'inline; filename="NFSe-{n.numero or n.id}.pdf"'})


@router.get("/{nfse_id}/eventos")
def eventos(nfse_id: int, db: Session = Depends(get_db), u: Usuario = Depends(usuario_atual)):
    n = _nota(db, nfse_id, u)
    return [busca.evento_dict(e) for e in busca.eventos_da_nota(db, n.chave_acesso)]


# ---- eventos (lista geral) -------------------------------------------------
eventos_router = APIRouter(prefix="/eventos", tags=["eventos"])


@eventos_router.get("")
def listar_eventos(status_: str | None = Query(None, alias="status"), tipo_evento: str | None = None,
                   empresa_id: int | None = None, chave: str | None = None,
                   limite: int = Query(100, le=1000), offset: int = Query(0, ge=0),
                   db: Session = Depends(get_db), u: Usuario = Depends(usuario_atual)):
    q = select(EventoNfse).order_by(EventoNfse.id.desc())
    if u.empresa_id is not None:
        empresa_id = u.empresa_id
    if status_:
        q = q.where(EventoNfse.status == status_)
    if tipo_evento:
        q = q.where(EventoNfse.tipo_evento == tipo_evento)
    if empresa_id:
        q = q.where(EventoNfse.empresa_id == empresa_id)
    if chave:
        q = q.where(EventoNfse.chave_acesso == "".join(ch for ch in chave if ch.isdigit()))
    total = db.scalar(select(func.count()).select_from(q.order_by(None).subquery())) or 0
    itens = list(db.scalars(q.limit(limite).offset(offset)))
    return {"total": total, "limite": limite, "offset": offset, "eventos": [busca.evento_dict(e) for e in itens]}


@eventos_router.get("/{evento_id}/xml")
def xml_evento(evento_id: int, db: Session = Depends(get_db), u: Usuario = Depends(usuario_atual)):
    e = db.get(EventoNfse, evento_id)
    if e is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Evento não encontrado")
    if e.empresa_id is not None:
        empresa_autorizada(u, e.empresa_id)
    if not e.xml_path or not Path(e.xml_path).exists():
        raise HTTPException(status.HTTP_404_NOT_FOUND, "XML do evento não encontrado em disco")
    return Response(Path(e.xml_path).read_bytes(), media_type="application/xml",
                    headers={"Content-Disposition": f"attachment; filename={Path(e.xml_path).name}"})
