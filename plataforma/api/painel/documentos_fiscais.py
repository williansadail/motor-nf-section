"""Acervo de NF-e capturado pelo sincronizador, sempre no escopo de uma empresa."""
import hashlib
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import Response
from pydantic import BaseModel, ConfigDict
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from ...core import auditoria
from ...core.documentos_controlados import catalogo_tipos
from ...core.modelos import (
    CapturaFiscal,
    ConsultaFiscal,
    CursorFiscal,
    Dfe,
    DfeEmpresa,
    Empresa,
    Usuario,
)
from ...documentos.captura_nfe import _lock_fluxo
from ...documentos.politica_nfe import serializar_controle
from ..deps import empresa_autorizada, exige_papel, get_db, ip_de, usuario_atual

router = APIRouter(prefix="/documentos-fiscais", tags=["documentos fiscais"])


def _empresa(db: Session, usuario: Usuario, empresa_id: int) -> Empresa:
    empresa_autorizada(usuario, empresa_id)
    empresa = db.get(Empresa, empresa_id)
    if empresa is None:
        raise HTTPException(404, "Emitente não encontrado")
    return empresa


def _tipo_arquivo(schema: str | None) -> tuple[str, str]:
    nome = (schema or "").lower()
    if "evento" in nome:
        return "evento", "Evento da NF-e"
    if nome.startswith("resnfe_"):
        return "resumo", "Resumo da NF-e"
    return "nota", "XML da nota"


@router.get("/tipos")
def tipos(usuario: Usuario = Depends(usuario_atual)):
    return catalogo_tipos()


class ReconciliacaoIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    confirmo_continuidade: Literal[True]


@router.post("/controle-nfe/{empresa_id}/revisar")
def revisar(empresa_id: int, dados: ReconciliacaoIn, request: Request,
            db: Session = Depends(get_db), usuario: Usuario = Depends(exige_papel("admin", "operador"))):
    empresa = _empresa(db, usuario, empresa_id)
    with _lock_fluxo(db, empresa.cnpj) as adquirido:
        if not adquirido:
            raise HTTPException(409, "Aguarde o término da consulta NF-e em andamento")
        cursor = db.scalar(select(CursorFiscal).where(
            CursorFiscal.empresa_id == empresa.id, CursorFiscal.fonte == "sefaz_nfe",
            CursorFiscal.ambiente == "producao", CursorFiscal.documento_consultado == empresa.cnpj))
        if cursor is None or not serializar_controle(cursor)["retomada_disponivel"]:
            raise HTTPException(409, "A retomada exige revisão de consumo recorrente e cumprimento da espera")
        controle = dict(cursor.controle_consulta or {})
        controle.update(estado="aguardando", revisao_motivo=None,
                        mensagem="Revisão operacional registrada. A captura poderá continuar a partir do mesmo NSU.")
        cursor.controle_consulta, cursor.ultimo_erro = controle, None
        auditoria.registrar(db, "nfe.revisao_operacional", usuario_id=usuario.id,
                            empresa_id=empresa.id, entidade="cursor_fiscal", entidade_id=cursor.id,
                            depois={"ultimo_nsu": cursor.ultimo_nsu,
                                    "consumos_consecutivos": controle.get("consumos_consecutivos")},
                            ip=ip_de(request))
        return serializar_controle(cursor)


