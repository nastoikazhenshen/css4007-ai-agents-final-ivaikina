"""Cross-PR offline integration: actual saved Indonesia CollectorRun snapshots.

The fixtures are owned by PR #1, not copied into core-validation. Run on a
combined checkout (or set CLASSROOM_INDONESIA_FIXTURES to that folder). Never
claim this test executed from PR #2-only checkout if it was skipped.
"""
from __future__ import annotations

import json
import os
import sqlite3
from collections import Counter
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator, FormatChecker

from integration.candidate_store import CandidateInbox
from integration.pipeline import process_run
from integration.collector_validation import validate_run
from integration.collector_to_tender import require_schema
from integration.sheets_projection import project_sheet_row
from contracts.validation.validate_tender import semantic_errors

ROOT = Path(__file__).resolve().parents[1]
DEFAULT = ROOT / "collectors" / "indonesia" / "fixtures"
FIX = Path(os.environ.get("CLASSROOM_INDONESIA_FIXTURES", str(DEFAULT)))
EXPECTED_SOURCES = {"pln_batam", "world_bank", "pln_eproc", "pln_vms", "spse_esdm", "spse_jabarprov"}


def fixture_runs():
    if not (FIX / "collector_runs").is_dir():
        pytest.skip("PR #1 fixtures not available; requires combined checkout")
    return {p.stem: json.loads(p.read_text(encoding="utf-8")) for p in (FIX / "collector_runs").glob("*.json")}


def _candidate_key(run, notice):
    return (run["source_id"], notice.get("source_tender_id") or notice.get("tender_url") or
            f'{notice.get("listing_url")}:{notice.get("title_original")}')


def test_67_candidate_full_pipeline_with_no_loss_and_idempotence(tmp_path):
    runs = fixture_runs()
    assert set(runs) == EXPECTED_SOURCES
    counts = {sid: len(run["tenders"]) for sid, run in runs.items()}
    assert counts["pln_batam"] == 26
    assert counts["world_bank"] == 41
    assert sum(counts.values()) == 67
    inbox = CandidateInbox(tmp_path / "integration.sqlite3")
    rows, seen, decisions = [], set(), Counter()
    raw_by_key = {}
    tenders = []
    for sid in sorted(runs):
        run = runs[sid]
        validate_run(run)
        for original in run["tenders"]:
            raw_by_key[_candidate_key(run, original)] = original
        batch = process_run(run, inbox=inbox)
        for record, op in batch:
            require_schema(record, "tender.v1_1.schema.json")
            assert semantic_errors(record, None) == []
            assert record["record_id"] not in seen
            seen.add(record["record_id"])
            decisions[record["assessment"]["decision"]] += 1
            originals = [t for t in run["tenders"] if (
                t.get("source_tender_id") == record["procurement"]["tender_number"]
                and (t.get("tender_url") == record["source"]["tender_url"]))]
            assert len(originals) == 1, (sid, record["record_id"])
            original = originals[0]
            assert record["project"]["country_code"] == original["country_code"]
            assert record["project"]["title"] == original.get("title_original")
            assert record["source"]["tender_url"] == original.get("tender_url")
            assert record["project"]["buyer_name"] == original.get("buyer_original")
            expected_emails = {c["email"] for c in original.get("contact_hints", []) if c.get("email")}
            actual_emails = {c["email"] for c in record["contacts"] if c.get("email")}
            assert expected_emails <= actual_emails
            assert len(original.get("documents") or []) == len(record["documents"])
            assert {d.get("url") for d in original.get("documents", [])} == {
                d.get("url") for d in record["documents"]}
            assert all(record["assessment"]["commercial_relevance"] != "irrelevant"
                       for _ in [0])
            if op is not None:
                rows.append(op)
            tenders.append(record)
    assert len(tenders) == len(seen) == inbox.count() == 67
    assert decisions["active"] == 0
    assert sum(decisions.values()) == 67
    assert decisions["pending_verification"] > 0
    assert decisions["history"] > 0
    assert len(rows) == 67  # Excluded stays in inbox but not SheetsRow; none here
    assert sum(any(c.get("email") for c in t["contacts"]) for t in tenders) == 31
    assert sum(bool(t["documents"]) for t in tenders) == 26
    assert sum(t["source"]["source_id"] == "world_bank" for t in tenders) == 41
    assert {op["tab"] for op in rows} <= {"Pending Verification", "Tender History"}

    before = inbox.db.execute("SELECT record_id, raw_json, tender_json, updated_at FROM candidate_inbox ORDER BY record_id").fetchall()
    changes_before = inbox.db.total_changes
    for sid in sorted(runs):
        process_run(runs[sid], inbox=inbox)
    after = inbox.db.execute("SELECT record_id, raw_json, tender_json, updated_at FROM candidate_inbox ORDER BY record_id").fetchall()
    assert before == after  # repeated runs cannot erase or modify candidate data
    assert inbox.db.total_changes == changes_before  # no-op upserts do not write
    assert inbox.db.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
    assert inbox.count() == 67
    inbox.close()


def test_document_urls_sha256_and_source_raw_preserved(tmp_path):
    runs = fixture_runs()
    inbox = CandidateInbox(tmp_path / "doc.sqlite3")
    expected = {}
    for run in runs.values():
        for notice in run["tenders"]:
            for d in (notice.get("raw_payload") or {}).get("documents") or []:
                if d.get("sha256"):
                    expected[(run["source_id"], notice.get("source_tender_id"), d.get("source_url"))] = d["sha256"]
        process_run(run, inbox=inbox)
    assert len(expected) == 26
    observed = {}
    for raw_json, source_id in inbox.db.execute("SELECT raw_json, source_id FROM candidate_inbox"):
        notice = json.loads(raw_json)
        for d in (notice.get("raw_payload") or {}).get("documents") or []:
            if d.get("sha256"):
                observed[(source_id, notice.get("source_tender_id"), d.get("source_url"))] = d["sha256"]
    assert observed == expected
    inbox.close()


