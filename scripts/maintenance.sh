#!/usr/bin/env bash
# Weekly housekeeping for the prod stack. Run from cron on the VPS.
set -euo pipefail

cd "$(dirname "$0")/.."
COMPOSE=(docker compose -f docker-compose.yml -f docker-compose.prod.yml)

# Every sign-in and token refresh writes a row to the token tables, and rows
# whose token has expired are never removed on their own.
"${COMPOSE[@]}" exec -T api sh -c "cd api && uv run python manage.py flushexpiredtokens"

# Each deploy leaves behind old image layers and build cache; on a 10 GB disk
# they would eventually fill it. Only unused data is removed: running
# containers, their images and the volumes (the database) are never touched.
docker image prune -f
docker builder prune -f --filter "until=168h"

echo "maintenance ok: $(date -u +%FT%TZ)"
