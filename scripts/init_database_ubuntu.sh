#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

if [ ! -f ".env" ]; then
  cp .env.example .env
  echo "Created .env. Edit DB_PASSWORD and rerun this script." >&2
  exit 1
fi

set -a
# shellcheck disable=SC1091
. ./.env
set +a

DB_HOST="${DB_HOST:-localhost}"
DB_PORT="${DB_PORT:-3307}"
DB_NAME="${DB_NAME:-myts}"
DB_USER="${DB_USER:-tradeuser}"
DB_PASSWORD="${DB_PASSWORD:-}"
MYSQL_ROOT_USER="${MYSQL_ROOT_USER:-root}"
MYSQL_ROOT_PASSWORD="${MYSQL_ROOT_PASSWORD:-}"
MYSQL_BIN="${MYSQL_BIN:-mysql}"
SKIP_USER_CREATE="${SKIP_USER_CREATE:-0}"

if ! command -v "$MYSQL_BIN" >/dev/null 2>&1; then
  echo "mysql client not found. Install mariadb-client/mysql-client or set MYSQL_BIN." >&2
  exit 1
fi

if [ "$SKIP_USER_CREATE" != "1" ] && { [ -z "$DB_PASSWORD" ] || [ "$DB_PASSWORD" = "change-me" ]; }; then
  echo "Set DB_PASSWORD in .env before creating the application user." >&2
  exit 1
fi

sql_string() {
  printf "%s" "$1" | sed "s/'/''/g"
}

DB_NAME_SQL="${DB_NAME//\`/\`\`}"
DB_USER_SQL="$(sql_string "$DB_USER")"
DB_PASSWORD_SQL="$(sql_string "$DB_PASSWORD")"

ROOT_ARGS=(-h "$DB_HOST" -P "$DB_PORT" -u "$MYSQL_ROOT_USER")
if [ -n "$MYSQL_ROOT_PASSWORD" ]; then
  ROOT_ARGS+=("-p$MYSQL_ROOT_PASSWORD")
fi

if [ "$SKIP_USER_CREATE" = "1" ]; then
  "$MYSQL_BIN" "${ROOT_ARGS[@]}" <<SQL
CREATE DATABASE IF NOT EXISTS \`$DB_NAME_SQL\` CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
SQL
else
  "$MYSQL_BIN" "${ROOT_ARGS[@]}" <<SQL
CREATE DATABASE IF NOT EXISTS \`$DB_NAME_SQL\` CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
CREATE USER IF NOT EXISTS '$DB_USER_SQL'@'%' IDENTIFIED BY '$DB_PASSWORD_SQL';
CREATE USER IF NOT EXISTS '$DB_USER_SQL'@'localhost' IDENTIFIED BY '$DB_PASSWORD_SQL';
GRANT SELECT, INSERT, UPDATE, DELETE, CREATE, ALTER, INDEX, DROP ON \`$DB_NAME_SQL\`.* TO '$DB_USER_SQL'@'%';
GRANT SELECT, INSERT, UPDATE, DELETE, CREATE, ALTER, INDEX, DROP ON \`$DB_NAME_SQL\`.* TO '$DB_USER_SQL'@'localhost';
FLUSH PRIVILEGES;
SQL
fi

"$MYSQL_BIN" "${ROOT_ARGS[@]}" "$DB_NAME" < sql/001_pattern_analysis_schema.sql
echo "Database bootstrap complete for $DB_NAME."
