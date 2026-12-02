#!/usr/bin/env bash
# Pulls new bank transactions into the inbox. Run from cron on the VPS.
set -euo pipefail

cd "$(dirname "$0")/.."
echo "sync started: $(date -u +%FT%TZ)"
docker compose -f docker-compose.yml -f docker-compose.prod.yml exec -T api \
  sh -c "cd api && uv run python manage.py sync_banks"
