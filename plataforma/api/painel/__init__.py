"""Rotas JSON usadas pelo painel (autenticação por sessão)."""
from fastapi import APIRouter, Depends

from ..deps import csrf_guard
from . import (
    auditoria,
    auth,
    certificados,
    configuracoes,
    consultas,
    dashboard,
    documentos_fiscais,
    emissao,
    empresas,
    eventos_emissao,
    notas,
    pessoas,
    rascunhos_emissao,
    tarefas,
    usuarios,
)

router = APIRouter(prefix="/api", dependencies=[Depends(csrf_guard)])
for r in (auth.router, dashboard.router, empresas.router, certificados.router,
          usuarios.router, auditoria.router, tarefas.router, notas.router, notas.eventos_router,
          configuracoes.router, emissao.router, consultas.router,
          eventos_emissao.router, pessoas.router, rascunhos_emissao.router, documentos_fiscais.router):
    router.include_router(r)
