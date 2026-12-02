#!/usr/bin/env bash
# Restaura no host novo o pacote gerado por migrar_host.sh. Executar na raiz do
# repositório clonado na VPS (ou no PC, para ensaiar a restauração):
#   ./scripts/restaurar_host.sh ~/migracao-AAAAMMDD-HHMM
# Ensaio no mesmo PC sem tocar nos volumes de uso (projeto separado, porta 8089):
#   COMPOSE_PROJECT_NAME=nfse-ensaio COMPOSE_EXTRA=" -f docker/compose.ensaio.yml" ./scripts/restaurar_host.sh <pasta>
set -euo pipefail
export MSYS_NO_PATHCONV=1            # Git Bash no Windows: não converter "/b" em "B:\"
cd "$(dirname "$0")/.."
ORIGEM="${1:?informe a pasta do pacote de migração}"
ORIGEM_HOST="$(cd "$ORIGEM" && (pwd -W 2>/dev/null || pwd))"
PROJ="${COMPOSE_PROJECT_NAME:-nfse}"
COMPOSE="docker compose -p $PROJ --env-file .env -f docker/compose.yml${COMPOSE_EXTRA:-}"
VOL="${PROJ}_data"

( cd "$ORIGEM" && sha256sum -c SHA256SUMS )
if [ "$PROJ" = "nfse" ]; then      # no ensaio, .env e secrets do repositório ficam como estão
  cp "$ORIGEM/.env" .env && mkdir -p secrets && cp -r "$ORIGEM/secrets/." secrets/
fi
echo ">> subindo só o Postgres"
$COMPOSE up -d postgres
until $COMPOSE exec -T postgres pg_isready -U nfse -d nfse >/dev/null 2>&1; do sleep 2; done
echo ">> restaurando o banco"
$COMPOSE exec -T postgres pg_restore -U nfse -d nfse --clean --if-exists --no-owner < "$ORIGEM/nfse.dump"
echo ">> restaurando o volume de dados"
docker run --rm -v "$VOL":/data -v "$ORIGEM_HOST":/b alpine sh -c 'cd /data && tar xzf /b/data.tgz'
echo ">> subindo tudo (a api aplica migrações pendentes no boot)"
$COMPOSE up -d --build
$COMPOSE ps
echo ">> valide: login no painel, dashboard com worker ativo, python -m scripts.doctor"
