#!/usr/bin/env bash
# Applies every migrations/*.sql file once, in order, and remembers which ones ran.
# PSQL can be overridden (the tests use it); by default it talks to the db container.
set -euo pipefail
cd "$(dirname "$0")/.."
PSQL=${PSQL:-"docker compose exec -T db psql -U paylink -d paylink -v ON_ERROR_STOP=1 -q"}

$PSQL -c "CREATE TABLE IF NOT EXISTS schema_migrations (
    name TEXT PRIMARY KEY, applied_at TIMESTAMPTZ NOT NULL DEFAULT now())"

# A database made before this script existed already has the tables.
old=$($PSQL -tAc "SELECT (SELECT count(*) FROM schema_migrations) = 0
                         AND to_regclass('public.biller') IS NOT NULL")

for file in migrations/*.sql; do
    name=$(basename "$file")
    if [ "$old" = "t" ]; then
        $PSQL -c "INSERT INTO schema_migrations (name) VALUES ('$name')"
        echo "already applied: $name"
        continue
    fi
    done_already=$($PSQL -tAc "SELECT 1 FROM schema_migrations WHERE name = '$name'")
    if [ -n "$done_already" ]; then
        continue
    fi
    echo "applying $name"
    { cat "$file"; echo; echo "INSERT INTO schema_migrations (name) VALUES ('$name');"; } \
        | $PSQL --single-transaction -f -
done
