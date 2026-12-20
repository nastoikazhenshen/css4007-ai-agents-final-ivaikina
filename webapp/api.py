"""Localhost-only FastAPI facade over the existing TenderScout SQLite registry.

No duplicate datastore, fixture seeding, paid inference, arbitrary shell, or remote
service. Reads preserve the source/AI/temporal distinction in UnifiedRegistry.
"""
from __future__ import annotations

import csv
import io
import json
import os
import re
import sqlite3
import subprocess
import sys
import threading
import time
import uuid
from collections import Counter
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Annotated, Literal

from fastapi import BackgroundTasks, FastAPI, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, Response, StreamingResponse, HTMLResponse
from pydantic import BaseModel, Field
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import UploadFile
from starlette.middleware.trustedhost import TrustedHostMiddleware

from integration.unified_registry import UnifiedRegistry
from agent.card_presentation import cache_rows
from agent.document_workbench import bundle_original, tender_bundle_refs, tender_bundles
from agent.manual_documents import MAX_UPLOAD_FILES
from integration.operator_state import attach_state,update_state

ROOT = Path(__file__).resolve().parents[1]
DB_PATH = Path(os.environ.get("TENDERSCOUT_DB", str(ROOT / "var/tenderscout/unified_registry.sqlite3"))).expanduser().resolve()
CAPTURES = Path(os.environ.get("TENDERSCOUT_CAPTURES", str(ROOT / "var/tenderscout/captures"))).expanduser().resolve()
REPORTS = Path(os.environ.get("TENDERSCOUT_REPORTS", str(ROOT / "var/tenderscout/reports"))).expanduser().resolve()
BACKUPS = Path(os.environ.get("TENDERSCOUT_BACKUPS", str(ROOT / "var/tenderscout/backups"))).expanduser().resolve()
WORKBENCH = Path(os.environ.get("TENDERSCOUT_DOCUMENTS", str(ROOT / "var/tenderscout/document_workbench"))).expanduser().resolve()
JOBS_ROOT = Path(os.environ.get("TENDERSCOUT_UI_JOBS", str(ROOT / "var/tenderscout/ui_jobs"))).expanduser().resolve()
COUNTRIES = {"ID": "Индонезия", "TH": "Таиланд", "TR": "Турция", "US": "США",
             "MX": "Мексика", "BR": "Бразилия", "AR": "Аргентина", "PE": "Перу"}
PAID_BUDGET = DB_PATH.parent / "local_operator_paid.sqlite3"
DIST = ROOT / "frontend/dist"
LOCAL_ORIGINS = {"http://127.0.0.1:5173","http://localhost:5173","http://127.0.0.1:8000","http://localhost:8000"}
PLANS = {"planned_project", "reported_plan", "quarantine_plan"}
LOCK = threading.Lock()
JOBS: dict[str, dict] = {}

app = FastAPI(title="TenderScout AI — Local API", version="1.0.0",
              description="Локальная панель действующей SQLite; не изменяет критерии Active.")
app.add_middleware(TrustedHostMiddleware, allowed_hosts=["localhost", "127.0.0.1", "testserver"])
app.add_middleware(CORSMiddleware,
                   allow_origins=sorted(LOCAL_ORIGINS),
                   allow_credentials=False, allow_methods=["GET", "POST"], allow_headers=["Content-Type"])


@contextmanager
def read_registry():
    if not DB_PATH.is_file():
        yield None
        return
    # Reuse existing inventory / effective routing without UnifiedRegistry.__init__,
    # whose DDL and WAL setting would otherwise write during HTTP GET.
    reg = object.__new__(UnifiedRegistry)
    reg.path = DB_PATH
    reg.db = sqlite3.connect(f"{DB_PATH.as_uri()}?mode=ro", uri=True, timeout=5)
    reg.db.execute("PRAGMA query_only=ON")
    try:
        yield reg
    finally:
        reg.close()


# Cache list projections briefly; DB/WAL updates invalidate the cache.
_INVENTORY_LOCK = threading.Lock()
_INVENTORY_CACHE = None

def _inventory_signature():
    def stat(path):
        try:
            s=path.stat()
            return s.st_ino,s.st_size,s.st_mtime_ns
        except FileNotFoundError:return None
    return str(DB_PATH),stat(DB_PATH),stat(Path(str(DB_PATH)+"-wal"))

def inventory():
    global _INVENTORY_CACHE
    with _INVENTORY_LOCK:
        sig=_inventory_signature()
        now=time.monotonic()
        if _INVENTORY_CACHE and _INVENTORY_CACHE[0]==sig and now-_INVENTORY_CACHE[1]<10:
            return _INVENTORY_CACHE[2]
        with read_registry() as reg:
            rows=reg.inventory() if reg else []
            if reg:
                cache_rows(reg.db,rows)
                attach_state(reg.db,rows)
        _INVENTORY_CACHE=(sig,now,rows) if _inventory_signature()==sig else None
        return rows


def _planned(row: dict) -> bool:
    return row.get("record_type") in PLANS


def _in_active_view(row: dict) -> bool:
    return row.get("record_type") == "tender" and (
        bool(row.get("shortlisted")) or
        "active" in (row.get("central_decision"), row.get("sales_status"), row.get("pipeline_bucket"))
    )


def _safe_url(value):
    from integration.unified_registry import _public_url
    return _public_url(value)


def _project_row(row: dict) -> dict:
    # UI never rebrands a proposed date/contact as verified.
    return {
        **row,
        "is_planned": _planned(row),
        "country_name": COUNTRIES.get(row.get("country"), row.get("country") or "—"),
        "official_url": _safe_url(row.get("official_url")),
        "direct_tender_url": _safe_url(row.get("direct_tender_url")),
    }


def _filtered(rows, country, status, search, voltage, work, date_from, date_to, *, active_view=False):
    output = []
    needle = (search or "").casefold().strip()
    for row in rows:
        if country and row.get("country") != country:
            continue
        if active_view and not _in_active_view(row):
            continue
        if not active_view and status and status not in {row.get("pipeline_bucket"),row.get("central_decision"),row.get("sales_status")}:
            continue
        description = " ".join(str(row.get(k) or "") for k in ("title_original", "description", "buyer", "source_id")) + " " + str((row.get("presentation_ru") or {}).get("title_ru") or "") + " " + str((row.get("presentation_ru") or {}).get("description_ru") or "")
        if needle and needle not in description.casefold():
            continue
        if work and work.casefold() not in description.casefold():
            continue
        if voltage is not None:
            # Filter lexical values only, never assert that a missing spec is 0 kV.
            if not re.search(r"(?<!\d)" + str(voltage) + r"\s*k\s*v\b", description, re.I):
                continue
        date_value = row.get("deadline_display_date") or row.get("bid_deadline")
        if date_from and (not date_value or date_value < date_from):
            continue
        if date_to and (not date_value or date_value > date_to):
            continue
        output.append(_project_row(row))
    return output


