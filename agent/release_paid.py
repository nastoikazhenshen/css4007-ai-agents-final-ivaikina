"""Persistent audit and reservation limits for explicitly authorized local AI."""
import json
import sqlite3
from pathlib import Path
from .openai_provider import Budget, OpenAIProvider, MODEL

LOCAL_LIMIT = '5.00'
TENDER_LIMIT = '0.05'
DOCUMENT_TRANSLATION_LIMIT = '0.10'

class ReleasePaidProvider(OpenAIProvider):
    """Same existing conservative reservation guard, with durable per-request audit."""
    def __init__(self, budget_path, *, authorize_paid=False, limit=LOCAL_LIMIT, record_id=None, record_limit=None, **kwargs):
        if not authorize_paid:
            raise ValueError("explicit_paid_authorization_required")
        budget = Budget(budget_path, limit=limit, record_id=record_id, record_limit=record_limit)
        super().__init__(budget, enabled=True, **kwargs)
        with budget.lock, budget.db:
            budget.db.execute("""CREATE TABLE IF NOT EXISTS release_paid_audit
                (id INTEGER PRIMARY KEY, payload TEXT NOT NULL)""")

    def complete(self, *args, **kwargs):
        before = len(self.ledger)
        try:
            return super().complete(*args, **kwargs)
        finally:
            # A failed billable request still consumes its reservation. A crash
            # between reservation and audit is visible as an unmatched reservation.
            with self.budget.lock, self.budget.db:
                for entry in self.ledger[before:]:
                    self.budget.db.execute("INSERT INTO release_paid_audit(payload) VALUES (?)",
                                           (json.dumps(entry, allow_nan=False),))


def paid_snapshot(path, *, limit=LOCAL_LIMIT, record_id=None):
    report = {"model": MODEL, "limit_usd": float(limit), "per_tender_limit_usd": float(TENDER_LIMIT),
              "document_translation_limit_usd": float(DOCUMENT_TRANSLATION_LIMIT),
              "tender_reserved_usd": 0.0, "status": "not_started",
              "reserved_usd": 0.0, "estimated_standard_usd": 0.0,
              "paid_request_reservations": 0, "audited_requests": 0,
              "unmatched_reservations": 0, "all_usage_measured": False,
              "remaining_reserved_budget_usd": float(limit), "stop_reason": None,
              "invoice_verified": False, "ledger": []}
    path = Path(path)
    if not path.is_file():
        return report
    with sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True) as db:
        count, micros = db.execute("SELECT COUNT(*), COALESCE(SUM(micros),0) FROM paid_reservations").fetchone()
        stop = db.execute("SELECT reason FROM paid_budget_stop LIMIT 1").fetchone()
        audit = [json.loads(row[0]) for row in db.execute("SELECT payload FROM release_paid_audit ORDER BY id")] if db.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='release_paid_audit'").fetchone() else []
        if record_id and any(row[1]=='record_id' for row in db.execute('PRAGMA table_info(paid_reservations)')):
            report['tender_reserved_usd']=db.execute('SELECT COALESCE(SUM(micros),0) FROM paid_reservations WHERE record_id=?',(record_id,)).fetchone()[0]/1_000_000
    report.update(status="halted" if stop else "recorded", stop_reason=stop[0] if stop else None,
        reserved_usd=micros/1_000_000, remaining_reserved_budget_usd=max(0,float(limit)-micros/1_000_000),
        paid_request_reservations=count, audited_requests=len(audit),
        unmatched_reservations=count-len(audit), estimated_standard_usd=round(sum(x.get("estimated_standard_usd",0) for x in audit), 9),
        all_usage_measured=count==len(audit) and count>0 and all("estimated_standard_usd" in x for x in audit),
        ledger=audit)
    return report


def safe_model_trace(entry):
    """Record actual native calls and independent verifier outcomes, not raw prompts."""
    agent = entry.get("agent") or {}
    review = entry.get("review") or {}
    return {"record_id": entry.get("record_id"), "country": entry.get("country"),
        "error_type": entry.get("error_type"), "requested_model": agent.get("requested_model"),
        "status": agent.get("status"), "result_state": agent.get("result_state"),
        "native_tool_calls": agent.get("native_tool_calls",0),
        "executed_tool_calls": agent.get("executed_tool_calls",0),
        "unexecuted_native_calls": agent.get("unexecuted_native_calls",0),
        "tools": [{k:t.get(k) for k in ("name","status","actual_model_tool_call","error_code")}
                  for t in agent.get("tools",[])],
        "attempts": [{k:t.get(k) for k in ("name","status","executed")}
                     for t in agent.get("tool_attempts",[])],
        "calls": [{k:c.get(k) for k in ("model","usage","elapsed_seconds","cost_reported_usd",
                                      "finish_reason","native_tool_call_count")} for c in agent.get("calls",[])],
        "evidence_count": len(agent.get("research_evidence",[])),
        "graph_trace": (agent.get("graph") or {}).get("trace", []),
        "verified_facts_accepted": review.get("accepted",0),
        "verified_facts_rejected": len(review.get("rejected",[])),
        "review_hash": review.get("review_hash")}
