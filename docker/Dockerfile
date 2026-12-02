# Imagem única para `api` e `worker` (o compose escolhe o comando) em dois alvos:
#   runtime — produção / PC de uso: código copiado e `pip install .`  (ÚLTIMO estágio = padrão)
#   dev     — desenvolvimento: só dependências; o código vem por bind mount em /app
#             (docker/compose.dev.yml, target: dev)

# ---------- base: SO, libs nativas, usuário ----------
FROM python:3.12-slim AS base

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1

# libs do WeasyPrint (DANFSe, fase F5), fontes livres e curl para healthcheck
RUN apt-get update && apt-get install -y --no-install-recommends \
        libpango-1.0-0 libpangoft2-1.0-0 libcairo2 libgdk-pixbuf-2.0-0 \
        shared-mime-info fonts-liberation fonts-dejavu-core curl \
    && rm -rf /var/lib/apt/lists/*

RUN useradd -m -u 1000 app && mkdir -p /data /app && chown -R app:app /data /app
WORKDIR /app
ENV NFSE_DATA_DIR=/data
EXPOSE 8000

# ---------- dev: dependências (runtime + [dev]) lidas do pyproject; sem instalar o pacote ----------
FROM base AS dev
COPY pyproject.toml README.md ./
RUN python -c "import tomllib; p = tomllib.load(open('pyproject.toml', 'rb'))['project']; \
print('\n'.join(p['dependencies'] + p['optional-dependencies']['dev']))" > /tmp/req.txt \
    && pip install -r /tmp/req.txt && rm /tmp/req.txt
# o repositório é montado em /app; PYTHONPATH resolve plataforma/, worker/ e scripts/
ENV PYTHONPATH=/app \
    WATCHFILES_FORCE_POLLING=true WATCHFILES_POLL_DELAY_MS=1000 \
    PYTEST_ADDOPTS="-o cache_dir=/tmp/pytest_cache" \
    RUFF_CACHE_DIR=/tmp/ruff_cache
USER app
CMD ["uvicorn", "plataforma.main:app", "--host", "0.0.0.0", "--port", "8000", "--reload", "--reload-dir", "plataforma"]

# ---------- runtime: produção e PC de uso ----------
FROM base AS runtime
COPY pyproject.toml README.md alembic.ini ./
COPY docker/requirements-runtime.txt ./
COPY plataforma ./plataforma
COPY worker ./worker
COPY scripts ./scripts
COPY alembic ./alembic
RUN pip install -c requirements-runtime.txt . && chown -R app:app /app
USER app
CMD ["uvicorn", "plataforma.main:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "2", "--proxy-headers", "--forwarded-allow-ips", "*"]