def _records(kind, country, status, search, voltage, work, date_from, date_to, page, page_size, *, relevance="profile"):
    rows = [r for r in inventory() if (bool(r.get("shortlisted")) if kind=="shortlist" else
                                      kind == "documents" or _planned(r) == (kind == "plans"))]
    active_view = kind == 'tenders' and status == 'active'
    if kind == 'tenders' and relevance == 'out_of_scope':
        rows = [row for row in rows if row.get('commercial_scope') == 'out_of_scope']
    elif kind == 'tenders' and relevance == 'profile' and status != 'excluded':
        rows = [row for row in rows if row.get('record_type') == 'tender'
                and (row.get('shortlisted') or
                     row.get('commercial_scope') != 'out_of_scope' and row.get('central_decision') != 'excluded')]
    elif kind == "plans" and status != "excluded":
        rows = [row for row in rows if not row.get("commercial_scope_exclusion")]
    rows = _filtered(rows, country, status, search, voltage, work, date_from, date_to, active_view=active_view)
    if kind == "documents":
        rows = [row for row in rows if (row.get("docs_count") or 0) > 0]
    from integration.sales_priority import SALES_RANK
    rows.sort(key=lambda r: (r.get("last_seen") or "", r.get("record_id") or ""), reverse=True)
    rows.sort(key=lambda r: SALES_RANK.get(r.get("sales_status"),8))
    if active_view:
        rows.sort(key=lambda r: not r.get("shortlisted"))
    offset = (page - 1) * page_size
    return {"total": len(rows), "page": page, "page_size": page_size,
            "items": rows[offset:offset + page_size], "as_of": datetime.now(timezone.utc).isoformat()}


def _params(country, status, search, voltage, work, date_from, date_to, page, page_size):
    return country, status, search, voltage, work, date_from, date_to, page, page_size


@app.get("/api/v1/shortlist")
def shortlist(country: str | None = None, status: str | None = None, search: str | None = None,
              voltage: int | None = Query(default=None, ge=1, le=1000), work: str | None = None,
              date_from: str | None = None,date_to: str | None = None,
              page: int = Query(1,ge=1),page_size: int = Query(25,ge=1,le=200)):
    return _records("shortlist",*_params(country,status,search,voltage,work,date_from,date_to,page,page_size))

class OperatorStateRequest(BaseModel):
    is_project: bool=False
    viewed: bool=False
    shortlisted: bool | None=None

@app.post("/api/v1/records/{record_id}/operator-state")
def operator_state(record_id:str,req:OperatorStateRequest,request:Request):
    origin=request.headers.get("origin")
    if origin and origin not in LOCAL_ORIGINS:raise HTTPException(403,"Недопустимый Origin")
    row=_record(record_id,project=req.is_project)["row"]
    if row.get("record_type") not in ("tender","planned_project"):raise HTTPException(422,"Требуется каноническая запись")
    with sqlite3.connect(DB_PATH,timeout=10) as db:
        result=update_state(db,row,viewed=req.viewed,shortlisted=req.shortlisted)
    global _INVENTORY_CACHE
    with _INVENTORY_LOCK:_INVENTORY_CACHE=None
    return result


@app.get("/api/v1/health")
def health():
    return {"status": "ok", "database_exists": DB_PATH.is_file(),
            "database": "ready" if DB_PATH.is_file() else "not_initialized",
            "local_only": True, "paid_llm_enabled": False,
            "keys_configured": {
                "SAM_API_KEY": bool(os.environ.get("SAM_API_KEY") or os.environ.get("SAM_GOV_API_KEY")),
                "OPENAI_API_KEY": bool(os.environ.get("OPENAI_API_KEY")),
                "OPENROUTER_API_KEY": bool(os.environ.get("OPENROUTER_API_KEY"))}}


@app.post("/api/v1/providers/openrouter/check")
def check_openrouter(request: Request):
    origin=request.headers.get('origin')
    if origin and origin not in LOCAL_ORIGINS:
        raise HTTPException(403,"Недопустимый Origin")
    from agent.openrouter_client import check_free_translation
    return check_free_translation()


@app.get("/api/v1/dashboard/summary")
def dashboard():
    rows = inventory()
    tenders = [r for r in rows if not _planned(r)]
    plans = [r for r in rows if _planned(r)]
    buckets = Counter(r.get("pipeline_bucket") or "unknown" for r in tenders)
    countries = {code: {"tenders": sum(r.get("country") == code for r in tenders),
                        "projects": sum(r.get("country") == code for r in plans)} for code in COUNTRIES}
    last = max((r.get("last_seen") or "" for r in rows), default=None)
    with read_registry() as reg:
        runs = reg.db.execute("SELECT COUNT(*) FROM source_runs").fetchone()[0] if reg else 0
    return {"tenders": len(tenders), "planned_projects": len(plans),
            "active": sum(r.get("central_decision") == "active" for r in tenders),
            "active_worklist": sum(_in_active_view(r) for r in tenders),
            "pending": sum(r.get("central_decision") == "pending_verification" for r in tenders),
            "future_deadline_candidates": sum((r.get("pipeline_bucket") or "").startswith("future_bid") for r in tenders),
            "published_opportunities": sum(r.get("sales_status")=="published_opportunity" for r in tenders),
            "planned_relevant": sum(r.get("sales_status")=="planned_relevant" for r in plans),
            "with_verified_contact": sum(bool(r.get("contact_verified")) for r in tenders),
            "buckets": dict(buckets), "countries": countries, "source_runs": runs,
            "last_observed": last,
            "notice": "Исторические записи и неподтверждённые сроки не считаются актуальными тендерами."}


