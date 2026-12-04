#!/usr/bin/env bash
set -euo pipefail

# 数据库备份与恢复演练脚本（仅在指定隔离目标库上验证恢复，不覆盖生产库）
DB_HOST="${DB_HOST:-127.0.0.1}"
DB_PORT="${DB_PORT:-5432}"
DB_NAME="${DB_NAME:-tech_transfer}"
DB_USER="${DB_USER:-postgres}"
DRILL_DB="${DRILL_DB:-tech_transfer_restore_drill}"
BACKUP_DIR="${BACKUP_DIR:-./backups}"
mkdir -p "$BACKUP_DIR"

STAMP="$(date +%Y%m%d_%H%M%S)"
DUMP_FILE="${BACKUP_DIR}/${DB_NAME}_${STAMP}.dump"

echo "[backup] dumping ${DB_NAME} -> ${DUMP_FILE}"
pg_dump -h "$DB_HOST" -p "$DB_PORT" -U "$DB_USER" -Fc -f "$DUMP_FILE" "$DB_NAME"
echo "[restore-drill] recreating ${DRILL_DB}"
dropdb --if-exists -h "$DB_HOST" -p "$DB_PORT" -U "$DB_USER" "$DRILL_DB"
createdb -h "$DB_HOST" -p "$DB_PORT" -U "$DB_USER" "$DRILL_DB"
pg_restore -h "$DB_HOST" -p "$DB_PORT" -U "$DB_USER" -d "$DRILL_DB" "$DUMP_FILE"
psql -h "$DB_HOST" -p "$DB_PORT" -U "$DB_USER" -d "$DRILL_DB" -c "SELECT COUNT(*) AS tables FROM information_schema.tables WHERE table_schema='public';"
echo "[restore-drill] completed successfully"
