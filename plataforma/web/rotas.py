"""Páginas do painel (Jinja2). A autenticação é verificada aqui só para
redirecionar ao login; os dados vêm da API JSON via fetch."""
from hashlib import sha256
from pathlib import Path

from fastapi import APIRouter, Depends, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates

from ..api.deps import usuario_opcional
from ..core.config import get_settings
from ..core.modelos import Usuario

BASE = Path(__file__).resolve().parent
templates = Jinja2Templates(directory=str(BASE / "templates"))
router = APIRouter(include_in_schema=False)


def estatico(caminho: str) -> str:
    """O conteudo identifica a URL para renovar o cache em cada entrega."""
    versao = sha256((BASE / "static" / caminho).read_bytes()).hexdigest()[:12]
    return f"/static/{caminho}?v={versao}"


templates.env.globals["estatico"] = estatico

PAGINAS = {
    "dashboard": ("/", "dashboard.html", "Dashboard", None),
    "empresas": ("/empresas", "empresas.html", "Emitentes", None),
    "pessoas": ("/pessoas", "pessoas.html", "Empresas", None),
    "emissao": ("/emissao", "emissao.html", "Emissão de NFS-e", None),
    "notas": ("/notas", "notas.html", "Notas fiscais", None),
    "eventos": ("/eventos", "eventos.html", "Eventos de NFS-e", None),
    "sincronizacao": ("/sincronizacao", "sincronizacao.html", "Sincronizador de documentos fiscais", None),
    "configuracoes": ("/configuracoes", "configuracoes.html", "Configurações", None),
    "usuarios": ("/configuracoes/usuarios", "usuarios.html", "Usuários da equipe", "admin"),
    "auditoria": ("/auditoria", "auditoria.html", "Auditoria", None),
    "logs_tarefas": ("/logs/tarefas", "logs_tarefas.html", "Logs de tarefas", None),
}

SECOES = ("Operação", "Administração")
MENU = [
    {"chave": "dashboard", "rotulo": "Dashboard", "href": "/", "icone": "layout-dashboard", "secao": "Operação"},
    {"chave": "emissao", "rotulo": "Emissão", "href": "/emissao", "icone": "send", "secao": "Operação"},
    {"chave": "notas", "rotulo": "Notas", "href": "/notas", "icone": "file-text", "secao": "Operação"},
    {"chave": "eventos", "rotulo": "Eventos", "href": "/eventos", "icone": "activity", "secao": "Operação"},
    {"chave": "sincronizacao", "rotulo": "Sincronização", "href": "/sincronizacao", "icone": "refresh-cw",
     "secao": "Operação"},
    {"chave": "empresas", "rotulo": "Emitentes", "href": "/empresas", "icone": "building", "secao": "Administração"},
    {"chave": "pessoas", "rotulo": "Empresas", "href": "/pessoas", "icone": "user-round", "secao": "Administração"},
    {"chave": "configuracoes", "rotulo": "Configurações", "href": "/configuracoes", "icone": "settings",
     "secao": "Administração"},
    {"chave": "usuarios", "rotulo": "Usuários", "href": "/configuracoes/usuarios", "icone": "users",
     "secao": "Administração"},
    {"chave": "auditoria", "rotulo": "Logs e auditoria", "href": "/auditoria", "icone": "scroll-text",
     "secao": "Administração"},
]


def _menu_para(u: Usuario) -> list[tuple[str, list[dict]]]:
    """Menu lateral agrupado por seção, só com as páginas que o papel do usuário pode ver."""
    visiveis = [m for m in MENU if PAGINAS[m["chave"]][3] in (None, u.papel)]
    return [(secao, [m for m in visiveis if m["secao"] == secao]) for secao in SECOES]


def _render(request: Request, pagina: str, u: Usuario, **ctx) -> HTMLResponse:
    _, template, titulo, _ = PAGINAS[pagina]
    return templates.TemplateResponse(request, template, {
        "usuario": u, "pagina": pagina, "menu_pagina": "auditoria" if pagina == "logs_tarefas" else pagina,
        "titulo": titulo, "menu": _menu_para(u),
        "versao": get_settings().versao_aplicativo, "ui_teste": get_settings().ui_teste, **ctx})


@router.get("/login", response_class=HTMLResponse)
def login(request: Request, u: Usuario | None = Depends(usuario_opcional)):
    if u:
        return RedirectResponse("/", status_code=303)
    return templates.TemplateResponse(request, "login.html", {"versao": get_settings().versao_aplicativo})


def _pagina(nome: str):
    caminho, _, _, papel = PAGINAS[nome]

    def _view(request: Request, u: Usuario | None = Depends(usuario_opcional)):
        if u is None:
            return RedirectResponse(f"/login?next={caminho}", status_code=303)
        if papel and u.papel != papel:
            return RedirectResponse("/", status_code=303)
        return _render(request, nome, u)
    return _view


for _nome, (_caminho, _t, _titulo, _p) in PAGINAS.items():
    router.add_api_route(_caminho, _pagina(_nome), methods=["GET"], response_class=HTMLResponse,
                         name=_nome)
