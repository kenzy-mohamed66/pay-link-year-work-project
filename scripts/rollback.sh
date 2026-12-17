#!/usr/bin/env bash
# Puts the previous image back. Run by deploy.sh, or by hand: bash scripts/rollback.sh
set -euo pipefail
cd "$(dirname "$0")/.."
HEALTH_URL=${HEALTH_URL:-http://localhost:8000/health}

if ! docker image inspect paylink-app:previous >/dev/null 2>&1; then
    echo "no previous version to go back to"
    exit 1
fi
docker tag paylink-app:previous paylink-app:current
docker compose up -d --no-build --force-recreate \
    app notifications-worker reconciliation-worker
curl -fs --retry 20 --retry-delay 3 --retry-all-errors "$HEALTH_URL" >/dev/null
echo "rolled back to the previous version: the health check passed"
