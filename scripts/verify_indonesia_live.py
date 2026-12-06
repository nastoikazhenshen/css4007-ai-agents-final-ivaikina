#!/usr/bin/env python3
"""Bounded live Indonesian collection -> central validated candidate inbox.

This is an acceptance test, not an autonomous deployment. Public endpoints only:
SPSE automated crawling stays disabled; no browser, authorization bypass or LLM.
Outputs a report even when a permitted public source fails.
"""
from __future__ import annotations

import argparse
import json
import sqlite3
import subprocess
import sys
from collections import Counter
import csv
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from integration.collector_validation import validate_run
from integration.pipeline import process_run
from integration.candidate_store import CandidateInbox
from contracts.validation.validate_tender import semantic_errors
from integration.live_quality import audit_candidate, empty_source_quality, rollup

EXPECTED = {"pln_batam", "world_bank", "pln_eproc", "pln_vms", "spse_esdm", "spse_jabarprov"}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--bank-pages", type=int, default=3, choices=range(1, 16))
    args = parser.parse_args()
    dest = args.output_dir.resolve()
    dest.mkdir(parents=True, exist_ok=True)
    source_dir = ROOT / "collectors" / "indonesia"
    raw_dir = dest / "raw"
    state_dir = dest / "collector_state"
    started_at = datetime.now(timezone.utc).isoformat()
    # Run the existing collector unmodified, with SPSE unauthorized collection disabled.
    cmd = [sys.executable, "indonesia.py", "--output", str(raw_dir),
           "--state-dir", str(state_dir), "--bank-pages", str(args.bank_pages)]
    proc = subprocess.run(cmd, cwd=source_dir, text=True, capture_output=True,
                          timeout=660, check=False)
    (dest / "collector_stdout.log").write_text(proc.stdout, encoding="utf-8")
    (dest / "collector_stderr.log").write_text(proc.stderr, encoding="utf-8")

    runs_dir = raw_dir / "collector_runs"
    saved = sorted(runs_dir.glob("*.json")) if runs_dir.is_dir() else []
    statuses = {}
    reasons = {}
    counts = Counter()
    errors = []
    candidate_ids = []
    candidate_quality = []
    source_quality = {name: empty_source_quality(name) for name in sorted(EXPECTED)}
    inbox = CandidateInbox(dest / "candidate_inbox.sqlite3")
    for file in saved:
        try:
            run = json.loads(file.read_text(encoding="utf-8"))
            validate_run(run)
            statuses[run["source_id"]] = run["run_status"]
            reasons[run["source_id"]] = run.get("coverage", {}).get("reason")
            pairs = process_run(run, inbox=inbox)
            quality = [audit_candidate(run, notice, tender, inbox, file_root=raw_dir)
                       for notice, (tender, operation) in zip(run['tenders'], pairs, strict=True)]
            candidate_quality.extend(quality)
            source_quality[run['source_id']] = {
                "source_id": run['source_id'],
                "run_status": run['run_status'],
                "coverage_verified_complete": run['coverage']['verified_complete'],
                "coverage_reason": run['coverage']['reason'],
                "records_seen": run['metrics']['records_seen'],
                "records_emitted": len(run['tenders']),
                "collector_errors": len(run['errors']),
                "quality": rollup(quality),
            }
            counts['collector_runs_valid'] += 1
            counts['notices_collected'] += len(run['tenders'])
            counts['tender_records_validated'] += len(pairs)
            for tender, operation in pairs:
                assert semantic_errors(tender, None) == []
                counts[tender['assessment']['decision']] += 1
                counts['sheets_projections'] += int(operation is not None)
                candidate_ids.append(tender['record_id'])
        except Exception as exc:
            errors.append(f"{file.name}: {type(exc).__name__}: {exc}")

    assert len(candidate_ids) == len(set(candidate_ids)), "Duplicate cross-source candidate IDs"
    assert inbox.count() == len(candidate_ids), "Loss/dedup mismatch"
    counts['sqlite_records'] = inbox.count()
    quality_totals = rollup(candidate_quality)
    # Lossless raw persistence and key normalized fields are hard requirements;
    # sparse or weakly evidenced candidates remain Pending instead of being lost.
    for row in candidate_quality:
        if not (row['sqlite_raw_preserved'] and row['sqlite_tender_preserved']
                and row['normalized_fields_preserved'] and row['country_preserved']):
            errors.append(f"{row['record_id']}: candidate provenance/fields lost")
        if row['no_contacts'] and row['route'] == 'active':
            errors.append(f"{row['record_id']}: missing contacts promoted to Active")
        if row['documents'].get('saved_files_hash_mismatch') or row['documents'].get('downloaded_but_local_file_missing'):
            errors.append(f"{row['record_id']}: local PDF missing or SHA256 invalid")
    if len(candidate_quality) != len(candidate_ids):
        errors.append('candidate quality audit did not cover every converted tender')
    integrity = inbox.db.execute("PRAGMA integrity_check").fetchone()[0]
    assert integrity == 'ok'
    changes_before = inbox.db.total_changes
    for file in saved:
        run = json.loads(file.read_text(encoding='utf-8'))
        if run['source_id'] in statuses:
            process_run(run, inbox=inbox)
    assert inbox.db.total_changes == changes_before, "Second identical processing mutated DB"
    assert inbox.count() == len(candidate_ids)
    assert not counts['active'], "Collector-only result must not claim verified Active tender"
    inbox.close()

    report = {
        "check": "indonesia_permitted_live_acceptance",
        "started_at_utc": started_at,
        "finished_at_utc": datetime.now(timezone.utc).isoformat(),
        "collector_exit_code": proc.returncode,
        "bank_pages_requested": args.bank_pages,
        "source_run_statuses": statuses,
        "source_coverage_reasons": reasons,
        "counts": dict(counts),
        "source_quality": source_quality,
        "quality_totals": quality_totals,
        "candidate_quality": candidate_quality,
        "quality_definitions": {
            "verified_procurement_email": "Official evidence URL + matched email + explicitly tender-specific official API contact field or procurement/registration context in official notice. Not mailbox deliverability.",
            "official_direct_url_structural": "HTTPS, approved source host and a source-specific notice path; network accessibility is not guaranteed.",
            "raw_sqlite_preserved": "Original CollectorRun notice (including raw_payload dates, statuses, URL, evidence and document SHA256) is exactly retained as JSON in SQLite.",
            "saved_files_sha256_verified": "Only local files inside this run output with matching SHA256; download metadata alone does not count as saved bytes.",
        },
        "sqlite_integrity_check": integrity,
        "duplicate_candidate_ids": len(candidate_ids) - len(set(candidate_ids)),
        "repeated_processing_changed_rows": 0,
        "pipeline_errors": errors,
        "notes": [
            "Live run from public endpoints; current availability and coverage can differ from offline snapshot.",
            "SPSE automated crawling disabled pending written authorization.",
            "Google Sheets is NOT written; SheetsRow projections generated locally only.",
            "Active is never promoted from collector-only metadata.",
            "Source-specific partial/failed run is not evidence that source has no tenders.",
        ],
    }
    with (dest / "candidate_quality.csv").open('w', newline='', encoding='utf-8') as handle:
        keys = ["record_id", "source_tender_id", "country_code", "title", "tender_url", "route",
                "title_present", "country_preserved", "official_direct_url_structural",
                "has_email", "has_contact_name", "has_named_person", "has_phone",
                "no_contacts", "has_verified_procurement_email", "has_unverified_email",
                "sqlite_raw_preserved", "sqlite_tender_preserved", "normalized_fields_preserved",
                "quality_warnings"]
        writer = csv.DictWriter(handle, fieldnames=keys)
        writer.writeheader()
        for row in candidate_quality:
            writer.writerow({key: "; ".join(row[key]) if key == 'quality_warnings'
                             else row.get(key) for key in keys})
    (dest / "live_acceptance.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    # The per-notice contact evidence stays in JSON/CSV CI artifacts. Print
    # a concise six-source summary rather than logging every public email.
    print(json.dumps({k: report[k] for k in (
        'check', 'started_at_utc', 'finished_at_utc', 'source_run_statuses',
        'counts', 'source_quality', 'quality_totals', 'pipeline_errors')},
        ensure_ascii=False, indent=2), flush=True)
    if proc.returncode != 0 or errors or set(statuses) != EXPECTED:
        return 1
    # At least one actual notice is required to prove live end-to-end conversion.
    if not counts['notices_collected']:
        return 2
    return 0

if __name__ == '__main__':
    raise SystemExit(main())