@router.post("/controle-nfe/{empresa_id}/reconciliar")
def reconciliar(empresa_id: int, dados: ReconciliacaoIn, request: Request,
                db: Session = Depends(get_db), usuario: Usuario = Depends(exige_papel("admin", "operador"))):
    empresa = _empresa(db, usuario, empresa_id)
    with _lock_fluxo(db, empresa.cnpj) as adquirido:
        if not adquirido:
            raise HTTPException(409, "Aguarde o término da consulta NF-e em andamento")
        cursor = db.scalar(select(CursorFiscal).where(
            CursorFiscal.empresa_id == empresa.id, CursorFiscal.fonte == "sefaz_nfe",
            CursorFiscal.ambiente == "producao", CursorFiscal.documento_consultado == empresa.cnpj))
        if cursor is None or not serializar_controle(cursor)["reconciliacao_disponivel"]:
            raise HTTPException(409, "Não existe posição oficial elegível para reconciliação")
        controle = dict(cursor.controle_consulta or {})
        referencia = controle["nsu_informado_sefaz"]
        resposta = db.scalar(select(ConsultaFiscal).where(
            ConsultaFiscal.cursor_id == cursor.id, ConsultaFiscal.estado == "recebida",
            ConsultaFiscal.codigo_retorno == "656").order_by(ConsultaFiscal.id.desc()).limit(1))
        if resposta is None or resposta.nsu_retornado != referencia or referencia <= cursor.ultimo_nsu:
            raise HTTPException(409, "A referência deve corresponder ao retorno SEFAZ preservado, sem retroceder o cursor")
        antes = {"ultimo_nsu": cursor.ultimo_nsu, "proxima_consulta_em": str(cursor.proxima_consulta_em)}
        aviso = "A continuidade foi reconciliada com a posição informada pela SEFAZ. Confira os XMLs e arquivos anteriores e, se houver outra fonte de captura, recupere-os de lá. O histórico anterior não foi capturado automaticamente."
        controle.update(estado="aguardando", revisao_motivo=None, aviso_historico=aviso,
                        mensagem=aviso, reconciliado_por=usuario.id,
                        nsu_anterior_reconciliacao=cursor.ultimo_nsu)
        cursor.ultimo_nsu = referencia
        cursor.max_nsu = max(cursor.max_nsu, referencia, resposta.max_nsu_retornado or 0)
        cursor.controle_consulta, cursor.ultimo_erro = controle, None
        # Preserva integralmente a pausa existente. Não faz consulta nem redefine o NSU para zero.
        auditoria.registrar(db, "nfe.reconciliar_continuidade", usuario_id=usuario.id,
                            empresa_id=empresa.id, entidade="cursor_fiscal", entidade_id=cursor.id,
                            antes=antes, depois={"ultimo_nsu": referencia, "consulta_id": resposta.id,
                                                 "aviso_historico": aviso}, ip=ip_de(request))
        return serializar_controle(cursor)


