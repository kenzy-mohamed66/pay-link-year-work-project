#!/usr/bin/env bash
# Deploys the stack. If the new version is not healthy, goes back to the previous one.
set -euo pipefail
cd "$(dirname "$0")/.."
export HEALTH_URL=${HEALTH_URL:-http://localhost:8000/health}

# Keep the running image as "previous" before building the new "current".
if docker image inspect paylink-app:current >/dev/null 2>&1; then
    docker tag paylink-app:current paylink-app:previous
fi

docker compose build app  # one image for the app and both workers
docker compose up -d --wait db rabbitmq
bash scripts/migrate.sh
docker compose up -d --no-build app notifications-worker reconciliation-worker

if curl -fs --retry 20 --retry-delay 3 --retry-all-errors "$HEALTH_URL" >/dev/null; then
    echo "deployed: the health check passed"
    exit 0
fi

echo "the new version is not healthy; last log lines:"
docker compose logs --tail 50 app
bash scripts/rollback.sh
exit 1   # the pipeline must still show red, so the failed version is noticed
