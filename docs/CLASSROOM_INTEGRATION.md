# Evidence-Verified Tender Research — Classroom Integration

This repository is an **independent educational project** for public procurement research. All example opportunities and inputs are from publicly accessible sources or explicitly labeled synthetic tests. No employer-specific information or confidential operating material is required.

## Architecture and boundaries

1. **Collectors:** Country-specific connectors for ID, TH, TR, US, MX, BR, AR and PE acquire public `CollectorRun` records. Planning proposals are held separately.
2. **Canonical validation:** `integration/collector_validation.py`, `integration/collector_to_tender.py` and versioned schemas normalize source metadata. `integration/official_uri.py` fixes a *known, narrowly permitted* official-site URI encoding issue while retaining original captured revisions.
3. **Persistent state:** `integration/unified_registry.py` stores raw observations, canonical tender cards, planned projects, evidence revisions and reviewed suggestions in SQLite without destructive rewriting.
4. **Read-only AI research:** `agent/orchestrator.py` dispatches seven bounded tools. Both the existing OpenRouter prototype and the separate classroom OpenAI Platform adapter remain available. The model does **not** decide Active/History routing.
5. **Verified AI enrichment:** `integration/evidence_enrichment.py` compares proposed contacts and exact bid deadlines to source-backed observations. Accepted proposals produce a schema-valid effective record, while the original record remains immutable. Missing evidence and unresolved dates remain unverified.
6. **Independent acceptance:** `scripts/final_acceptance.py` checks database integrity, source retention, provenance, candidate coverage and fact-review consistency. This is an offline acceptance gate, not proof of open opportunities.

## Run the tests

From the repository root with Python 3.12:

```bash
python -m pip install -r collectors/requirements.txt
python -m pytest -q tests/test_commercial_fundamentals.py tests/test_unified_registry.py \
  tests/test_verified_fact_review.py tests/test_official_uri_repair.py \
  tests/test_indonesia_joint.py tests/test_indonesia_live_quality.py
python -m pytest -q tests/test_openai_api.py tests/test_week13_workflow.py
```

The Indonesian archival CollectorRun fixtures are stored in `collectors/indonesia/fixtures/collector_runs/`. These historical inputs are **not** claims of currently open tenders. Tests using synthetic future dates are purely controlled scenarios.

## Demonstrate central collection-to-report flow

```bash
python scripts/tenderscout_sync.py ingest \
  --db var/classroom/unified_registry.sqlite3 \
  --run-dir collectors/indonesia/fixtures/collector_runs \
  --output var/classroom/report
python scripts/final_acceptance.py --help
```

The offline ingestion above should not require API credentials. When running the acceptance check, choose its arguments from `--help`; do not assert a passing report without inspecting its output.

## Verified Week 14 LLM tool-call demonstration

See the **successful GitHub Actions run #6**:

https://github.com/nastoikazhenshen/css4007-ai-agents-final-ivaikina/actions/runs/47590722336

This is a real, credential-backed, bounded tool-call workflow on an archival public reference. The agent's final answer is not automatically converted into verified tender facts. All private credentials remain in GitHub Actions secrets and are never included in repository artifacts.

## Exclusions by design

Do not import organization-specific briefings, private operational logs, proprietary analytics, secrets, production schedules or historical handoff transcripts. Public-source testing samples, versioned source schemas and code are retained, but a complete mirror of a separate operational repository is **not** a goal. Likewise, known past deadlines and planning notices must never be automatically promoted to Active.
