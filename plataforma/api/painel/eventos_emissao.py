"""Pedidos de evento: cancelamento e cancelamento por substituição (F4).

A rota só valida e enfileira — quem transmite é o worker, pela mesma razão da
emissão: o painel não pode ficar preso num POST ao SEFIN, e o desfecho precisa
sobreviver a uma queda no meio.
"""
from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from ...core import auditoria
from ...core.modelos import Empresa, Nfse, PedidoEvento, Usuario
from ...emissor import eventos as fila_eventos
from ...fiscal import evento as evt
from ..deps import empresa_autorizada, exige_papel, get_db, ip_de, usuario_atual

router = APIRouter(prefix="/eventos-emissao", tags=["eventos-emissao"])


class CancelamentoIn(BaseModel):
    motivo_codigo: str = Field(description="1 erro na emissão, 2 serviço não prestado, 9 outros")
    motivo_texto: str | None = Field(default=None, max_length=255,
                                     description="justificativa, de 15 a 255 caracteres")


class SubstituicaoIn(CancelamentoIn):
    chave_substituta: str = Field(description="chave da NFS-e que substitui esta")


def _nota(db: Session, nfse_id: int, u: Usuario) -> Nfse:
    n = db.get(Nfse, nfse_id)
    if n is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "NFS-e não encontrada")
    empresa_autorizada(u, n.empresa_id)
    return n


def _pedir(db: Session, request: Request, u: Usuario, nfse_id: int, tipo: str,
           dados: CancelamentoIn, chave_substituta: str | None = None) -> dict:
    nota = _nota(db, nfse_id, u)
    e = db.get(Empresa, nota.empresa_id)
    try:
        p = fila_eventos.enfileirar(db, e, nota, tipo_evento=tipo,
                                    motivo_codigo=dados.motivo_codigo,
                                    motivo_texto=dados.motivo_texto,
                                    chave_substituta=chave_substituta, usuario_id=u.id)
    except fila_eventos.EventoRecusado as ex:
        raise HTTPException(422, str(ex)) from ex
    auditoria.registrar(db, f"evento.{tipo}", usuario_id=u.id, empresa_id=e.id,
                        entidade="pedido_evento", entidade_id=p.id,
                        depois={"chave": nota.chave_acesso, "tipo": tipo,
                                "motivo": dados.motivo_codigo}, ip=ip_de(request))
    return fila_eventos.serializar(p)


@router.get("/motivos")
def motivos(u: Usuario = Depends(usuario_atual)):
    """Listas de motivo, que são diferentes por tipo: o cancelamento usa um
    dígito e a substituição usa dois."""
    return {
        "cancelamento": [{"codigo": c, "descricao": d} for c, d in evt.MOTIVOS_CANCELAMENTO.items()],
        "substituicao": [{"codigo": c, "descricao": d} for c, d in evt.MOTIVOS_SUBSTITUICAO.items()],
        "justificativa": {"minimo": evt.MOTIVO_MIN, "maximo": evt.MOTIVO_MAX},
    }


@router.get("")
def listar(chave: str | None = None, empresa_id: int | None = None, limite: int = 100,
           db: Session = Depends(get_db), u: Usuario = Depends(usuario_atual)):
    q = select(PedidoEvento).order_by(PedidoEvento.id.desc()).limit(min(limite, 500))
    if u.empresa_id is not None:
        empresa_id = u.empresa_id
    if empresa_id is not None:
        q = q.where(PedidoEvento.empresa_id == empresa_id)
    if chave:
        q = q.where(PedidoEvento.chave_acesso == "".join(c for c in chave if c.isdigit()))
    return [fila_eventos.serializar(p) for p in db.scalars(q)]


@router.get("/{pedido_id}")
def detalhar(pedido_id: int, db: Session = Depends(get_db), u: Usuario = Depends(usuario_atual)):
    p = db.get(PedidoEvento, pedido_id)
    if p is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Pedido de evento não encontrado")
    empresa_autorizada(u, p.empresa_id)
    return fila_eventos.serializar(p)


@router.post("/nfse/{nfse_id}/cancelar", status_code=status.HTTP_202_ACCEPTED)
def cancelar(nfse_id: int, dados: CancelamentoIn, request: Request,
             db: Session = Depends(get_db),
             u: Usuario = Depends(exige_papel("admin", "operador"))):
    return _pedir(db, request, u, nfse_id, evt.CANCELAMENTO, dados)


@router.post("/nfse/{nfse_id}/substituir", status_code=status.HTTP_202_ACCEPTED)
def substituir(nfse_id: int, dados: SubstituicaoIn, request: Request,
               db: Session = Depends(get_db),
               u: Usuario = Depends(exige_papel("admin", "operador"))):
    """Registra o 105102 numa nota cuja substituta **já foi emitida**. A ordem
    importa: sem a substituta autorizada, cancelar por substituição deixaria a
    operação sem nota válida."""
    chave = "".join(c for c in dados.chave_substituta if c.isdigit())
    substituta = db.scalar(select(Nfse).where(Nfse.chave_acesso == chave))
    if substituta is None:
        raise HTTPException(422, "a NFS-e substituta não está indexada; emita-a antes de "
                                 "registrar a substituição")
    if substituta.situacao != "autorizada":
        raise HTTPException(422, f"a substituta está {substituta.situacao}, não autorizada")
    return _pedir(db, request, u, nfse_id, evt.CANCELAMENTO_POR_SUBSTITUICAO, dados, chave)
