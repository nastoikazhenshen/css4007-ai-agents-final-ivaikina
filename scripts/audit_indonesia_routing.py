#!/usr/bin/env python3
"""Per-candidate evidence audit for PR #1 Indonesia vs central v1.1 routing.

No network requests, no changes to country collectors. Uses exact persisted
CollectorRuns and stored_tenders.json from PR #1. Writes 46 original mismatches;
corrected decisions may still intentionally disagree with provisional collector
routes. Deterministic 'as of' time is pinned for reproducibility.
"""
from __future__ import annotations
import argparse
import csv
import json
from collections import Counter
from copy import deepcopy
from datetime import datetime, timezone
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from integration.collector_to_tender import classify_record, to_tender, confirmed_official_award
from contracts.validation.validate_tender import semantic_errors

REFERENCE = datetime(2026, 11, 22, 0, 0, tzinfo=timezone.utc)
HEADERS = [
    "source_id", "source_tender_id", "title", "collector_route", "central_before",
    "central_after", "source_raw_status", "entry_status", "source_procurement_status",
    "final_official_status", "published_original", "registration_deadline_at_utc",
    "bid_deadline_at_utc", "deadline_at_utc", "deadline_basis",
    "evidence_type", "evidence_locator", "evidence_excerpt", "evidence_url",
    "tender_url", "decision_reason"
]

def inspect(fixtures: Path, *, now=REFERENCE):
    runs_dir = fixtures / "collector_runs"
    runs = [json.loads(p.read_text(encoding="utf-8")) for p in sorted(runs_dir.glob("*.json"))]
    stored = json.loads((fixtures / "stored_tenders.json").read_text(encoding="utf-8"))
    index = {(s["source_id"], s["source_tender_id"]): s for s in stored}
    assert len(index) == 67, f"expected 67 unique source records, got {len(index)}"
    all_rows = []
    source_counts, baseline_counts, final_counts = Counter(), Counter(), Counter()
    categories = Counter()
    seen = set()
    for run in runs:
        for t in run["tenders"]:
            key = (run["source_id"], t["source_tender_id"])
            assert key in index and key not in seen, key
            seen.add(key)
            raw = t.get("raw_payload") or {}
            source_original = index[key]
            # If the fixture ever changes, the source status cannot silently diverge.
            assert source_original["processing_status"] == raw.get("processing_status"), key
            assert source_original["registration_deadline_at_utc"] == raw.get("registration_deadline_at_utc"), key
            assert source_original["bid_deadline_at_utc"] == raw.get("bid_deadline_at_utc"), key
            assert source_original["entry_status"] == raw.get("entry_status"), key
            assert source_original["procurement_status"] == raw.get("procurement_status"), key
            assert source_original["tender_url"] == t.get("tender_url"), key
            collector = "History" if source_original["processing_status"] == "archived" else "Pending Verification"
            doc = to_tender(run, t, now=now)
            assert semantic_errors(doc, None, now=now) == [], key
            prev = deepcopy(doc)
            prev["procurement"]["status"] = "unknown"
            prev["evidence"] = [e for e in prev["evidence"] if e["field_path"] != "procurement.status"]
            old_decision = classify_record(prev, now=now)[0]
            new_decision = doc["assessment"]["decision"]
            baseline = "History" if old_decision == "history" else "Pending Verification"
            central = "History" if new_decision == "history" else "Pending Verification"
            assert new_decision in {"history", "pending_verification"}, key
            source_counts[collector] += 1
            baseline_counts[baseline] += 1
            final_counts[central] += 1
            if collector == baseline:
                continue
            award = confirmed_official_award(run, t)
            evidence_type = ""
            evidence = None
            if collector == "Pending Verification" and baseline == "History":
                evidence_type = "expired_bid_with_official_PDF_evidence"
                evidence = next((e for e in raw.get("evidence", [])
                                 if "penawaran" in (e.get("locator") or "").lower()
                                 and e.get("source_url") and e.get("original_excerpt")), None)
                assert evidence and raw.get("bid_deadline_at_utc"), key
                categories[evidence_type] += 1
                reason = "Официальный PDF содержит срок подачи предложений; он истёк. История подтверждена без выдумывания статуса closed."
            elif award:
                evidence_type = "official_world_bank_contract_award"
                evidence = award
                categories[evidence_type] += 1
                assert doc["procurement"]["status"] == "awarded"
                reason = "World Bank API официально указывает тип уведомления Contract Award; исправлено отображение в awarded."
            elif run["source_id"] == "pln_batam":
                evidence_type = "registration_only_no_bid_deadline"
                evidence = next((e for e in raw.get("evidence", []) if "pendaftaran" in (e.get("locator") or "").lower()), None)
                categories[evidence_type] += 1
                assert raw.get("registration_deadline_at_utc") and not raw.get("bid_deadline_at_utc")
                reason = "Истекла регистрация, но не подтверждён окончательный срок подачи или официальный статус закупки. Pending."
            else:
                evidence_type = "non_award_notice_without_verified_deadline"
                evidence = next((e for e in raw.get("evidence", []) if " / status" in (e.get("locator") or "")), None)
                categories[evidence_type] += 1
                assert run["source_id"] == "world_bank" and not award
                reason = "Тип REOI/Invitation for Bids не равен закрытию или присуждению; в контракте отсутствует проверенный дедлайн. Pending."
            assert evidence is not None, key
            all_rows.append({
                "source_id": run["source_id"], "source_tender_id": t["source_tender_id"], "title": t.get("title_original") or "",
                "collector_route": collector, "central_before": baseline, "central_after": central,
                "source_raw_status": t.get("raw_status"), "entry_status": raw.get("entry_status"),
                "source_procurement_status": raw.get("procurement_status"),
                "final_official_status": doc["procurement"]["status"],
                "published_original": raw.get("published_at_original"),
                "registration_deadline_at_utc": raw.get("registration_deadline_at_utc"),
                "bid_deadline_at_utc": raw.get("bid_deadline_at_utc"),
                "deadline_at_utc": raw.get("deadline_at_utc"), "deadline_basis": raw.get("deadline_basis"),
                "evidence_type": evidence_type, "evidence_locator": evidence.get("locator"),
                "evidence_excerpt": evidence.get("original_excerpt"), "evidence_url": evidence.get("source_url"),
                "tender_url": t.get("tender_url"), "decision_reason": reason,
            })
    assert len(seen) == 67
    assert source_counts == Counter({"History": 36, "Pending Verification": 31}), source_counts
    assert baseline_counts == Counter({"History": 18, "Pending Verification": 49}), baseline_counts
    assert final_counts == Counter({"History": 37, "Pending Verification": 30}), final_counts
    assert len(all_rows) == 46, len(all_rows)
    assert categories == Counter({
        "expired_bid_with_official_PDF_evidence":14,
        "official_world_bank_contract_award":19,
        "registration_only_no_bid_deadline":6,
        "non_award_notice_without_verified_deadline":7,
    }), categories
    return all_rows, dict(source_counts), dict(baseline_counts), dict(final_counts), dict(categories)


