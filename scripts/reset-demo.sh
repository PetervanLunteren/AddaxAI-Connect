#!/bin/bash
# Start a demo server fresh: empty it and fill it with the demo projects.
#
#   bash scripts/reset-demo.sh
#
# Runs every night from cron on a server with demo_mode true (see the
# app-deploy role), and once at the end of a deploy. Everything a visitor
# made is gone afterwards: projects, uploads, users, settings.
#
# The workers stop while scripts/populate_demo_data.py runs, so none of them
# is busy with an image whose row disappears, and start again afterwards,
# also when the script fails. The restart empties the memory of the
# classification worker, which keeps every model a visitor's project loaded.
set -euo pipefail

APP_DIR="${APP_DIR:-/opt/addaxai-connect}"
cd "$APP_DIR"

# The same check as in the script, before anything is stopped.
if ! grep -qx 'DEMO_MODE=true' .env; then
    echo "Refusing to run: DEMO_MODE is not true in $APP_DIR/.env" >&2
    exit 1
fi

echo "[$(date -u +'%Y-%m-%d %H:%M:%S UTC')] Resetting the demo"

# Everything but the services the script itself needs.
WORKERS=$(docker compose config --services | grep -vxE 'postgres|redis|minio|minio-init|api|frontend')

trap 'docker compose up -d' EXIT
# shellcheck disable=SC2086
docker compose stop $WORKERS
docker compose exec -T api python /app/scripts/populate_demo_data.py
