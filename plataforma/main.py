"""Aplicação FastAPI (processo `api`). Sem scheduler, sem threads: todo
trabalho de fundo é do processo `worker` (python -m worker)."""
import mimetypes
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from slowapi import _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded
from sqlalchemy import text

from .api.painel import router as painel_router
from .api.painel.auth import limiter
from .core.config import get_settings
from .core.db import get_engine
from .core.logging import configurar, get_logger
from .web.rotas import router as web_router

log = get_logger("api")
mimetypes.add_type("font/woff2", ".woff2")   # StaticFiles serve a fonte com o tipo certo


@asynccontextmanager
async def lifespan(app: FastAPI):
    s = get_settings()
    configurar(s.log_nivel)
    s.master_key_bytes()          # falha cedo se o cofre não puder ser aberto
    s.criar_diretorios()
    with get_engine().connect() as conn:
        conn.execute(text("select 1"))
    log.info("api.iniciada", versao=s.versao_aplicativo, dominio=s.dominio)
    yield


def create_app() -> FastAPI:
    s = get_settings()
    app = FastAPI(title="nfse-plataforma", version=s.versao_aplicativo, lifespan=lifespan,
                  docs_url="/api/docs", redoc_url=None, openapi_url="/api/openapi.json")
    app.state.limiter = limiter
    app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)
    app.include_router(painel_router)
    app.include_router(web_router)
    app.mount("/static", StaticFiles(directory=str(Path(__file__).parent / "web" / "static")),
              name="static")

    @app.get("/healthz", include_in_schema=False)
    def healthz():
        try:
            with get_engine().connect() as conn:
                conn.execute(text("select 1"))
        except Exception as e:  # noqa: BLE001
            return JSONResponse({"ok": False, "db": str(e)[:200]}, status_code=503)
        return {"ok": True}

    @app.exception_handler(Exception)
    async def _erro_generico(request: Request, exc: Exception):
        log.exception("api.erro_nao_tratado", path=request.url.path)
        return JSONResponse({"detail": "Erro interno"}, status_code=500)

    return app


app = create_app()
