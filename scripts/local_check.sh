#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."
PYTHON="${PYTHON:-.venv/bin/python}"
"$PYTHON" -c 'import sys; assert sys.version_info[:2] == (3,12), "Python 3.12 required"'
# Never load .env for deterministic checks. Remove inherited credentials.
unset OPENAI_API_KEY OPENROUTER_API_KEY SAM_API_KEY SAM_GOV_API_KEY GOOGLE_APPLICATION_CREDENTIALS GOOGLE_SHEETS_SPREADSHEET_ID
export PYTHONNOUSERSITE=1
export LANGSMITH_TRACING=false LANGCHAIN_TRACING_V2=false
unset LANGSMITH_API_KEY LANGCHAIN_API_KEY
npm test
REQUIRED_WEEK=17 npm run validate
mkdir -p var
work="$(mktemp -d "$PWD/var/local-check.XXXXXX")"
echo "HEAD: $(git rev-parse HEAD)"
echo "Reports: $work"
"$PYTHON" -m compileall -q agent collectors contracts integration scripts tests
"$PYTHON" -m pytest -q --junitxml="$work/pytest.xml"
"$PYTHON" -m unittest discover -s collectors/indonesia -v
"$PYTHON" scripts/tenderscout_sync.py ingest --db "$work/registry.sqlite3" --run-dir collectors/indonesia/fixtures/collector_runs --output "$work/reports"
"$PYTHON" -m scripts.final_acceptance --db "$work/registry.sqlite3" --output "$work/reports/final_acceptance.json" --min-canonical 67
"$PYTHON" - "$work/registry.sqlite3" <<'PY'
import sqlite3, sys
with sqlite3.connect(sys.argv[1]) as db:
    assert db.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
    assert db.execute("SELECT count(*) FROM candidate_inbox").fetchone()[0] == 67
print("SQLite integrity OK; 67 saved candidates.")
PY
"$PYTHON" -m scripts.academic_demo --output "$work/academic_demo.json"
(cd frontend && npm run build && npm test)
echo "Local deterministic checks passed: $work"
