#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"
if [ ! -x ".venv/bin/python" ]; then
  echo "Virtual environment missing. Run ./install_ubuntu.sh first." >&2
  exit 1
fi
.venv/bin/python run_backend_backtest.py "$@"