@app.get("/api/v1/tenders")
def tenders(country: str | None = None, status: str | None = None, search: str | None = None,
            voltage: int | None = Query(default=None, ge=1, le=1000), work: str | None = None,
            date_from: str | None = None, date_to: str | None = None,
            relevance: Literal['profile','all','out_of_scope'] = 'profile',
            page: int = Query(1, ge=1), page_size: int = Query(25, ge=1, le=200)):
    return _records("tenders", *_params(country, status, search, voltage, work, date_from, date_to, page, page_size), relevance=relevance)


@app.get("/api/v1/documents")
def document_records(country: str | None = None, status: str | None = None, search: str | None = None,
                     voltage: int | None = Query(default=None, ge=1, le=1000), work: str | None = None,
                     date_from: str | None = None, date_to: str | None = None,
                     page: int = Query(1, ge=1), page_size: int = Query(25, ge=1, le=200)):
    """Paginate cards with known documents after filtering."""
    return _records("documents", *_params(country, status, search, voltage, work, date_from, date_to, page, page_size))


@app.get("/api/v1/planned-projects")
def planned(country: str | None = None, status: str | None = None, search: str | None = None,
            voltage: int | None = Query(default=None, ge=1, le=1000), work: str | None = None,
            date_from: str | None = None, date_to: str | None = None,
            page: int = Query(1, ge=1), page_size: int = Query(25, ge=1, le=200)):
    return _records("plans", *_params(country, status, search, voltage, work, date_from, date_to, page, page_size))


def _document_contact_leads(row, contacts):
    """Display quoted contacts from the card's existing analysis and bound files."""
    from agent.document_retrieval import contact_value_quoted
    from agent.official_research import EMAIL
    from agent.card_presentation import storage_id

    analysis = (row.get('presentation_ru') or {}).get('technical_analysis') or {}
    findings = [f for f in analysis.get('findings', []) if f.get('category') == 'contact' and f.get('quote_matched')]
    if not findings:
        return []

    def key(field, value):
        return value.casefold() if field == 'email' else re.sub(r'\D', '', value)

    seen = {(field, key(field, c[field])) for c in contacts for field in ('email', 'phone') if c.get(field)}
    refs = {bundle.name: (bundle, ref) for bundle, ref in tender_bundle_refs(WORKBENCH, storage_id(row))}
    uploaded = []
    # Prefer provenance from an official attachment when both copies provide
    # the same value. Keep revalidation independent of the active/verified flags.
    for finding in sorted(findings, key=lambda item: bool(item.get('manual_upload'))):
        value = (finding.get('value_ru') or '').strip()
        quote = finding.get('quote') or ''
        if not value or not contact_value_quoted(value, quote):
            continue
        field = 'email' if EMAIL.fullmatch(value) else 'phone'
        identity = (field, key(field, value))
        digest, page = finding.get('sha256'), finding.get('page')
        if identity in seen or digest not in refs or not isinstance(page, int) or page < 1:
            continue
        bundle, ref = refs[digest]
        manual = bool(finding.get('manual_upload'))
        if manual:
            if not ref.get('uploaded_filename') or finding.get('url'):
                continue
            segment = 'planned-projects' if row['record_type'] == 'planned_project' else 'tenders'
            url = f"/api/v1/{segment}/{row['record_id']}/documents/{digest}/original"
        else:
            url = _safe_url(ref.get('document_url'))
            if not url or url != finding.get('url'):
                continue
        try:
            bundle_original(bundle)
        except (OSError, ValueError, TypeError):
            continue
        lead = {field: value, 'verified': False, 'evidence_url': url, 'page': page,
                'original_excerpt': quote, 'method': finding.get('method'), 'manual_upload': manual}
        (uploaded if manual else contacts).append(lead)
        seen.add(identity)
    return uploaded


def _record(record_id: str, *, project: bool, include_raw: bool = False):
    from agent.notice_details import saved_notice_details

    if not re.fullmatch(r"[A-Za-z0-9_:-]{1,160}", record_id):
        raise HTTPException(404, "Запись не найдена")
    with read_registry() as reg:
        if not reg:
            raise HTTPException(404, "SQLite ещё не заполнена")
        match = next((r for r in reg.inventory(record_ids=(record_id, "plan_"+record_id) if project else (record_id,)) if r.get("record_id") == record_id), None)
        if match is None or _planned(match) != project:
            raise HTTPException(404, "Запись не найдена")
        storage_id = ("plan_" + record_id) if project and match.get("record_type") == "planned_project" else record_id
        cache_rows(reg.db,[match])
        attach_state(reg.db,[match])
        canonical = reg.get(storage_id)
        if not project and match.get("record_type") == "tender":
            canonical = reg.get_enriched(record_id)
        raw = reg.db.execute("SELECT raw_json, revision_hash, validation_error FROM leads WHERE record_id=?",
                             (storage_id,)).fetchone()
        evidence = canonical.get("evidence", []) if isinstance(canonical, dict) else []
        reviews = reg.last_research(storage_id)
        revision_hash = raw[1] if raw else None
        source_details = saved_notice_details(reviews, revision_hash)
        uploaded_contacts = []
        if not project and canonical:
            match['official_reference'] = (canonical.get('procurement') or {}).get('tender_number')
            match['description'] = source_details.get('text') or match.get('description')
            match['buyer'] = source_details.get('buyer') or match.get('buyer')
        if canonical:
            contacts = list(match.get('contacts') or [])
            for contact in contacts:
                observation = next((e for e in evidence if e.get('field_path') == 'contacts.email'
                                    and e.get('source_url') == contact.get('evidence_url')
                                    and contact.get('email') and contact['email'].casefold() in (e.get('excerpt') or '').casefold()), {})
                contact['original_excerpt'] = observation.get('excerpt')
                contact['evidence_location'] = contact.get('evidence_location') or observation.get('location')
            known = {((c.get('email') or c.get('phone') or '').casefold(), c.get('evidence_url'), c.get('evidence_location')) for c in contacts}
            for lead in source_details.get('contacts') or []:
                key = ((lead.get('email') or lead.get('phone') or '').casefold(), _safe_url(lead.get('evidence_url')), lead.get('evidence_location'))
                if key not in known:
                    contacts.append({**lead, 'evidence_url': key[1]})
                    known.add(key)
            uploaded_contacts = _document_contact_leads(match, contacts)
            match['contacts'] = contacts
        return {"row": _project_row(match), "canonical": canonical,
                "raw": json.loads(raw[0]) if raw and raw[0] and include_raw else None,
                "revision_hash": revision_hash, "validation_error": raw[2] if raw else None,
                "evidence": evidence, "research": reviews, "uploaded_contacts": uploaded_contacts,
                "source_details": {**source_details, 'url': _safe_url(source_details.get('url'))}}


