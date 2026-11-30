#!/usr/bin/env bash
# Daily Postgres dump for the prod stack. Run from cron on the VPS.
#
# Restore (into a running stack):
#   gunzip -c /var/backups/cashew/<file>.sql.gz | \
#     docker compose -f docker-compose.yml -f docker-compose.prod.yml exec -T db psql -U cashew -d cashew
#
# A copy that stays on the same disk does not survive losing the server.
# Set RCLONE_REMOTE (e.g. r2:cashew-backups) to also push each dump off the box.
set -euo pipefail

cd "$(dirname "$0")/.."
BACKUP_DIR="${BACKUP_DIR:-/var/backups/cashew}"
KEEP_DAYS="${KEEP_DAYS:-14}"
COMPOSE=(docker compose -f docker-compose.yml -f docker-compose.prod.yml)

mkdir -p "$BACKUP_DIR"
file="$BACKUP_DIR/cashew-$(date -u +%Y%m%dT%H%M%SZ).sql.gz"
trap 'rm -f "$file.tmp"' EXIT

"${COMPOSE[@]}" exec -T db pg_dump -U cashew -d cashew | gzip > "$file.tmp"
gzip -t "$file.tmp"
mv "$file.tmp" "$file"

find "$BACKUP_DIR" -name 'cashew-*.sql.gz' -mtime "+$KEEP_DAYS" -delete

if [ -n "${RCLONE_REMOTE:-}" ]; then
  rclone copy "$file" "$RCLONE_REMOTE"
fi

echo "backup ok: $file ($(du -h "$file" | cut -f1))"
