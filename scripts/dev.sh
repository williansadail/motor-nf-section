#!/usr/bin/env bash
# Atalhos do ambiente de desenvolvimento em Docker (projeto Compose nfse-dev, docker/compose.dev.yml).
#   ./scripts/dev.sh up | down | build | test [args] | lint | fmt | sh | migrate | revision "msg"
#                    | logs [serviço...] | psql [banco] [args] | admin --email .. --nome .. --senha ..
#                    | chave | reset-db
set -euo pipefail
export MSYS_NO_PATHCONV=1
cd "$(dirname "$0")/.."
COMPOSE="docker compose -f docker/compose.dev.yml"

# Git Bash (mintty) precisa de winpty para sessões interativas; o terminal do VS Code não.
# Sem terminal (CI, pipes): -T para o compose não tentar alocar TTY.
TTY=""; NOTTY=""
if [ -t 0 ]; then
  if [ -z "${TERM_PROGRAM:-}" ] && command -v winpty >/dev/null 2>&1; then TTY="winpty"; fi
else
  NOTTY="-T"
fi

chave() {   # master key de DESENVOLVIMENTO (gitignorada): Fernet = base64url de 32 bytes
  mkdir -p docker/dev
  if [ ! -s docker/dev/master_key ]; then
    openssl rand -base64 32 | tr '+/' '-_' | tr -d '\r\n' > docker/dev/master_key
    echo ">> chave de dev gerada em docker/dev/master_key"
  fi
}

# roda no container api (exec se estiver de pé; senão um container efêmero, subindo o postgres)
no_api() {
  if [ -n "$($COMPOSE ps --status running -q api 2>/dev/null)" ]; then
    $TTY $COMPOSE exec $NOTTY api "$@"
  else
    chave
    $TTY $COMPOSE run --rm $NOTTY api "$@"
  fi
}

case "${1:-}" in
  up)       chave; shift; $COMPOSE up -d --build --wait "$@"
            echo ">> API: http://127.0.0.1:8000   Postgres: 127.0.0.1:5433 (nfse / nfse_test)" ;;
  down)     shift; $COMPOSE down "$@" ;;
  build)    $COMPOSE build ;;
  test)     shift; no_api pytest "$@" ;;
  lint)     no_api ruff check . ;;
  fmt)      no_api ruff check --fix . ;;
  sh)       no_api bash ;;
  migrate)  no_api alembic upgrade head ;;
  revision) shift; no_api alembic revision --autogenerate -m "$*" ;;
  logs)     shift; $COMPOSE logs -f "${@:-api}" ;;
  psql)     shift; db="${1:-nfse}"; [ $# -gt 0 ] && shift; $TTY $COMPOSE exec $NOTTY postgres psql -U nfse -d "$db" "$@" ;;
  admin)    shift; no_api python -m scripts.criar_admin "$@" ;;
  chave)    chave ;;
  reset-db) $COMPOSE down -v && exec "$0" up ;;
  *)        sed -n '2,5p' "$0"; exit 1 ;;
esac
