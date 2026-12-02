"""Configurações do painel: agendamento da sincronização e campos padrão de
exportação. Substituem prefs.json e /api/agendamento do buscador."""
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from ...buscador import catalogo
from ...core import auditoria, configuracoes
from ...core.modelos import LogSync, Usuario
from ..deps import exige_papel, get_db, ip_de, usuario_atual

router = APIRouter(prefix="/configuracoes", tags=["configuracoes"])


class AgendamentoIn(BaseModel):
    modo: str
    intervalo_minutos: int | None = 60
    horarios: list[str] | None = None


class CamposIn(BaseModel):
    campos: list[str] | None = None


@router.get("/agendamento")
def obter_agendamento(db: Session = Depends(get_db), u: Usuario = Depends(usuario_atual)):
    cfg = configuracoes.ler(db, "agendamento")
    estado = configuracoes.ler(db, "sync_auto_estado") or {}
    ultima = db.scalar(select(LogSync).order_by(LogSync.id.desc()).limit(1))
    return {**cfg, "ultima_execucao_auto": estado.get("ultima_execucao"),
            "ultima_sync": None if ultima is None else {"fim": ultima.fim, "sucesso": ultima.sucesso}}


@router.put("/agendamento")
def salvar_agendamento(dados: AgendamentoIn, request: Request, db: Session = Depends(get_db),
                       u: Usuario = Depends(exige_papel("admin"))):
    cfg = {"modo": dados.modo, "intervalo_minutos": dados.intervalo_minutos or 60,
           "horarios": [h.strip() for h in (dados.horarios or []) if h.strip()]}
    erro = configuracoes.validar_agendamento(cfg)
    if erro:
        raise HTTPException(422, erro)
    antes = configuracoes.ler(db, "agendamento")
    configuracoes.gravar(db, "agendamento", cfg, usuario_id=u.id, commit=False)
    auditoria.registrar(db, "configuracao_agendamento", usuario_id=u.id, entidade="configuracao",
                        entidade_id="agendamento", antes=antes, depois=cfg, ip=ip_de(request))
    return cfg


@router.get("/campos")
def obter_campos(db: Session = Depends(get_db), u: Usuario = Depends(usuario_atual)):
    sel = (configuracoes.ler(db, "campos_exportacao") or {}).get("campos")
    return {"campos": catalogo.campos_validos(sel), "todos": sel in (None, []),
            "catalogo": [{"campo": c, "rotulo": r, "tag": t, "grupo": g} for c, r, t, g in catalogo.CATALOGO]}


@router.put("/campos")
def salvar_campos(dados: CamposIn, request: Request, db: Session = Depends(get_db),
                  u: Usuario = Depends(usuario_atual)):
    sel = catalogo.campos_validos(dados.campos) if dados.campos else None
    configuracoes.gravar(db, "campos_exportacao", {"campos": sel}, usuario_id=u.id, commit=False)
    auditoria.registrar(db, "configuracao_campos", usuario_id=u.id, entidade="configuracao",
                        entidade_id="campos_exportacao", depois={"campos": sel}, ip=ip_de(request))
    return {"campos": catalogo.campos_validos(sel), "todos": sel is None}