def write_report(fixtures: Path, out_dir: Path):
    rows, src, baseline, final, groups = inspect(fixtures)
    out_dir.mkdir(parents=True, exist_ok=True)
    csv_path = out_dir / "INDONESIA_ROUTING_AUDIT_2026-11-22.csv"
    with csv_path.open('w', encoding='utf-8', newline='') as f:
        writer = csv.DictWriter(f, fieldnames=HEADERS)
        writer.writeheader()
        writer.writerows(rows)
    md_path = out_dir / "INDONESIA_ROUTING_AUDIT_2026-11-22.md"
    lines = ["# Indonesia — source / central routing audit (PR #1 × PR #2)",
             "", "As-of: **2026-11-22 00:00 UTC** (offline fixture; no new live crawl).",
             "",
             "- Collector preliminary: **31 Pending / 36 History**.",
             "- Central before official award mapping: **49 Pending / 18 History**.",
             "- Central after evidence-backed award mapping: **30 Pending / 37 History**.",
             "- Initial opposing movements: **14 Pending→History and 32 History→Pending = 46 distinct records**; the net count difference is 18, not 18 disagreements.",
             "- After fix: **27 records** still have intentionally different source/central routes (14 PDF-supported expired bids, 6 PLN registration-only, 7 WB without confirmed deadline).",
             "- No Active promotion. Originals (status, registration/bid dates, tender URLs, contacts, document URLs, SHA-256) remain in `candidate_inbox.raw_json`.",
             "", "## Evidence groups", "",
             "| Evidence / cause | Records | Final route |", "|---|---:|---|",
             "| Expired bid submission date + official PDF quotation | 14 | History |",
             "| Official World Bank `Contract Award` notice | 19 | History |",
             "| PLN registration cutoff only; no bid closure proof | 6 | Pending Verification |",
             "| WB REOI/IFB notice, deadline not independently verified | 7 | Pending Verification |",
             "", "## All 46 records that originally disagreed", "",
             "| Source · tender ID | Collector | Central before | Central after | Evidence and decision reason |",
             "|---|---|---|---|---|"]
    for r in rows:
        evidence = f"{r['evidence_type']}; {r['decision_reason']} Evidence: {r['evidence_locator'] or '—'}"
        evidence = evidence.replace('|', '\\|').replace('\n', ' ')[:280]
        key = f"{r['source_id']} · `{r['source_tender_id']}`"
        lines.append(f"| {key} | {r['collector_route']} | {r['central_before']} | {r['central_after']} | {evidence} |")
    lines += ["", "## Full original fields", "",
              "See accompanying CSV for every title, raw/entry/procurement status, original registration and submission timestamps, the exact evidence excerpt, evidence URL, official tender URL, and per-record reason.",
              "", "**Review**: Only records with verified ended submission or official award are routed History. An expired *registration* alone is insufficient to claim closure. Active requirements are unchanged. The seven WB non-award records remain Pending until an end date is safely parsed and evidenced."]
    md_path.write_text('\n'.join(lines)+'\n', encoding='utf-8')
    return csv_path, md_path, groups


def main():
    p = argparse.ArgumentParser()
    p.add_argument('--fixtures',type=Path,default=Path('collectors/indonesia/fixtures'))
    p.add_argument('--output-dir',type=Path,default=Path('docs'))
    args=p.parse_args()
    csv_file,md_file,groups=write_report(args.fixtures,args.output_dir)
    print(json.dumps({"total_candidates":67,"original_disagreements":46,"remaining_disagreements":27,"groups":groups,"csv":str(csv_file),"md":str(md_file)},ensure_ascii=False,indent=2))
if __name__ == '__main__': main()
