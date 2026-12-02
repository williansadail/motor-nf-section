"""Emissão de NFS-e pelo painel: prévia da DPS, enfileirar, acompanhar,
baixar XMLs e reprocessar. O envio real acontece no worker."""
from pathlib import Path

from fastapi import APIRouter, Body, Depends, HTTPException, Query, Request, status
from fastapi.responses import Response
from pydantic import ValidationError
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ...core import auditoria
from ...core.modelos import Emissao, EmissaoLog, Empresa, SolicitacaoEmissao, Usuario
from ...emissor import fila, numeracao
from ...emissor.conferencia import erros_campos
from ...emissor.payload import PedidoEmissao
from ...fiscal import dps as dps_mod
from ...fiscal import ibscbs as ibscbs_mod
from ...fiscal import tabelas_federais, validacao
from ..deps import empresa_autorizada, exige_papel, get_db, ip_de, usuario_atual

router = APIRouter(prefix="/emissao", tags=["emissao"])


def _empresa(db: Session, empresa_id: int, u: Usuario) -> Empresa:
    e = db.get(Empresa, empresa_id)
    if e is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Empresa não encontrada")
    empresa_autorizada(u, e.id)
    return e


def _solicitacao(db: Session, sid: int, u: Usuario) -> tuple[SolicitacaoEmissao, Emissao | None]:
    sol = db.get(SolicitacaoEmissao, sid)
    if sol is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Solicitação não encontrada")
    empresa_autorizada(u, sol.empresa_id)
    em = db.get(Emissao, sol.emissao_id) if sol.emissao_id else None
    return sol, em


@router.get("")
def listar(empresa_id: int | None = None, status_: str | None = Query(None, alias="status"),
           ativas: bool = False, chave: str | None = None,
           limite: int = Query(50, le=500), offset: int = Query(0, ge=0), com_total: bool = False,
           db: Session = Depends(get_db), u: Usuario = Depends(usuario_atual)):
    """Solicitações, mais recentes primeiro. Com `com_total=true` devolve
    {total, limite, offset, itens}; sem ele, a lista simples (dashboard, substituição)."""
    q = select(SolicitacaoEmissao).order_by(SolicitacaoEmissao.id.desc())
    if chave:
        # de qual pedido saiu esta NFS-e — é o que a substituição usa para
        # reaproveitar os dados da nota original
        digitos = "".join(c for c in chave if c.isdigit())
        q = q.where(SolicitacaoEmissao.emissao_id.in_(
            select(Emissao.id).where(Emissao.chave_acesso == digitos)))
    if u.empresa_id is not None:
        empresa_id = u.empresa_id
    if empresa_id is not None:
        q = q.where(SolicitacaoEmissao.empresa_id == empresa_id)
    if status_:
        q = q.where(SolicitacaoEmissao.status == status_)
    if ativas:
        q = q.where(SolicitacaoEmissao.status.in_(fila.ATIVAS))
    total = db.scalar(select(func.count()).select_from(q.order_by(None).subquery())) if com_total else None
    sols = list(db.scalars(q.limit(limite).offset(offset)))
    ids = [s.emissao_id for s in sols if s.emissao_id]
    ems = {e.id: e for e in db.scalars(select(Emissao).where(Emissao.id.in_(ids)))} if ids else {}
    itens = [fila.serializar(s, ems.get(s.emissao_id)) for s in sols]
    if com_total:
        return {"total": total or 0, "limite": limite, "offset": offset, "itens": itens}
    return itens