@router.get("")
def listar(empresa_id: int = Query(..., gt=0), familia: Literal["nfe"] = "nfe",
           limite: int = Query(25, ge=1, le=100), offset: int = Query(0, ge=0),
           com_total: bool = False, db: Session = Depends(get_db),
           usuario: Usuario = Depends(usuario_atual)):
    _empresa(db, usuario, empresa_id)
    vinculos = select(DfeEmpresa.dfe_id).where(DfeEmpresa.empresa_id == empresa_id)
    # Um evento isolado não autoriza expor o cabeçalho recebido por outro CNPJ.
    documentos_proprios = select(CapturaFiscal.dfe_id).where(
        CapturaFiscal.empresa_id == empresa_id, CapturaFiscal.status == "processada",
        or_(CapturaFiscal.schema.like("resNFe_%"), CapturaFiscal.schema.like("procNFe_%"),
            CapturaFiscal.schema.like("nfeProc_%")))
    consulta = select(Dfe).where(Dfe.familia == familia, Dfe.id.in_(vinculos),
                                 Dfe.id.in_(documentos_proprios))
    total = db.scalar(select(func.count()).select_from(consulta.subquery())) if com_total else None
    documentos = list(db.scalars(consulta.order_by(
        Dfe.data_emissao.desc().nulls_last(), Dfe.id.desc()).limit(limite).offset(offset)))
    ids = [d.id for d in documentos]
    papeis: dict[int, list[str]] = {}
    arquivos: dict[int, list[dict]] = {}
    if ids:
        for vinculo in db.scalars(select(DfeEmpresa).where(
            DfeEmpresa.empresa_id == empresa_id, DfeEmpresa.dfe_id.in_(ids))):
            papeis.setdefault(vinculo.dfe_id, []).append(vinculo.papel)
        # Não carrega os blobs em memória na listagem e não expõe capturas de outro CNPJ.
        campos = (CapturaFiscal.id, CapturaFiscal.dfe_id, CapturaFiscal.schema,
                  CapturaFiscal.status, CapturaFiscal.nsu,
                  func.octet_length(CapturaFiscal.conteudo).label("tamanho"))
        for captura in db.execute(select(*campos).where(
            CapturaFiscal.empresa_id == empresa_id, CapturaFiscal.dfe_id.in_(ids),
            CapturaFiscal.status == "processada").order_by(CapturaFiscal.id.desc())):
            tipo, rotulo = _tipo_arquivo(captura.schema)
            arquivos.setdefault(captura.dfe_id, []).append({
                "id": captura.id, "schema": captura.schema, "status": captura.status,
                "tipo": tipo, "rotulo": rotulo,
                "nsu": captura.nsu, "tamanho": captura.tamanho,
                "download_url": f"/api/documentos-fiscais/{captura.dfe_id}/arquivos/{captura.id}?empresa_id={empresa_id}",
            })
    completos = {dfe_id for dfe_id, capturas in arquivos.items() if any(
        (c["schema"] or "").lower().startswith(("procnfe_", "nfeproc_")) for c in capturas)}
    itens = [{
        "id": d.id, "familia": d.familia, "ambiente": d.ambiente,
        "chave_acesso": d.chave_acesso, "numero": d.numero, "serie": d.serie,
        "data_emissao": d.data_emissao, "emitente_documento": d.emitente_documento,
        "emitente_nome": d.emitente_nome,
        "destinatario_documento": d.destinatario_documento if d.id in completos else None,
        "destinatario_nome": d.destinatario_nome if d.id in completos else None,
        "valor_total": str(d.valor_total) if d.valor_total is not None else None,
        "situacao": d.situacao, "nivel_informacao": "completo" if d.id in completos else "resumo",
        "versao_layout": d.versao_layout, "papeis": sorted(papeis.get(d.id, [])),
        "arquivos": arquivos.get(d.id, []),
    } for d in documentos]
    return {"total": total, "itens": itens, "limite": limite, "offset": offset}


@router.get("/{documento_id}/arquivos/{captura_id}")
def baixar(documento_id: int, captura_id: int, request: Request,
           empresa_id: int = Query(..., gt=0), db: Session = Depends(get_db),
           usuario: Usuario = Depends(usuario_atual)):
    _empresa(db, usuario, empresa_id)
    vinculo = db.scalar(select(DfeEmpresa.id).where(
        DfeEmpresa.dfe_id == documento_id, DfeEmpresa.empresa_id == empresa_id).limit(1))
    if vinculo is None:
        raise HTTPException(404, "Documento não encontrado para este emitente")
    captura = db.scalar(select(CapturaFiscal).where(
        CapturaFiscal.id == captura_id, CapturaFiscal.empresa_id == empresa_id,
        CapturaFiscal.dfe_id == documento_id, CapturaFiscal.status == "processada"))
    if captura is None:
        raise HTTPException(404, "Arquivo recebido não encontrado para este emitente")
    if captura.codificacao != "doczip_base64" or captura.fonte != "sefaz_nfe":
        raise HTTPException(409, "Formato de arquivo ainda não disponível para download")
    if hashlib.sha256(captura.conteudo).hexdigest() != captura.sha256:
        raise HTTPException(409, "A integridade do arquivo recebido precisa ser verificada")
    from ...integracoes.nfe import decodificar_doczip

    try:
        conteudo = decodificar_doczip(captura.conteudo)
    except (ValueError, TypeError) as exc:
        raise HTTPException(409, "Não foi possível abrir o XML recebido") from exc
    categoria = "evento" if captura.evento_id else (
        "resumo" if (captura.schema or "").lower().startswith("res") else "nota")
    nome = f"nfe-{documento_id}-{categoria}-{captura.id}.xml"
    auditoria.registrar(db, "dfe.xml_download", usuario_id=usuario.id, empresa_id=empresa_id,
                        entidade="captura_fiscal", entidade_id=captura.id, ip=ip_de(request))
    return Response(conteudo, media_type="application/xml", headers={
        "Content-Disposition": f'attachment; filename="{nome}"',
        "Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff",
    })