@app.get("/api/v1/tenders/{record_id}")
def tender_detail(record_id: str, include_raw: bool = False):
    return _record(record_id, project=False,include_raw=include_raw)


@app.get("/api/v1/planned-projects/{record_id}")
def project_detail(record_id: str, include_raw: bool = False):
    return _record(record_id, project=True,include_raw=include_raw)


@app.get("/api/v1/tenders/{record_id}/history")
def tender_history(record_id: str):
    return _record_history(record_id, project=False)


@app.get("/api/v1/planned-projects/{record_id}/history")
def project_history(record_id: str):
    return _record_history(record_id, project=True)


def _record_history(record_id, *, project):
    from agent.card_presentation import storage_id

    row = _record(record_id, project=project)['row']
    key = storage_id(row)
    with read_registry() as reg:
        observations = reg.db.execute(
            "SELECT revision_hash, observed_at, validation_error FROM observations WHERE record_id=? ORDER BY observed_at DESC",
            (key,)).fetchall()
        reviews = [] if project else reg.db.execute(
            "SELECT reviewed_at, outcome_json FROM temporal_reviews WHERE record_id=? ORDER BY reviewed_at DESC LIMIT 50",
            (key,)).fetchall()
    return {"observations": [{"revision": h, "observed_at": t, "error": e} for h, t, e in observations],
            "deadline_reviews": [{"reviewed_at": t, "outcome": json.loads(x)} for t, x in reviews]}


@app.get("/api/v1/tenders/{record_id}/documents")
def tender_documents(record_id: str):
    return _record_documents(record_id, project=False)


@app.get("/api/v1/planned-projects/{record_id}/documents")
def project_documents(record_id: str):
    return _record_documents(record_id, project=True)


def _record_documents(record_id, *, project):
    from agent.document_workbench import stored_translation
    from agent.notice_details import BRAZIL_ATTACHMENT_VERSION, DOCUMENT_DISCOVERY_VERSION
    from agent.official_research import SourcePolicy
    from collectors.planning.models import plan_documents
    from collectors.usa.nypa import public_detail_url as nypa_detail_url

    detail = _record(record_id, project=project)
    canonical = detail.get("canonical") or {}
    details = detail['source_details']
    candidates = (plan_documents(canonical) if project else canonical.get('documents') or []) + (details.get('documents') or [])
    download_errors = details.get('document_download_errors') or {}
    originals = list({_safe_url(x.get('url')): {**x, 'url': _safe_url(x.get('url')),
                      'download_error': download_errors.get(x.get('url'))}
                      for x in candidates if isinstance(x, dict)}.values())
    local = []; schedule_documents=[]; uploaded_documents=[]
    storage_id = 'plan_' + record_id if project else record_id
    original_urls = {doc['url'] for doc in originals if doc['url']}
    for bundle, reference in tender_bundle_refs(WORKBENCH, storage_id):
        document_url=reference.get("document_url")
        if project and not reference.get('uploaded_filename') and _safe_url(document_url) not in original_urls:
            continue
        extracted = bundle / "extracted.json"
        info = json.loads(extracted.read_text(encoding="utf-8")) if extracted.is_file() else {}
        ru = stored_translation(bundle, 'ru', info)
        en = stored_translation(bundle, 'en', info)
        if info.get("source_sha256")==bundle.name:
            url=_safe_url(document_url)
            if url or reference.get('uploaded_filename'):
                try:
                    bundle_original(bundle)
                    if url:
                        schedule_documents.append({**info,"url":url})
                    else:
                        uploaded_documents.append({**info, "manual_upload": True,
                                                   "url": f"/api/v1/tenders/{record_id}/documents/{bundle.name}/original"})
                except (OSError,ValueError,TypeError):pass
        local.append({"sha256": bundle.name, "source_url": _safe_url(document_url),
                      "uploaded_filename": reference.get("uploaded_filename"),
                      "format":info.get("source_format","pdf"), "pages": info.get("pages_total"),
                      "pages_processed": info.get('pages_processed'),
                      "extraction_complete": info.get("extraction_complete"),
                      "languages": info.get("ocr_langs"), "issues": info.get("issues", []),
                      "has_extracted_text":any(bool((p.get("text") or "").strip()) for p in info.get("pages",[])),
                      "ocr_pages":sum(p.get("method")=="ocr" for p in info.get("pages",[])),
                      "ocr_pages_complete":sum(p.get("method")=="ocr" and bool(p.get("complete")) for p in info.get("pages",[])),
                      "translation_status":(ru or {}).get('status'),
                      "translation_status_en":(en or {}).get('status'),
                      "translation_ru": bool(ru), "translation_en": bool(en)})
    if project:
        row = detail['row']
        policy = SourcePolicy.load(row.get('source_id') or '')
        urls = [doc.get('url') for doc in originals] + [row.get('official_url')]
        return {'official_documents': originals, 'local_prepared': local,
                'auto_prepare': row['record_type'] == 'planned_project'
                    and details.get('document_discovery_version') != DOCUMENT_DISCOVERY_VERSION
                    and any(policy.permitted(url) for url in urls)}
    from agent.temporal_reasoning import original_documents,deterministic,summarize
    from agent.document_schedule import extract_schedule, quoted_schedule_documents, seace_calendar_reference
    existing=extract_schedule(schedule_documents)
    cached=(detail["row"].get("presentation_ru") or {}).get("temporal_schedule") or {}
    for research in reversed(detail["research"]):
        facts = research.get("facts") or {}
        if research.get("tool") == "document_schedule" and facts.get("source_revision") == detail["revision_hash"]:
            cached = facts
            break
    analysis = (detail["row"].get("presentation_ru") or {}).get("technical_analysis") or {}
    quotes = list(quoted_schedule_documents(analysis.get('findings') or [], [*schedule_documents, *uploaded_documents], WORKBENCH))
    rows=existing["observations"]+deterministic(original_documents(detail["row"],canonical)+schedule_documents+
                                                [doc for doc in quotes if not doc.get('manual_upload')])+cached.get("observations",[])
    schedule={**summarize(rows),"pages_readable":existing["pages_readable"],"pages_total":existing["pages_total"]}
    row = detail['row']
    has_official_date = schedule['candidate'] or row.get('bid_deadline') or row.get('deadline_display_date')
    uploaded_schedule = summarize(deterministic(uploaded_documents+[doc for doc in quotes if doc.get('manual_upload')]))
    calendar_reference = None
    if row.get('source_id') == 'pe_oece' and not has_official_date:
        calendar_reference = seace_calendar_reference([*schedule_documents, *uploaded_documents])
    policy = SourcePolicy.load(row.get('source_id') or '')
    brazil_refresh = (policy.source_id in ('br_pncp','br_compras') and
                      details.get('pncp_attachments_version') != BRAZIL_ATTACHMENT_VERSION)
    direct_url=row.get('direct_tender_url') or ''
    detail_url=(nypa_detail_url(direct_url,row.get('official_reference')) or ''
                if policy.source_id=='us_nypa' else direct_url)
    has_official_attachment = any(policy.permitted(doc.get('url')) for doc in originals)
    in_scope = row.get('commercial_scope') != 'out_of_scope' and row.get('central_decision') != 'excluded'
    should_check = (row.get('record_type') == 'tender'
                    and (details.get('document_discovery_version') != DOCUMENT_DISCOVERY_VERSION or brazil_refresh)
                    and (has_official_attachment or in_scope and policy.permitted(detail_url)))
    return {"official_documents": originals, "local_prepared": local, "document_schedule": schedule,
            "uploaded_deadline": uploaded_schedule['candidate'],
            "uploaded_deadline_conflicting": uploaded_schedule['conflicting'],
            "calendar_reference": calendar_reference,
            'auto_prepare': bool(should_check)}


