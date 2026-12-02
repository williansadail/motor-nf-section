#!/usr/bin/env bash
# Backup local: dump do Postgres + volume de dados, com checksums, em backups/AAAAMMDD-HHMM/.
# Agende num cron diário (crontab -e):
#   0 3 * * * cd /caminho/desta/pasta && ./backup.sh >> backup.log 2>&1
# Mantém só os 14 backups locais mais recentes. Isto NÃO copia para fora da VPS — é o passo
# seguinte (ex.: rclone para um bucket) que falta para fechar o backup de verdade.
set -euo pipefail
cd "$(dirname "$0")"
[ -f .env ] || { echo "não achei .env — rode isto na pasta da instalação" >&2; exit 1; }

DEST="backups/$(date +%Y%m%d-%H%M)"
mkdir -p "$DEST"
COMPOSE="docker compose --env-file .env -f compose.yml"
VOL="nfse_data"

echo ">> pg_dump"
$COMPOSE exec -T postgres pg_dump -Fc -U nfse nfse > "$DEST/nfse.dump"
echo ">> volume de dados (storage, cofre)"
docker run --rm -v "$VOL":/data -v "$(pwd)/$DEST":/b alpine sh -c 'cd /data && tar czf /b/data.tgz .'
( cd "$DEST" && sha256sum nfse.dump data.tgz > SHA256SUMS )

ls -1dt backups/*/ 2>/dev/null | tail -n +15 | xargs -r rm -rf

echo ">> backup em $DEST/"
