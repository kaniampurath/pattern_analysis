#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"
PORT="${1:-8501}"
if [ ! -x ".venv/bin/python" ]; then
  echo "Virtual environment missing. Run ./install_ubuntu.sh first." >&2
  exit 1
fi
.venv/bin/python -m streamlit run testv4.py --server.port "$PORT" --server.headless true