def _bound_bundle(record_id, digest, *, project=False):
    if not re.fullmatch(r"[0-9a-f]{64}", digest):
        raise HTTPException(404, "Документ не найден")
    if project:
        current = _record_documents(record_id, project=True)['local_prepared']
        bundle = WORKBENCH / digest if any(info['sha256'] == digest for info in current) else None
    else:
        _record(record_id, project=False)
        bundle = next((p for p, _ in tender_bundles(WORKBENCH, record_id) if p.name == digest), None)
    if bundle is None:
        raise HTTPException(404, "Документ не привязан к этому тендеру")
    return bundle


@app.get("/api/v1/tenders/{record_id}/documents/{digest}/original")
def original(record_id: str, digest: str):
    return _document_original(_bound_bundle(record_id, digest))


@app.get("/api/v1/planned-projects/{record_id}/documents/{digest}/original")
def project_original(record_id: str, digest: str):
    return _document_original(_bound_bundle(record_id, digest, project=True))


def _document_original(bundle):
    try:file=bundle_original(bundle)
    except (OSError,ValueError,TypeError):raise HTTPException(409,"Хэш оригинала не совпадает")
    headers={"Cache-Control":"no-store","X-Content-Type-Options":"nosniff"}
    if file.suffix==".pdf":return FileResponse(file,media_type="application/pdf",headers=headers)
    return FileResponse(file,media_type="application/octet-stream",filename=file.name,headers=headers)


@app.get("/api/v1/tenders/{record_id}/documents/{digest}/text")
def document_text(record_id: str, digest: str, target: Literal["original", "ru", "en"] = "en"):
    return _document_text(_bound_bundle(record_id, digest), digest, target)


@app.get("/api/v1/planned-projects/{record_id}/documents/{digest}/text")
def project_document_text(record_id: str, digest: str, target: Literal["original", "ru", "en"] = "en"):
    return _document_text(_bound_bundle(record_id, digest, project=True), digest, target)


def _document_text(bundle, digest, target):
    from agent.document_workbench import stored_translation

    path = bundle / "extracted.json"
    if not path.is_file() or path.is_symlink():
        raise HTTPException(404, "Текст пока не подготовлен")
    try:bundle_original(bundle)
    except (OSError,ValueError,TypeError):raise HTTPException(409,"Хэш оригинала не совпадает")
    data = json.loads(path.read_text(encoding="utf-8"))
    if data.get("source_sha256") != digest:
        raise HTTPException(409, "Хэш оригинала не совпадает")
    translation = stored_translation(bundle, target, data) if target != 'original' else None
    if translation:
        return {'data': translation, 'machine_translation_unverified': True}
    if target != "original":
        data["status"] = "not_translated"
        data["pages"] = [{**page, "original":page.get("text")} for page in data.get("pages", [])]
    return {"data": data, "machine_translation_unverified": False}


@app.get("/api/v1/sources")
def sources():
    from scripts.tenderscout_sync import COUNTRY_SOURCES, PLANNING, PLANNING_EXTRA
    with read_registry() as reg:
        runs = reg.db.execute(
            "SELECT source_id, country, status, seen_at, payload_json FROM source_runs ORDER BY seen_at DESC LIMIT 500"
        ).fetchall() if reg else []
    latest = {}
    for src, country, status, seen, raw in runs:
        if src not in latest:
            payload = json.loads(raw)
            latest[src] = {"source_id": src, "country": country, "status": status,
                           "checked_at": seen, "metrics": payload.get("metrics", {}),
                           "coverage": payload.get("coverage", {}), "errors": payload.get("errors", [])}
    from integration.source_health import read_source_health
    attempts = read_source_health(REPORTS/"latest_source_health.json") or read_source_health(REPORTS/"source_health.json")
    for source in attempts:
        source_id = source["source_id"]
        previous = latest.get(source_id) or {}
        stamp = source.get("checked_at") or ""
        if source.get("record_type") == "planned_project" or stamp >= (previous.get("checked_at") or ""):
            latest[source_id] = {"source_id":source_id, "checked_at":stamp,
                "status":source.get("run_status") or source.get("status"),
                "metrics":source.get("metrics") or {}, "errors":source.get("source_errors") or [],
                "report_error":source.get("report_error")}
    return {"countries": [
        {"code": c, "name": COUNTRIES[c], "sources": COUNTRY_SOURCES[c],
         "planning": PLANNING.get(c), "planning_extra": PLANNING_EXTRA.get(c),
         "latest": [latest.get(s) for s in [*COUNTRY_SOURCES[c], PLANNING.get(c), PLANNING_EXTRA.get(c)] if s]}
        for c in COUNTRIES
    ]}


