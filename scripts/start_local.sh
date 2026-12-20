#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
umask 077
command -v npm >/dev/null && node -e 'process.exit(Number(process.versions.node.split(".")[0])>=22?0:1)' || { echo "Node.js 22+ required: brew install node" >&2; exit 1; }

uses_python_312() {
  [[ -x "$1/bin/python" ]] &&
    "$1/bin/python" -c 'import sys; sys.exit(sys.version_info[:2] != (3, 12))'
}

venv_dir=.venv
if [[ -n "${VIRTUAL_ENV:-}" ]] && uses_python_312 "$VIRTUAL_ENV"; then
  venv_dir="$VIRTUAL_ENV"
else
  if [[ ! -x "$venv_dir/bin/python" ]]; then
    command -v python3.12 >/dev/null || { echo "Python 3.12 required: brew install python@3.12" >&2; exit 1; }
    python3.12 -m venv "$venv_dir"
  fi
  uses_python_312 "$venv_dir" || {
    echo "The project .venv uses a different Python version. Activate a Python 3.12 environment and run this script again." >&2
    exit 1
  }
fi

PY="$venv_dir/bin/python"
echo "Python environment: $venv_dir"
if [[ ! -f "$venv_dir/.tenderscout-installed" ]] || [[ "${1:-}" == "--setup" ]] || ! "$PY" -c 'import python_multipart' >/dev/null 2>&1; then
  "$PY" -m pip install -r collectors/requirements.txt
  "$PY" -m playwright install chromium
  touch "$venv_dir/.tenderscout-installed"
fi
if [[ ! -d frontend/node_modules ]] || [[ "${1:-}" == "--setup" ]]; then
  (cd frontend && npm install --no-audit --no-fund)
fi
(cd frontend && npm run build)
"$PY" -m scripts.local_preflight --init
echo "Open http://127.0.0.1:8000 — stop with Ctrl+C"
exec "$PY" -m scripts.serve_local
