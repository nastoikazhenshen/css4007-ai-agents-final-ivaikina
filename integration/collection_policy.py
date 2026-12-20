"""Deterministic, quota-aware discovery policy. No LLM and no hidden paid calls."""
from datetime import datetime, timezone
import json
from pathlib import Path

COUNTRIES = ("ID", "TH", "TR", "US", "MX", "BR", "AR", "PE")
AUTO = {"countries": COUNTRIES, "max_pages": 15, "priority_max_pages": 20,
        "lookback_days": 60, "timeout_seconds": 240, "document_limit": 2,
        "item_limit": 4, "include_plans": True, "sam_scope_count": 3,
        "sam_max_pages": 1, "pncp_forward_days": 90}


def automatic_profile(country=None, lookback_days=None):
    """The same bounded defaults for full and country-specific collection."""
    profile = {**AUTO, "countries": (country,) if country else COUNTRIES}
    if country and lookback_days is not None:
        profile["lookback_days"] = lookback_days
    return profile


def write_json(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    temp = path.with_suffix(".tmp")
    temp.write_text(json.dumps(value, ensure_ascii=False, indent=2)+"\n", encoding="utf-8")
    temp.replace(path)


def reserve_sam_batch(capture_root, *, key_available, today=None):
    """At most one automatic batch per UTC day. No retries on unknown outcomes.

    Manual and external usage is not visible to this ledger; the API itself still
    enforces its quota. A partial scoped scan is not exhaustive coverage.
    """
    from collectors.usa.sam import profile_scopes
    total = len(profile_scopes("expanded"))
    day = today or datetime.now(timezone.utc).date().isoformat()
    path = Path(capture_root)/"US"/"automatic_sam_cursor.json"
    if not key_available:
        return {"allowed":False,"reason":"sam_key_missing"}
    try:
        state = json.loads(path.read_text()) if path.exists() else {}
        cursor = state.get("next_scope", 0)
        if type(cursor) is not int or not 0 <= cursor < total:
            raise ValueError("invalid_cursor")
        if state.get("last_attempt_day") == day:
            return {"allowed":False,"reason":"automatic_sam_batch_already_attempted_today"}
        count = min(AUTO["sam_scope_count"],total-cursor)
        # Record the attempt BEFORE networking; an interrupted process must not
        # repeat the same automatic batch on restart.
        write_json(path,{"last_attempt_day":day,"next_scope":cursor,
                         "attempted_start":cursor,"attempted_count":count})
        return {"allowed":True,"start":cursor,"count":count,"total":total}
    except (ValueError, OSError, TypeError, AttributeError):
        return {"allowed":False,"reason":"sam_cursor_unavailable"}


def finish_sam_batch(capture_root, batch, report):
    """Advance only after all selected partitions were attempted without errors."""
    if not batch.get("allowed") or not isinstance(report,dict):
        return False
    meta=report.get("sam_search") or {}
    if (report.get("source_id")!="us_sam" or report.get("errors") or
        meta.get("profile_scope_start")!=batch["start"] or
        meta.get("scopes_attempted")!=batch["count"]):
        return False
    path=Path(capture_root)/"US"/"automatic_sam_cursor.json"
    try:
        state=json.loads(path.read_text())
        if state.get("attempted_start")!=batch["start"] or state.get("attempted_count")!=batch["count"]:
            return False
        state["next_scope"]=(batch["start"]+batch["count"])%batch["total"]
        write_json(path,state)
        return True
    except (OSError,ValueError,TypeError,AttributeError):
        return False