def test_all_67_original_fields_dates_statuses_and_links_remain_in_inbox(tmp_path):
    """Losslessness applies to the raw inbox, not to the Sheets projection."""
    runs = fixture_runs()
    inbox = CandidateInbox(tmp_path / "raw_provenance.sqlite3")
    for run in runs.values():
        process_run(run, inbox=inbox)
    n = 0
    for run in runs.values():
        for notice in run["tenders"]:
            identity = (notice.get("source_tender_id") or notice.get("tender_url") or
                        f"{notice.get('listing_url')}:{notice.get('title_original')}")
            import hashlib
            rid = "tender_" + hashlib.sha256(f"{run['source_id']}:{identity}".encode()).hexdigest()[:24]
            row = inbox.db.execute('SELECT raw_json,tender_json FROM candidate_inbox WHERE record_id=?', (rid,)).fetchone()
            assert row, (run["source_id"], identity)
            raw = json.loads(row[0])
            assert raw == notice, rid  # Original registration/bid dates, statuses, URLs and evidence, unmodified.
            doc = json.loads(row[1])
            assert doc["source"]["tender_url"] == notice.get("tender_url")
            assert doc["project"]["title"] == notice.get("title_original")
            assert doc["procurement"]["tender_number"] == notice.get("source_tender_id")
            assert doc["procurement"]["status"] != "open"  # No stale source may promote itself.
            n += 1
    assert n == inbox.count() == 67
    assert inbox.db.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
    inbox.close()


def test_official_award_notice_proves_history_not_raw_closed_flag():
    from copy import deepcopy
    from integration.collector_to_tender import to_tender
    runs = fixture_runs()
    run = runs['world_bank']
    original = next(t for t in run['tenders'] if t['source_tender_id'] == 'OP00417786')
    rec = to_tender(run, original)
    assert rec['procurement']['status'] == 'awarded'
    assert rec['assessment']['decision'] == 'history'
    assert any(e['field_path'] == 'procurement.status' and e['excerpt'].startswith('Contract Award')
               for e in rec['evidence'])
    assert semantic_errors(rec, None) == []
    changed = deepcopy(original)
    changed['raw_payload']['evidence'] = [e for e in changed['raw_payload']['evidence']
                                          if ' / status' not in (e.get('locator') or '')]
    still_closed_raw = to_tender(run, changed)
    assert changed['raw_status'] == 'closed'
    assert still_closed_raw['procurement']['status'] == 'unknown'
    assert still_closed_raw['assessment']['decision'] == 'pending_verification'
    spoofed = deepcopy(original)
    status_ev = next(e for e in spoofed['raw_payload']['evidence'] if ' / status' in e['locator'])
    status_ev['locator'] = '$.procnotices[id=OP00000000] / status'  # another notice ID
    assert to_tender(run, spoofed)['procurement']['status'] == 'unknown'


def test_all_discrepancies_audited_as_independent_route_changes():
    """A net change of 18 is NOT 18 disputes: it hides 14 + 32 opposing moves."""
    from copy import deepcopy
    from datetime import datetime, timezone
    from integration.collector_to_tender import to_tender, classify_record
    FIXED = datetime(2026,11,22,0,0,tzinfo=timezone.utc)
    runs = fixture_runs()
    original = { (x['source_id'],x['source_tender_id']):x for x in
                 json.loads((FIX / 'stored_tenders.json').read_text(encoding='utf-8')) }
    source, baseline, corrected = Counter(),Counter(),Counter()
    groups = Counter()
    observed = 0
    for run in runs.values():
        for notice in run['tenders']:
            observed += 1
            key = (run['source_id'],notice['source_tender_id'])
            old = original[key]
            source_route = ('history' if old['processing_status'] == 'archived'
                            else 'pending_verification')
            now_record = to_tender(run,notice,now=FIXED)
            assert semantic_errors(now_record,None,now=FIXED)==[]
            # Exact pre-award-mapping business route: official award evidence wasn't yet parsed.
            previous = deepcopy(now_record)
            previous['procurement']['status']='unknown'
            previous['evidence']=[e for e in previous['evidence'] if e['field_path']!='procurement.status']
            base_route = classify_record(previous,now=FIXED)[0]
            final_route = now_record['assessment']['decision']
            source[source_route]+=1
            baseline[base_route]+=1
            corrected[final_route]+=1
            if source_route != base_route:
                groups['old_disagreements']+=1
                groups[f'{source_route}_to_{base_route}']+=1
            if source_route != final_route:
                groups['remaining_disagreements']+=1
            if now_record['procurement']['status']=='awarded':
                groups['official_awards']+=1
                assert source_route == 'history'
                assert final_route == 'history'
            assert final_route != 'active'
    assert observed == 67
    assert source == Counter(history=36,pending_verification=31)
    assert baseline == Counter(history=18,pending_verification=49)
    assert corrected == Counter(history=37,pending_verification=30)
    assert groups['old_disagreements'] == 46
    assert groups['pending_verification_to_history'] == 14
    assert groups['history_to_pending_verification'] == 32
    assert groups['official_awards'] == 19
    assert groups['remaining_disagreements'] == 27