@router.get("/ibscbs/tabelas")
def tabelas_ibscbs(u: Usuario = Depends(usuario_atual)):
    """Códigos oficiais para os seletores da tela: indicadores de operação
    (Anexo VII) e classes tributárias com o CST (Anexo VI)."""
    def lista(pares):
        return [{"codigo": c, "descricao": d} for c, d in pares]
    return {
        "ind_op": [{"codigo": c, "descricao": f"{t} — {onde}", "tipo": t, "caracteristica": carac, "local": onde}
                   for c, t, carac, onde in ibscbs_mod.IND_OP],
        "cst": lista(ibscbs_mod.CST),
        "classes": [{"cst": cst, "cst_descricao": cst_desc, "cclass_trib": cc, "descricao": desc}
                    for cst, cst_desc, cc, desc in ibscbs_mod.CST_CLASS],
        "tp_ente_gov": lista(ibscbs_mod.TP_ENTE_GOV),
        "tp_oper": lista(ibscbs_mod.TP_OPER),
        "tp_ree_rep_res": lista(ibscbs_mod.TP_REE_REP_RES),
        "tipo_chave_dfe": [{"codigo": c, "descricao": d, "tamanho": n} for c, d, n in ibscbs_mod.TIPO_CHAVE_DFE],
        "ind_op_imovel": sorted(ibscbs_mod.IND_OP_IMOVEL),
        "ind_op_exige_tomador": sorted(ibscbs_mod.IND_OP_EXIGE_TOMADOR),
        "subitens_tp_oper": sorted(ibscbs_mod.SUBITENS_TP_OPER),
        "subitens_construcao_sem_imovel": sorted(ibscbs_mod.SUBITENS_CONSTRUCAO_SEM_IMOVEL),
        "pis_cofins_cst": lista(tabelas_federais.CST_PIS_COFINS),
        "tp_ret_pis_cofins": lista(tabelas_federais.TP_RET_PIS_COFINS),
        "reg_esp_trib": lista(tabelas_federais.REG_ESP_TRIB),
    }


@router.get("/ibscbs/sugestao")
def sugestao_ibscbs(servico: str = "", tributacao_issqn: str = "1", tipo_imunidade: str | None = None,
                    u: Usuario = Depends(usuario_atual)):
    """CST, cClassTrib e cIndOp que decorrem do que o pedido já diz. Vazio onde
    a tabela não determina — o operador completa."""
    return ibscbs_mod.sugerir(servico, tributacao_issqn, tipo_imunidade)


@router.get("/sequencial/{empresa_id}")
def sequencial(empresa_id: int, db: Session = Depends(get_db), u: Usuario = Depends(usuario_atual)):
    e = _empresa(db, empresa_id, u)
    amb = fila.ambiente_de(e)
    return {"empresa_id": e.id, "serie": e.serie_dps, "ambiente": amb,
            "ultimo_numero": numeracao.ultimo_numero(db, e.id, e.serie_dps, amb)}


@router.post("/{empresa_id}/validar")
def conferir_preenchimento(empresa_id: int, dados: dict = Body(...),
                          db: Session = Depends(get_db), u: Usuario = Depends(usuario_atual)):
    """Conferência sem gravação, reserva de número, assinatura ou acesso ao SEFIN/ADN."""
    e = _empresa(db, empresa_id, u)
    try:
        pedido = PedidoEmissao.model_validate(dados)
    except ValidationError as ex:
        return {"valido": False, "erros": erros_campos(ex), "avisos": []}
    erros = []
    try:
        fila.validar_empresa(e, pedido, db)
    except fila.EmissaoRecusada as ex:
        erros.append({"campo": "", "mensagem": str(ex)})
    try:
        fila.previa(e, pedido, db)
    except (fila.EmissaoRecusada, dps_mod.DpsInvalida) as ex:
        item = {"campo": "", "mensagem": str(ex)}
        if item not in erros:
            erros.append(item)
    except validacao.XsdInvalido as ex:
        erros.extend({"campo": "", "mensagem": f"Formato da nota: {mensagem}"}
                     for mensagem in ex.erros[:10])
    return {"valido": not erros, "erros": erros, "avisos": fila.avisos(e, pedido)}


