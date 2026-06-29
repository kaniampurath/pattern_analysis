#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$ROOT"

BOOTSTRAP_DB=0
REQUIRE_REDIS=0
PYTHON_BIN="${PYTHON_BIN:-python3}"

for arg in "$@"; do
  case "$arg" in
    --bootstrap-database) BOOTSTRAP_DB=1 ;;
    --require-redis) REQUIRE_REDIS=1 ;;
    --python=*) PYTHON_BIN="${arg#*=}" ;;
    -h|--help)
      echo "Usage: ./install_ubuntu.sh [--bootstrap-database] [--require-redis] [--python=/path/to/python3]"
      exit 0
      ;;
    *) echo "Unknown argument: $arg" >&2; exit 2 ;;
  esac
done

step() {
  printf '\n==> %s\n' "$1"
}

require_command() {
  if ! command -v "$1" >/dev/null 2>&1; then
    echo "$1 was not found. $2" >&2
    exit 1
  fi
}

step "Checking Python"
require_command "$PYTHON_BIN" "Install Python 3.10+."
"$PYTHON_BIN" - <<'PY'
import sys
raise SystemExit(0 if sys.version_info >= (3, 10) else 1)
PY

step "Installing system packages when apt is available"
if command -v apt-get >/dev/null 2>&1; then
  if command -v sudo >/dev/null 2>&1; then
    sudo apt-get update
    sudo apt-get install -y python3-venv python3-pip build-essential default-libmysqlclient-dev mariadb-client redis-tools
  else
    echo "sudo is unavailable; skipping apt package installation."
  fi
fi

step "Creating virtual environment"
if [ ! -d ".venv" ]; then
  "$PYTHON_BIN" -m venv .venv
fi
VENV_PY="$ROOT/.venv/bin/python"

step "Installing Python dependencies"
"$VENV_PY" -m pip install --upgrade pip
"$VENV_PY" -m pip install -r requirements.txt

step "Preparing .env"
if [ ! -f ".env" ]; then
  cp .env.example .env
  echo "Created .env from .env.example. Edit DB_PASSWORD before MySQL-backed runs."
fi

if [ "$BOOTSTRAP_DB" -eq 1 ]; then
  step "Bootstrapping MariaDB schema"
  ./scripts/init_database_ubuntu.sh
fi

step "Verifying installation"
VERIFY_ARGS=("scripts/verify_install.py")
if [ "$BOOTSTRAP_DB" -eq 1 ]; then VERIFY_ARGS+=("--require-db"); fi
if [ "$REQUIRE_REDIS" -eq 1 ]; then VERIFY_ARGS+=("--require-redis"); fi
"$VENV_PY" "${VERIFY_ARGS[@]}"

step "Installation complete"
echo "Run UI:      ./scripts/run_app_ubuntu.sh"
echo "Run backend: ./scripts/run_backend_ubuntu.sh --source mysql --max-symbols 25"