@app.get("/api/v1/runs")
def runs(limit: int = Query(100, ge=1, le=500)):
    with read_registry() as reg:
        rows = reg.db.execute(
            "SELECT run_id, source_id, country, status, seen_at, payload_json FROM source_runs ORDER BY seen_at DESC LIMIT ?",
            (limit,)).fetchall() if reg else []
    return [{"run_id": rid, "source_id": src, "country": country, "status": status,
             "seen_at": seen, "metrics": json.loads(raw).get("metrics", {}),
             "coverage": json.loads(raw).get("coverage", {}),
             "errors": json.loads(raw).get("errors", [])} for rid, src, country, status, seen, raw in rows]


@app.get("/api/v1/exports/leads.csv")
def export_csv(kind: Literal["tenders", "plans"] = "tenders", country: str | None = None):
    rows = [_project_row(r) for r in inventory() if _planned(r) == (kind == "plans")]
    if country:
        rows = [r for r in rows if r.get("country") == country]
    # Whitelist fields; protect analysts against Excel formula injection.
    cols = ["record_id", "record_type", "country", "title_original", "buyer", "description",
            "source_id", "official_url", "pipeline_bucket", "central_decision",
            "bid_deadline", "deadline_display_date", "deadline_display_status", "contact_verified", "last_seen", "sales_status", "commercial_scope", "commercial_subject", "sales_reason"]
    if kind == 'plans':
        cols.append('planned_completion_text')
    output = io.StringIO()
    writer = csv.DictWriter(output, fieldnames=cols)
    writer.writeheader()
    for row in rows:
        values = {}
        for name in cols:
            value = row.get(name)
            value = "" if value is None else str(value)
            if value.lstrip().startswith(("=", "+", "-", "@")):
                value = "'" + value
            values[name] = value
        writer.writerow(values)
    return Response("\ufeff" + output.getvalue(), media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": f"attachment; filename=tenderscout-{kind}.csv",
                             "Cache-Control": "no-store"})


class JobRequest(BaseModel):
    action: Literal["collect", "offline_ai", "research_free", "research_paid", "prepare_document", "prepare_upload", "translate_card_display", "translate_document_free", "translate_document_paid", "card_free", "card_paid"]
    record_id: str | None = Field(None, pattern=r"^[A-Za-z0-9_:-]{1,160}$")
    is_project: bool = False
    document_digest: str | None = Field(None, pattern=r"^[0-9a-f]{64}$")
    document_digests: list[Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]] = Field(default_factory=list, max_length=MAX_UPLOAD_FILES)
    target: Literal["en","ru","both"] = "en"
    authorize_paid: bool = False
    refresh_card: bool = False
    countries: list[Literal["ID", "TH", "TR", "US", "MX", "BR", "AR", "PE"]] = Field(default_factory=lambda: ["BR"])
    automatic_collection: bool = False
    collection_country: Literal["ID", "TH", "TR", "US", "MX", "BR", "AR", "PE"] | None = None
    collection_lookback_days: int | None = Field(None, ge=1, le=60)
    max_pages: int = Field(2, ge=1, le=20)
    lookback_days: int = Field(30, ge=1, le=365)
    include_plans: bool = True
    enrich_limit: int = Field(2, ge=1, le=5)
    sam_scope_start: int = Field(0, ge=0, le=100)
    sam_scope_count: int = Field(3, ge=1, le=5)


