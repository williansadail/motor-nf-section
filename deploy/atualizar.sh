#!/usr/bin/env bash
# Aplica uma nova versão a esta instância (idempotente — pode rodar de novo sem efeito colateral).
#   ./atualizar.sh v0.2.0      # grava a tag no .env e atualiza
#   ./atualizar.sh             # sem argumento: reaplica a tag já gravada no .env
# Rollback: rode de novo com uma tag anterior (ver CHANGELOG.md no repositório).
set -euo pipefail
cd "$(dirname "$0")"
[ -f .env ] || { echo "não achei .env — rode isto na pasta da instalação" >&2; exit 1; }

if [ -n "${1:-}" ]; then
  sed -i "s/^NFSE_IMAGE_TAG=.*/NFSE_IMAGE_TAG=$1/" .env
fi

TAG="$(grep '^NFSE_IMAGE_TAG=' .env | cut -d= -f2-)"
DOMINIO="$(grep '^NFSE_DOMINIO=' .env | cut -d= -f2-)"
COMPOSE="docker compose --env-file .env -f compose.yml"

echo ">> atualizando para $TAG"
$COMPOSE pull
$COMPOSE up -d --wait
$COMPOSE ps

echo ">> checando /healthz"
if curl -fsS "https://$DOMINIO/healthz" >/dev/null 2>&1; then
  echo ">> OK — $TAG no ar em https://$DOMINIO"
else
  echo ">> aviso: https://$DOMINIO/healthz não respondeu — confira '$COMPOSE logs -f api'"
  exit 1
fi
