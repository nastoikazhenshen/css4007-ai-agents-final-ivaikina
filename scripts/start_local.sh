#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
umask 077
command -v python3.12 >/dev/null || { echo "Python 3.12 required: brew install python@3.12" >&2; exit 1; }
command -v npm >/dev/null && node -e 'process.exit(Number(process.versions.node.split(".")[0])>=22?0:1)' || { echo "Node.js 22+ required: brew install node" >&2; exit 1; }
[[ -x .venv/bin/python ]] || python3.12 -m venv .venv
PY=.venv/bin/python
"$PY" -c 'import sys; assert sys.version_info[:2]==(3,12), "Use a Python 3.12 .venv"'
if [[ ! -f .venv/.tenderscout-installed ]] || [[ "${1:-}" == "--setup" ]]; then
  "$PY" -m pip install -r collectors/requirements.txt
  "$PY" -m playwright install chromium
  touch .venv/.tenderscout-installed
fi
if [[ ! -d frontend/node_modules ]] || [[ "${1:-}" == "--setup" ]]; then
  (cd frontend && npm install --no-audit --no-fund)
fi
(cd frontend && npm run build)
"$PY" -m scripts.local_preflight --init
echo "Open http://127.0.0.1:8000 — stop with Ctrl+C"
exec "$PY" -m scripts.serve_local