def _save_job(job):
    JOBS_ROOT.mkdir(parents=True, exist_ok=True, mode=0o700)
    target = JOBS_ROOT / (job["id"] + ".json")
    tmp = target.with_suffix(".tmp")
    tmp.write_text(json.dumps(job, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    tmp.replace(target)
    try:
        target.chmod(0o600)
    except OSError:
        pass


def _run_job(job, req):
    try:
        operator=req.action not in ("collect","offline_ai")
        report=JOBS_ROOT/(job["id"]+".result.json")
        if operator:
            cmd=[sys.executable,"-m","scripts.local_operator",req.action,
                 "--db",str(DB_PATH),"--captures",str(CAPTURES),"--documents",str(WORKBENCH),
                 "--reports",str(REPORTS),"--budget",str(PAID_BUDGET),"--out",str(report),
                 "--countries",*req.countries,"--limit",str(req.enrich_limit)]
            if req.record_id:cmd+=["--record-id",req.record_id]
            if req.document_digest:cmd+=["--digest",req.document_digest,"--target",req.target]
            if req.action=="translate_card_display":cmd+=["--target",req.target]
            if req.is_project:cmd+=["--is-project"]
            for digest in req.document_digests:cmd+=["--upload-digest",digest]
            if req.authorize_paid:cmd+=["--authorize-paid"]
            if req.refresh_card:cmd+=["--refresh-card"]
        else:
            cmd=[sys.executable,"-m","scripts.tenderscout_sync","collect" if req.action=="collect" else "ingest",
                 "--db",str(DB_PATH),"--capture-root",str(CAPTURES),"--output",str(REPORTS),"--backup-dir",str(BACKUPS),
                 "--enrich-limit",str(req.enrich_limit if req.action=="offline_ai" else 0),"--llm-limit","0"]
            if req.action=="collect":
                cmd+=["--progress-file",str(report)]
                if req.automatic_collection:
                    cmd.append("--automatic")
                    if req.collection_country:
                        cmd+=["--automatic-country",req.collection_country]
                        if req.collection_lookback_days is not None:
                            cmd+=["--automatic-lookback-days",str(req.collection_lookback_days)]
                cmd+=["--countries",*req.countries,"--scope","bounded","--max-pages",str(req.max_pages),
                       "--priority-max-pages",str(req.max_pages),"--lookback-days",str(req.lookback_days),
                       "--timeout-seconds","150","--document-limit","2","--item-limit","4",
                       "--sam-scope-start",str(req.sam_scope_start),"--sam-scope-count",str(req.sam_scope_count),"--supplemental-sources"]
                if req.include_plans:cmd.append("--include-plans")
            else:cmd+=["--run-dir",str(CAPTURES),"--plan-dir",str(CAPTURES/"plans")]
        job["status"]="running";_save_job(job)
        result=subprocess.run(cmd,cwd=ROOT,text=True,capture_output=True,
                              timeout=(10800 if req.automatic_collection else 7200) if req.action=="collect" else 1500 if operator else 300,check=False)
        job["returncode"]=result.returncode
        job["status"]="success" if result.returncode==0 else "failed"
        job["message"]="Смотрите историю источников; завершение процесса не означает полного охвата."
        if operator and report.is_file():
            evidence=json.loads(report.read_text(encoding="utf-8"))
            status=evidence.get("status")
            if status in ("success","partial","failed"):
                job["status"]="failed" if result.returncode else status
                job["message"]=str(evidence.get("message") or "")[:400]
                job["result"]={k:evidence[k] for k in ("native_tool_calls","accepted_facts","completed_agents","budget","records","stage_errors","deadline_review","document_progress") if k in evidence}
        elif req.action=="collect" and result.returncode==0:
            health_path=REPORTS/"source_health.json"
            if health_path.is_file():
                states=json.loads(health_path.read_text(encoding="utf-8")).get("states") or {}
                job["source_states"]=states
                if any(k not in ("declared_scope_complete","planned_project_source_not_tender_coverage","planned_scope_no_matching_projects") and v for k,v in states.items()):
                    job.update(status="partial",message="Сбор сохранён; часть источников недоступна или проверена частично.")
    except subprocess.TimeoutExpired:
        job.update(status="timeout",message="Превышен лимит времени; сохранённые записи не удалены.")
    except Exception as exc:
        job.update(status="failed",message="Ошибка запуска: "+type(exc).__name__)
    finally:
        job["finished_at"]=datetime.now(timezone.utc).isoformat()
        try:_save_job(job)
        finally:LOCK.release()


def _queue_job(req, background, revision_hash):
    job = {"id": uuid.uuid4().hex, "action": req.action, "countries": req.countries if req.action == "collect" else [],
           "status": "queued", "created_at": datetime.now(timezone.utc).isoformat(),
           "paid_llm_enabled": req.authorize_paid, "record_id": req.record_id, "revision_hash":revision_hash, "refresh_card":req.refresh_card,"max_pages": req.max_pages,
           "sam_scope_start": None if req.automatic_collection else req.sam_scope_start, "sam_scope_count": req.sam_scope_count,
           "automatic_collection":req.automatic_collection}
    _save_job(job)
    JOBS[job["id"]] = job
    background.add_task(_run_job, job, req)
    return job


@app.post("/api/v1/tenders/{record_id}/documents/upload", status_code=202)
async def upload_document(record_id: str, request: Request, background: BackgroundTasks,
                          filename: str | None = Query(default=None,min_length=1,max_length=255), authorize_paid: bool = False):
    return await _upload_record_documents(record_id, request, background, filename, authorize_paid, project=False)


@app.post("/api/v1/planned-projects/{record_id}/documents/upload", status_code=202)
async def upload_project_document(record_id: str, request: Request, background: BackgroundTasks,
                                  filename: str | None = Query(default=None,min_length=1,max_length=255), authorize_paid: bool = False):
    return await _upload_record_documents(record_id, request, background, filename, authorize_paid, project=True)


async def _upload_record_documents(record_id, request, background, filename, authorize_paid, *, project):
    from agent.card_presentation import storage_id
    from agent.manual_documents import MAX_BYTES, stage_upload_batch

    origin = request.headers.get("origin")
    if origin and origin not in LOCAL_ORIGINS:
        raise HTTPException(403, "Недопустимый Origin")
    content_type=request.headers.get('content-type','').split(';',1)[0].strip().lower()
    if content_type not in ('application/octet-stream','multipart/form-data'):
        raise HTTPException(415, "Загрузите файл из карточки тендера.")
    detail = await run_in_threadpool(_record, record_id, project=project)
    if detail["row"].get("record_type") != ("planned_project" if project else "tender"):
        raise HTTPException(422, "Требуется каноническая запись")
    files=[]
    if content_type=='multipart/form-data':
        length=request.headers.get('content-length','')
        if length.isdigit() and int(length)>MAX_UPLOAD_FILES*(MAX_BYTES+65_536):
            raise HTTPException(413,'Размер набора файлов превышает лимит.')
        async with request.form(max_files=MAX_UPLOAD_FILES,max_fields=0) as form:
            for field,upload in form.multi_items():
                if field!='files' or not isinstance(upload,UploadFile) or not upload.filename:
                    raise HTTPException(422,'Выберите файлы для загрузки.')
                if upload.size is not None and upload.size>MAX_BYTES:
                    raise HTTPException(413,'Размер файла превышает 20 МБ.')
                body=await upload.read(MAX_BYTES+1)
                if len(body)>MAX_BYTES:
                    raise HTTPException(413,'Размер файла превышает 20 МБ.')
                if not body:
                    raise HTTPException(422,'Файл пуст.')
                files.append((upload.filename,body))
    else:
        if not filename:
            raise HTTPException(422,'Укажите имя файла.')
        body=bytearray()
        async for chunk in request.stream():
            if len(body)+len(chunk)>MAX_BYTES:
                raise HTTPException(413,'Размер файла превышает 20 МБ.')
            body.extend(chunk)
        if not body:
            raise HTTPException(422,'Файл пуст.')
        files.append((filename,body))
    if not files:
        raise HTTPException(422,'Выберите файлы для загрузки.')
    if not LOCK.acquire(blocking=False):
        raise HTTPException(409, "Другой запуск ещё выполняется")
    try:
        try:
            digests=await run_in_threadpool(stage_upload_batch,WORKBENCH,storage_id(detail["row"]),files)
        except ValueError as exc:
            raise HTTPException(415, "Формат файла не поддерживается.") from exc
        req=JobRequest(action='prepare_upload',record_id=record_id,document_digests=digests,
                       authorize_paid=authorize_paid,is_project=project)
        return _queue_job(req, background, detail.get("revision_hash"))
    except BaseException:
        LOCK.release()
        raise


@app.post("/api/v1/jobs", status_code=202)
def start_job(req: JobRequest, request: Request, background: BackgroundTasks):
    origin = request.headers.get("origin")
    if origin and origin not in LOCAL_ORIGINS:
        raise HTTPException(403, "Недопустимый Origin")
    if req.action=="prepare_upload" or req.document_digests:
        raise HTTPException(422, "Загрузите файл из карточки тендера.")
    paid=req.action in ("research_paid","translate_document_paid","card_paid")
    if (paid and not req.authorize_paid) or (req.authorize_paid and not (paid or req.action in ('prepare_document','translate_card_display'))):
        raise HTTPException(422,"Требуется явное согласие на платный OpenAI.")
    if paid and not os.environ.get("OPENAI_API_KEY"):raise HTTPException(422,"OPENAI_API_KEY не задан в локальном окружении")
    if paid:
        from scripts.local_operator import budget_public
        budget=budget_public(PAID_BUDGET,req.record_id)
        if budget["stop_reason"] or budget["remaining_reserved_budget_usd"]<=0:raise HTTPException(409,"Общий лимит OpenAI исчерпан или остановлен защитой бюджета")
        record_limit = budget['document_translation_limit_usd'] if req.action == 'translate_document_paid' else budget['per_tender_limit_usd']
        if req.record_id and budget['tender_reserved_usd']>=record_limit:
            raise HTTPException(409,"Резерв OpenAI для этой закупки исчерпан.")
    if req.action in ("research_free","card_free","translate_document_free") and not os.environ.get("OPENROUTER_API_KEY"):raise HTTPException(422,"OPENROUTER_API_KEY не задан в локальном окружении")
    if req.action not in ("collect","offline_ai") and not DB_PATH.is_file():raise HTTPException(409,"Сначала выполните сбор")
    if req.action in ("prepare_document","translate_card_display","translate_document_free","translate_document_paid","card_free","card_paid") and not req.record_id:raise HTTPException(422,"Выберите тендер")
    if req.is_project and req.action not in ("card_free","card_paid","prepare_document","translate_card_display","translate_document_free","translate_document_paid"):raise HTTPException(422,"Недопустимая операция с проектом")
    detail=_record(req.record_id,project=req.is_project) if req.record_id else None
    if detail and detail["row"].get("record_type")!=("planned_project" if req.is_project else "tender"):raise HTTPException(422,"Требуется каноническая запись")
    card=req.action in ("card_free","card_paid")
    if req.refresh_card and not card:raise HTTPException(422,"Обновление только для карточки")
    if req.target=='both' and req.action!='translate_document_free':raise HTTPException(422,"Два языка доступны для бесплатного перевода")
    if req.action in ("translate_document_free","translate_document_paid"):
        if not req.document_digest:raise HTTPException(422,"Выберите подготовленный документ")
        _bound_bundle(req.record_id,req.document_digest,project=req.is_project)
    if req.automatic_collection and req.action!="collect":raise HTTPException(422,"Automatic collection is only for collection jobs")
    if req.collection_country and not req.automatic_collection:
        raise HTTPException(422, "Country selection requires automatic collection")
    if req.collection_lookback_days is not None and not req.collection_country:
        raise HTTPException(422, "A publication period requires selecting a country")
    if not req.countries or len(req.countries)!=len(set(req.countries)):
        raise HTTPException(422, "Выберите страны без повторений")
    if not LOCK.acquire(blocking=False):
        raise HTTPException(409, "Другой запуск ещё выполняется")
    if card:
        try:
            detail=_record(req.record_id,project=req.is_project)
            row=detail["row"]
            already_attempted = row.get("card_paid_attempted" if paid else "card_attempted")
            presentation = row.get("presentation_ru") or {}
            finished = presentation.get("agent_status") == "completed" and presentation.get("documents_complete")
            if not req.refresh_card and (already_attempted or finished):
                raise HTTPException(409,"Карточка уже обработана. Для повторной проверки нажмите Обновить карточку.")
            with sqlite3.connect(DB_PATH,timeout=10) as db:update_state(db,row,viewed=True,attempt=True,paid=paid)
        except Exception:
            LOCK.release()
            raise
    if req.automatic_collection:
        from integration.collection_policy import automatic_profile
        profile = automatic_profile(req.collection_country, req.collection_lookback_days)
        req=req.model_copy(update={k:list(v) if k=="countries" else v for k,v in profile.items() if k in JobRequest.model_fields})
    try:
        return _queue_job(req, background, detail.get("revision_hash") if detail else None)
    except Exception:
        LOCK.release()
        raise


@app.get("/api/v1/jobs")
def jobs():
    rows = []
    if JOBS_ROOT.is_dir():
        for path in JOBS_ROOT.glob("*.json"):
            if not re.fullmatch(r"[0-9a-f]{32}\.json", path.name) or path.is_symlink():
                continue
            try:
                obj = json.loads(path.read_text(encoding="utf-8"))
                if obj.get("status") in {"queued", "running"} and obj.get("id") not in JOBS:
                    obj.update(status="interrupted", message="API перезапущен: требуется сверить фактическое выполнение.")
                if obj.get("status") in {"queued","running"}:
                    progress=JOBS_ROOT/(obj["id"]+".result.json")
                    try:
                        live=json.loads(progress.read_text(encoding="utf-8"))
                        obj["stage"]=live.get("stage")
                        obj["document_progress"]=live.get("document_progress")
                        obj["collection_progress"]=live.get("collection_progress")
                    except (ValueError,OSError):pass
                elif isinstance(obj.get("result"),dict):obj["document_progress"]=obj["result"].get("document_progress")
                rows.append(obj)
            except (ValueError, OSError):
                pass
    return sorted(rows, key=lambda r: r.get("created_at", ""), reverse=True)[:100]


@app.get("/api/v1/budget")
def local_budget():
    from scripts.local_operator import budget_public
    return budget_public(PAID_BUDGET)

@app.get("/",include_in_schema=False)
def local_frontend():
    index=DIST/"index.html"
    if not index.is_file():return HTMLResponse("<h1>TenderScout AI</h1><p>Соберите интерфейс: bash scripts/start_local.sh</p>",status_code=503)
    return FileResponse(index,media_type="text/html",headers={"Cache-Control":"no-store"})

@app.get("/assets/{filename}",include_in_schema=False)
def local_asset(filename:str):
    if not re.fullmatch(r"[A-Za-z0-9_-][A-Za-z0-9_.-]*",filename):raise HTTPException(404,"Asset not found")
    path=DIST/"assets"/filename
    if not path.is_file() or path.is_symlink() or path.resolve().parent!=(DIST/"assets").resolve():raise HTTPException(404,"Asset not found")
    return FileResponse(path)