@router.post("/{empresa_id}/previa")
def previa(empresa_id: int, pedido: PedidoEmissao, db: Session = Depends(get_db),
           u: Usuario = Depends(usuario_atual)):
    """Monta e valida a DPS no XSD sem numerar, assinar nem enviar."""
    e = _empresa(db, empresa_id, u)
    try:
        xml, ident = fila.previa(e, pedido, db)
    except fila.EmissaoRecusada as ex:
        raise HTTPException(422, str(ex)) from ex
    except dps_mod.DpsInvalida as ex:
        raise HTTPException(422, f"DPS inválida: {ex}") from ex
    except validacao.XsdInvalido as ex:
        raise HTTPException(422, {"mensagem": "DPS reprovada no XSD oficial", "erros": ex.erros[:10]}) from ex
    problemas = None
    try:
        fila.validar_empresa(e, pedido, db)
    except fila.EmissaoRecusada as ex:
        problemas = str(ex)
    return {"id_dps": ident, "xml": xml.decode("utf-8"), "valido_xsd": True,
            "pronta_para_emitir": problemas is None, "pendencias": problemas,
            "avisos": fila.avisos(e, pedido)}


@router.post("/{empresa_id}", status_code=status.HTTP_202_ACCEPTED)
def emitir(empresa_id: int, pedido: PedidoEmissao, request: Request, db: Session = Depends(get_db),
           u: Usuario = Depends(exige_papel("admin", "operador"))):
    e = _empresa(db, empresa_id, u)
    try:
        sol = fila.enfileirar(db, e, pedido, canal="painel", usuario_id=u.id)
    except fila.EmissaoRecusada as ex:
        raise HTTPException(422, str(ex)) from ex
    auditoria.registrar(db, "emissao.solicitar", usuario_id=u.id, empresa_id=e.id,
                        entidade="solicitacao_emissao", entidade_id=sol.id,
                        depois={"servico": pedido.servico.codigo_tributacao_nacional,
                                "valor_servico": str(pedido.valores.valor_servico),
                                "tomador": pedido.tomador.identificador if pedido.tomador else None,
                                "ambiente": fila.ambiente_de(e)}, ip=ip_de(request))
    return fila.serializar(sol, None)


@router.get("/{solicitacao_id}")
def detalhar(solicitacao_id: int, db: Session = Depends(get_db), u: Usuario = Depends(usuario_atual)):
    sol, em = _solicitacao(db, solicitacao_id, u)
    dados = fila.serializar(sol, em)
    dados["log"] = [] if em is None else [
        {"momento": lg.momento, "fase": lg.fase, "detalhe": lg.detalhe}
        for lg in db.scalars(select(EmissaoLog).where(EmissaoLog.emissao_id == em.id).order_by(EmissaoLog.id))]
    return dados


def _xml(caminho: str | None, nome: str) -> Response:
    if not caminho or not Path(caminho).exists():
        raise HTTPException(status.HTTP_404_NOT_FOUND, "XML não disponível")
    return Response(Path(caminho).read_bytes(), media_type="application/xml",
                    headers={"Content-Disposition": f'attachment; filename="{nome}"'})


@router.get("/{solicitacao_id}/xml-dps")
def xml_dps(solicitacao_id: int, db: Session = Depends(get_db), u: Usuario = Depends(usuario_atual)):
    _sol, em = _solicitacao(db, solicitacao_id, u)
    return _xml(em.xml_dps_path if em else None, f"{(em.id_dps if em else 'dps')}.xml")


@router.get("/{solicitacao_id}/xml-nfse")
def xml_nfse(solicitacao_id: int, db: Session = Depends(get_db), u: Usuario = Depends(usuario_atual)):
    _sol, em = _solicitacao(db, solicitacao_id, u)
    return _xml(em.xml_nfse_path if em else None, f"{(em.chave_acesso if em else 'nfse')}.xml")


@router.post("/{solicitacao_id}/reprocessar", status_code=status.HTTP_202_ACCEPTED)
def reprocessar(solicitacao_id: int, request: Request, db: Session = Depends(get_db),
                u: Usuario = Depends(exige_papel("admin", "operador"))):
    sol, em = _solicitacao(db, solicitacao_id, u)
    try:
        fila.reprocessar(db, sol)
    except fila.EmissaoRecusada as ex:
        raise HTTPException(status.HTTP_409_CONFLICT, str(ex)) from ex
    auditoria.registrar(db, "emissao.reprocessar", usuario_id=u.id, empresa_id=sol.empresa_id,
                        entidade="solicitacao_emissao", entidade_id=sol.id, ip=ip_de(request))
    return fila.serializar(sol, em)
