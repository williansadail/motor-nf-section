#!/usr/bin/env bash
# Empacota TUDO que precisa migrar de um host para outro (PC de teste -> VPS):
# dump do Postgres, volume de dados (storage/vault), .env e secrets, com checksums.
#   ./scripts/migrar_host.sh [pasta_destino]   (padrão: ./migracao-AAAAMMDD-HHMM)
# Variáveis opcionais: COMPOSE_PROJECT_NAME (padrão nfse), COMPOSE_EXTRA (" -f docker/compose.local.yml").
set -euo pipefail
export MSYS_NO_PATHCONV=1            # Git Bash no Windows: não converter "/b" em "B:\"
cd "$(dirname "$0")/.."
HOST_PWD="$(pwd -W 2>/dev/null || pwd)"
DEST="${1:-migracao-$(date +%Y%m%d-%H%M)}"
mkdir -p "$DEST"
PROJ="${COMPOSE_PROJECT_NAME:-nfse}"
COMPOSE="docker compose -p $PROJ --env-file .env -f docker/compose.yml${COMPOSE_EXTRA:-}"
VOL="${PROJ}_data"

trap '$COMPOSE start api worker >/dev/null 2>&1 || true' EXIT   # religa api/worker mesmo se algo falhar
echo ">> pausando api/worker (o Postgres continua para o dump consistente)"
$COMPOSE stop api worker
echo ">> pg_dump"
$COMPOSE exec -T postgres pg_dump -Fc -U nfse nfse > "$DEST/nfse.dump"
echo ">> volume de dados (storage, storage_homolog, vault)"
docker run --rm -v "$VOL":/data -v "$HOST_PWD/$DEST":/b alpine sh -c 'cd /data && tar czf /b/data.tgz .'
echo ">> configuração e segredos"
cp .env "$DEST/.env" && cp -r secrets "$DEST/secrets"
( cd "$DEST" && sha256sum nfse.dump data.tgz .env secrets/* > SHA256SUMS )
$COMPOSE start api worker
trap - EXIT
echo ">> pacote pronto em $DEST/ — copie para o novo host com: scp -r $DEST usuario@vps:~/"
