"""HTTP integration tests use fixture tenders in isolated temporary SQLite only.

Never confuse these synthetic/archival tests with live country source evidence.
"""
from __future__ import annotations

import hashlib
import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from integration.unified_registry import UnifiedRegistry
from webapp import api as module

ROOT = Path(__file__).resolve().parents[1]
FIXTURE = ROOT / "tests/fixtures/collector_run_dayone_handoff.json"
NOW = datetime(2026, 11, 27, tzinfo=timezone.utc)


@pytest.fixture
def live_client(tmp_path, monkeypatch):
    database = tmp_path / "unified_registry.sqlite3"
    capture = tmp_path / "captures"
    workbench = tmp_path / "workbench"
    jobs = tmp_path / "jobs"
    report = tmp_path / "reports"
    backup = tmp_path / "backups"
    for folder in (capture, workbench, jobs, report, backup):
        folder.mkdir()
    monkeypatch.setattr(module, "DB_PATH", database)
    monkeypatch.setattr(module, "CAPTURES", capture)
    monkeypatch.setattr(module, "WORKBENCH", workbench)
    monkeypatch.setattr(module, "JOBS_ROOT", jobs)
    monkeypatch.setattr(module, "REPORTS", report)
    monkeypatch.setattr(module, "BACKUPS", backup)
    client = TestClient(module.app)
    with UnifiedRegistry(database) as db:
        run = json.loads(FIXTURE.read_text(encoding="utf-8"))
        result = db.ingest_run(run, now=NOW)
        assert result["valid"] == 1, result
        tender_id = db.inventory(now=NOW)[0]["record_id"]
        plan = {"record_type": "planned_project_proposal",
                "project_key": "future_test_plan", "country_code": "US",
                "source_id": "us_caiso_plan",
                "title_original": "Future 230 kV transmission line construction",
                "official_plan_url": "https://www.caiso.com/documents/transmission-plan.pdf",
                "company": "Utility authority", "contact_hints": [],
                "not_an_open_tender": True, "tender_url": None,
                "bid_deadline_at_utc": None, "evidence": [],
                "fetched_at": NOW.isoformat()}
        assert db.ingest_plan(plan) == "inserted"
    return client, tender_id, database, workbench


def test_missing_database_is_not_seeded(tmp_path, monkeypatch):
    target = tmp_path / "does-not-exist.sqlite3"
    monkeypatch.setattr(module, "DB_PATH", target)
    client = TestClient(module.app)
    assert client.get("/api/v1/health").json()["database_exists"] is False
    assert client.get("/api/v1/dashboard/summary").json()["tenders"] == 0
    assert client.get("/api/v1/tenders").json()["items"] == []
    assert not target.exists()


def test_real_registry_api_preserves_plans_separate_and_read_only(live_client):
    client, rid, database, _ = live_client
    # Test fixture is stored in actual UnifiedRegistry tables, not mocked responses.
    before = database.read_bytes()
    summary = client.get("/api/v1/dashboard/summary")
    assert summary.status_code == 200
    assert summary.json()["tenders"] == 1
    assert summary.json()["planned_projects"] == 1
    assert summary.json()["active"] == 0
    tender = client.get("/api/v1/tenders").json()
    assert tender["total"] == 1
    assert tender["items"][0]["record_id"] == rid
    assert tender["items"][0]["record_type"] == "tender"
    plans = client.get("/api/v1/planned-projects").json()
    assert plans["total"] == 1
    assert plans["items"][0]["record_type"] == "planned_project"
    assert client.get("/api/v1/planned-projects/future_test_plan").json()["canonical"]["project_key"] == "future_test_plan"
    assert client.get("/api/v1/tenders/" + rid).json()["canonical"]["record_id"] == rid
    assert client.get("/api/v1/tenders/" + rid + "/history").json()["observations"]
    assert client.get("/api/v1/tenders/" + rid + "/documents").status_code == 200
    assert client.get("/api/v1/tenders", params={"country": "PE"}).json()["total"] == 0
    assert client.get("/api/v1/tenders", params={"search": "not-a-real-notice"}).json()["total"] == 0
    assert client.get("/api/v1/runs").json()
    assert client.get("/api/v1/sources").json()["countries"]
    assert database.read_bytes() == before


def test_tenders_default_view_keeps_grid_leads_and_hides_explicit_noise(monkeypatch):
    from integration.sales_priority import annotate_row

    rows = [
        annotate_row({'record_id': 'grid', 'record_type': 'tender',
                      'title_original': 'Regional power supply upgrade in two provinces'}),
        annotate_row({'record_id': 'lamps', 'record_type': 'tender',
                      'title_original': 'Supply of LED lamps for a transmission line project'}),
    ]
    monkeypatch.setattr(module, 'inventory', lambda: rows)
    client = TestClient(module.app)
    assert [item['record_id'] for item in client.get('/api/v1/tenders').json()['items']] == ['grid']
    excluded = client.get('/api/v1/tenders', params={'status': 'excluded'}).json()['items']
    assert [item['record_id'] for item in excluded] == ['lamps']


def test_oece_document_is_discovered_downloaded_and_attributed_without_manual_upload(tmp_path, monkeypatch):
    from types import SimpleNamespace
    import fitz
    import httpx
    from agent.official_research import OfficialReader
    from scripts.local_operator import prepare_documents

    run = json.loads((ROOT / 'collectors/fixtures/runs/pe_oece.json').read_text())
    notice = run['tenders'][0]
    url = notice['tender_url']
    attachment = 'https://prod1.seace.gob.pe/bases/123'
    file_url = 'https://prod1.seace.gob.pe/files/123'
    record_api = {'ocid': notice['source_tender_id'], 'compiledRelease': {'tender': {'documents': [
        {'url': attachment, 'title': 'Bases integradas'}, {'url': 'https://unrelated.example/file.pdf'}]}}}
    with fitz.open() as pdf:
        page = pdf.new_page()
        page.insert_text((40, 60), 'Consultas de licitacion: procurement@example.test')
        content = pdf.tobytes()
    requests = []

    def handle(request):
        target = str(request.url)
        requests.append(target)
        if request.url.path == '/robots.txt':
            return httpx.Response(404)
        if target == url:
            return httpx.Response(200, json=record_api)
        if target == attachment:
            return httpx.Response(200, text='<button data-download-url="/get/123">Descargar</button>', headers={'content-type': 'text/html'})
        if request.url.path == '/get/123':
            return httpx.Response(302, headers={'location': file_url})
        if target == file_url:
            return httpx.Response(200, content=content, headers={'content-type': 'application/force-download',
                                                                  'content-disposition': 'attachment; filename="bases.pdf"'})
        raise AssertionError(target)

    init_reader = OfficialReader.__init__

    def mock_reader(self, policy, **options):
        init_reader(self, policy, client=httpx.Client(transport=httpx.MockTransport(handle)), **options)

    monkeypatch.setattr(OfficialReader, '__init__', mock_reader)
    monkeypatch.delenv('OPENROUTER_API_KEY', raising=False)
    db, workbench = tmp_path / 'registry.sqlite3', tmp_path / 'workbench'
    monkeypatch.setattr(module, 'DB_PATH', db)
    monkeypatch.setattr(module, 'WORKBENCH', workbench)
    with UnifiedRegistry(db) as reg:
        assert reg.ingest_run(run, now=NOW)['valid'] == 1
        record_id = reg.inventory(now=NOW)[0]['record_id']
    client = TestClient(module.app)
    base = '/api/v1/tenders/' + record_id
    assert client.get(base + '/documents').json()['auto_prepare']
    args = SimpleNamespace(record_id=record_id, db=db, captures=tmp_path/'captures', documents=workbench, out=tmp_path/'report.json')
    report = {'records': []}
    prepare_documents(args, report)
    found = client.get(base + '/documents').json()
    assert not found['auto_prepare'] and found['local_prepared'][0]['extraction_complete']
    assert found['official_documents'][0]['url'] == attachment
    assert client.get(base).json()['row']['official_reference'] == notice['source_tender_id']
    contact = client.get(base).json()['row']['contacts'][0]
    assert contact['email'] == 'procurement@example.test' and contact['evidence_location'] == 'Page 1'
    assert contact['evidence_url'] == 'https://prod1.seace.gob.pe/get/123' and not contact['verified']
    assert 'procurement@example.test' in contact['original_excerpt']
    assert file_url in requests and not any('unrelated.example' in target for target in requests)


def test_document_access_is_bound_to_tender_id(live_client):
    client, rid, _, root = live_client
    contents = b"%PDF-1.7\nprivate-test-content\n"
    digest = hashlib.sha256(contents).hexdigest()
    bundle = root / digest
    bundle.mkdir()
    (bundle / "original.pdf").write_bytes(contents)
    (bundle / "source_refs.json").write_text(json.dumps({"links": [
        {"record_id": rid, "document_url": "https://example.org/official.pdf"}]}))
    (bundle / "extracted.json").write_text(json.dumps({
        "source_sha256": digest, "pages_total": 1, "pages": [
            {"page": 1, "text": "Construction 220 kV", "method": "embedded_text"}]}))
    docs = client.get("/api/v1/tenders/" + rid + "/documents").json()
    assert docs["local_prepared"][0]["sha256"] == digest
    base = "/api/v1/tenders/" + rid + "/documents/" + digest
    assert client.get(base + "/text?target=original").json()["data"]["pages"][0]["text"] == "Construction 220 kV"
    assert client.get(base + "/original").content == contents
    assert client.get(base.replace(rid, "tender_" + "a" * 24) + "/original").status_code == 404
    preview = client.get(base + "/text?target=ru").json()
    assert preview["data"]["status"] == "not_translated"
    assert preview["data"]["pages"][0]["original"] == "Construction 220 kV"
    assert not preview["machine_translation_unverified"]
    assert client.get(base + "/text?target=xx").status_code == 422


def test_export_csv_escapes_formulas_and_separates_project_rows(live_client):
    client, rid, _, _ = live_client
    with UnifiedRegistry(module.DB_PATH) as db:
        project = db.get("plan_future_test_plan")
        project["project_key"] = "formula_test"
        project["title_original"] = "=HYPERLINK(\"bad\")"
        assert db.ingest_plan(project) == "inserted"
    response = client.get("/api/v1/exports/leads.csv?kind=plans")
    assert response.status_code == 200
    assert response.text.startswith("\ufeff")
    assert "'=HYPERLINK" in response.text
    tenders = client.get("/api/v1/exports/leads.csv?kind=tenders").text
    assert rid in tenders and "formula_test" not in tenders


def test_job_api_rejects_remote_origins_and_invalid_scope(live_client):
    client, *_ = live_client
    assert client.post("/api/v1/jobs", json={"action": "collect", "countries": []}).status_code == 422
    assert client.post("/api/v1/jobs", json={"action": "collect", "countries": ["BR"],
                       "sam_scope_count": 100}).status_code == 422
    assert client.post("/api/v1/jobs", headers={"Origin": "https://untrusted.example"},
                       json={"action": "collect", "countries": ["BR"]}).status_code == 403
    assert client.get("/api/v1/jobs").json() == []


def test_compiled_frontend_and_assets(tmp_path,monkeypatch):
    dist=tmp_path/'dist';dist.mkdir();(dist/'assets').mkdir()
    (dist/'index.html').write_text('<h1>Build entry</h1>')
    (dist/'assets'/'index-123.js').write_text('console.log("ok")')
    monkeypatch.setattr(module,'DIST',dist)
    c=TestClient(module.app)
    assert c.get('/').status_code==200 and 'Build entry' in c.get('/').text
    assert c.get('/assets/index-123.js').status_code==200
    assert c.get('/assets/nope.js').status_code==404
    assert c.get('/api/v1/health').status_code==200

def test_paid_ui_rejects_missing_consent_and_key(live_client,monkeypatch):
    c,*_=live_client
    monkeypatch.delenv('OPENAI_API_KEY',raising=False)
    assert c.post('/api/v1/jobs',json={'action':'research_paid'}).status_code==422
    assert c.post('/api/v1/jobs',json={'action':'research_paid','authorize_paid':True}).status_code==422
    assert c.post('/api/v1/jobs',json={'action':'collect','authorize_paid':True}).status_code==422
    assert c.get('/api/v1/jobs').json()==[]

def test_local_operator_priority():
    from scripts.local_operator import select_rows
    rows=[dict(record_id='a',record_type='tender',country='BR',sales_status='published_opportunity',contact_verified=False),
          dict(record_id='b',record_type='tender',country='BR',sales_status='scope_review'),
          dict(record_id='c',record_type='planned_project',country='BR',sales_status='planned_relevant')]
    assert [r['record_id'] for r in select_rows(rows,['BR'],2)]==['a']
    assert not select_rows(rows,['US'],2)
    assert [r['record_id'] for r in select_rows(rows,['US'],2,'b')]==['b']

def test_env_is_not_shell_code(tmp_path,monkeypatch):
    from scripts.serve_local import load_local_keys
    monkeypatch.delenv('SAM_API_KEY',raising=False)
    monkeypatch.setenv('OPENAI_API_KEY','existing')
    path=tmp_path/'.env';path.write_text('SAM_API_KEY=test-only\nOPENAI_API_KEY=ignore\nUNTRUSTED_KEY=$(touch /tmp/never)\n')
    load_local_keys(path)
    import os
    assert os.environ['SAM_API_KEY']=='test-only' and os.environ['OPENAI_API_KEY']=='existing'
    assert 'UNTRUSTED_KEY' not in os.environ

def test_detail_does_not_scan_entire_registry(live_client,monkeypatch):
    c,rid,_,_=live_client
    original=UnifiedRegistry.inventory
    def targeted(self,*args,**kwargs):
        assert kwargs.get('record_ids') is not None
        return original(self,*args,**kwargs)
    monkeypatch.setattr(UnifiedRegistry,'inventory',targeted)
    assert c.get('/api/v1/tenders/'+rid).status_code==200
    assert c.get('/api/v1/tenders/'+rid+'/documents').status_code==200
    assert c.get('/api/v1/tenders/'+rid+'/history').status_code==200
    assert c.get('/api/v1/planned-projects/future_test_plan').status_code==200

def test_pagination_real_sqlite_plans(live_client):
    c,_,database,_=live_client
    with UnifiedRegistry(database) as db:
        for n in range(26):
            plan=db.get('plan_future_test_plan')
            plan['project_key']='pagination_'+str(n)
            assert db.ingest_plan(plan)=='inserted'
    first=c.get('/api/v1/planned-projects?page=1&page_size=25').json()
    second=c.get('/api/v1/planned-projects?page=2&page_size=25').json()
    assert first['total']==second['total']==27
    assert len(first['items'])==25 and len(second['items'])==2
    assert not ({x['record_id'] for x in first['items']} & {x['record_id'] for x in second['items']})


def test_operator_review_and_shortlist_persist_without_active_change(live_client):
    c,rid,database,_=live_client
    before=c.get('/api/v1/tenders/'+rid).json()['row']['central_decision']
    path='/api/v1/records/'+rid+'/operator-state'
    assert c.post(path,json={'viewed':True,'shortlisted':True}).status_code==200
    row=c.get('/api/v1/tenders/'+rid).json()['row']
    assert row['viewed_at'] and row['shortlisted']
    assert row['central_decision']==before
    assert c.get('/api/v1/shortlist').json()['total']==1
    assert c.post('/api/v1/records/future_test_plan/operator-state',json={'is_project':True,'shortlisted':True}).status_code==200
    assert c.get('/api/v1/shortlist').json()['total']==2
    assert c.post(path,json={'shortlisted':False}).status_code==200
    assert c.get('/api/v1/shortlist').json()['total']==1
    assert c.get('/api/v1/tenders/'+rid).json()['row']['viewed_at']

def test_auto_card_job_is_idempotent_and_manual_refresh_allowed(live_client,monkeypatch,tmp_path):
    c,rid,database,_=live_client
    monkeypatch.setenv('OPENAI_API_KEY','offline-test')
    monkeypatch.setattr(module,'PAID_BUDGET',tmp_path/'budget.sqlite3')
    calls=[]
    def fake_run(job,req):
        calls.append(req.refresh_card)
        job['status']='partial'
        module._save_job(job)
        module.LOCK.release()
    monkeypatch.setattr(module,'_run_job',fake_run)
    # A legacy/free attempt is neither a paid job nor proof of completed research.
    from integration.operator_state import update_state
    with sqlite3.connect(database) as db:
        update_state(db, {'record_id':rid, 'record_type':'tender'}, attempt=True)
    payload={'action':'card_paid','authorize_paid':True,'record_id':rid}
    assert c.post('/api/v1/jobs',json=payload).status_code==202
    assert c.get('/api/v1/tenders/'+rid).json()['row']['card_paid_attempted']
    assert c.post('/api/v1/jobs',json=payload).status_code==409
    assert c.post('/api/v1/jobs',json={**payload,'refresh_card':True}).status_code==202
    assert calls==[False,True]

def test_ocr_progress_is_read_from_running_job(live_client,monkeypatch):
    c,rid,_,_=live_client
    jid='a'*32
    job={'id':jid,'record_id':rid,'action':'card_paid','status':'running','created_at':NOW.isoformat()}
    monkeypatch.setattr(module,'JOBS',{jid:job})
    module._save_job(job)
    (module.JOBS_ROOT/(jid+'.result.json')).write_text(json.dumps({'stage':'document_translation','document_progress':{'state':'ocr','page':2,'pages_total':5}}))
    assert c.get('/api/v1/jobs').json()[0]['document_progress']=={'state':'ocr','page':2,'pages_total':5}


def test_existing_ocr_document_exposes_schedule_without_paid_job(live_client):
    client,rid,_,root=live_client
    contents=b'%PDF-1.7\noriginal fixture\n';digest=hashlib.sha256(contents).hexdigest()
    bundle=root/digest;bundle.mkdir()
    (bundle/'original.pdf').write_bytes(contents)
    (bundle/'source_refs.json').write_text(json.dumps({'links':[{'record_id':rid,'document_url':'https://example.org/notice.pdf'}]}))
    (bundle/'extracted.json').write_text(json.dumps({'source_sha256':digest,'pages_total':1,'pages':[{'page':1,'complete':True,'method':'ocr','text':'Batas akhir pemasukan dokumen penawaran: 8 Juli 2025, 14:00 WIB.'}]}))
    result=client.get('/api/v1/tenders/'+rid+'/documents').json()
    assert result['document_schedule']['candidate']['deadline_date_proposed']=='2025-07-08'
    assert not result['document_schedule']['current_status_verified']
    assert client.get('/api/v1/jobs').json()==[]


def test_document_filter_precedes_pagination(monkeypatch):
    rows = [{"record_id": f"tender_{i:024x}", "record_type": "tender",
             "country": "BR", "title_original": f"Notice {i}", "docs_count": i % 2,
             "last_seen": "2026-12-01", "sales_status": "scope_review"} for i in range(60)]
    monkeypatch.setattr(module, "inventory", lambda: rows)
    client = TestClient(module.app)
    p1 = client.get("/api/v1/documents", params={"country":"BR","page":1,"page_size":25}).json()
    p2 = client.get("/api/v1/documents", params={"country":"BR","page":2,"page_size":25}).json()
    assert p1["total"] == p2["total"] == 30
    assert len(p1["items"]) == 25 and len(p2["items"]) == 5
    assert all(row["docs_count"] > 0 for row in p1["items"] + p2["items"])
    assert not ({r["record_id"] for r in p1["items"]} & {r["record_id"] for r in p2["items"]})


def test_automatic_collection_resolves_all_countries_on_server(live_client,monkeypatch):
    client,_,_,_=live_client
    captured={}
    def fake_run(job,req):
        captured.update(req.model_dump())
        module.LOCK.release()
    monkeypatch.setattr(module,'_run_job',fake_run)
    response=client.post('/api/v1/jobs',json={'action':'collect','automatic_collection':True,'countries':['BR'],'max_pages':1,'include_plans':False})
    assert response.status_code==202
    assert set(captured['countries'])==set(module.COUNTRIES)
    assert captured['max_pages']==15 and captured['lookback_days']==60
    assert captured['include_plans'] is True and captured['authorize_paid'] is False
    assert response.json()['sam_scope_start'] is None


def test_single_country_job_reaches_collector_with_automatic_profile(live_client, monkeypatch):
    from subprocess import CompletedProcess

    client, _, _, _ = live_client
    ran = []
    def run(argv, **kwargs):
        ran.append(argv)
        return CompletedProcess(argv, 0)
    monkeypatch.setattr(module.subprocess, 'run', run)

    job = client.post('/api/v1/jobs', json={'action':'collect','automatic_collection':True,
                                         'collection_country':'TH','collection_lookback_days':2,'countries':['BR','ID']})
    assert job.status_code == 202
    assert job.json()['countries'] == ['TH']
    argv, = ran
    assert argv[argv.index('--countries')+1:argv.index('--scope')] == ['TH']
    assert argv[argv.index('--automatic-country')+1] == 'TH'
    assert argv[argv.index('--automatic-lookback-days')+1] == '2'
    assert argv[argv.index('--lookback-days')+1] == '2'
    assert '--automatic' in argv and '--include-plans' in argv and '--authorize-paid' not in argv


def test_sam_attempt_survives_a_later_run_for_another_country(live_client, monkeypatch, tmp_path):
    from integration.source_health import save_source_health, summarize

    client, _, _, _ = live_client
    monkeypatch.setattr(module, 'REPORTS', tmp_path)
    monkeypatch.delenv('SAM_API_KEY', raising=False)
    monkeypatch.setenv('SAM_GOV_API_KEY', 'test-only')
    save_source_health(tmp_path, summarize([{'source_id':'us_sam','country':'US','status':'skipped',
        'report_error':'automatic_sam_batch_already_attempted_today','checked_at':NOW.isoformat()}]))
    save_source_health(tmp_path, summarize([{'source_id':'th_mea','country':'TH','status':'timeout',
        'checked_at':NOW.isoformat()}]))
    countries = client.get('/api/v1/sources').json()['countries']
    usa = next(country for country in countries if country['code'] == 'US')
    sam = next(row for row in usa['latest'] if row and row['source_id'] == 'us_sam')
    assert sam['report_error'] == 'automatic_sam_batch_already_attempted_today'
    assert sam['status'] == 'skipped'
    assert client.get('/api/v1/health').json()['keys_configured']['SAM_API_KEY'] is True


def test_saved_document_schedule_updates_list_and_is_bound_to_source_revision(live_client):
    client, rid, database, _ = live_client
    before = client.get('/api/v1/tenders/'+rid).json()
    quote = 'Batas akhir pemasukan dokumen penawaran: 8 Juli 2025, 14:00 WIB.'
    from agent.temporal_reasoning import deterministic, summarize
    document = {'url':'https://example.org/notice.pdf','source_sha256':'a'*64,
                'pages':[{'page':1,'complete':True,'text':quote,'method':'ocr'}]}
    schedule = summarize(deterministic([document]))
    with UnifiedRegistry(database) as reg:
        reg.store_research(rid,'document_schedule','observed',{'source_revision':'older',**schedule},[])
    stale = client.get('/api/v1/tenders/'+rid).json()['row']
    assert stale['deadline_display_origin'] != 'document'
    with UnifiedRegistry(database) as reg:
        reg.store_research(rid,'document_schedule','observed',{'source_revision':before['revision_hash'],**schedule},[])
    rows = client.get('/api/v1/tenders',params={'date_from':'2025-07-08','date_to':'2025-07-08'}).json()['items']
    row = next(row for row in rows if row['record_id'] == rid)
    assert row['deadline_display_date'] == '2025-07-08'
    assert row['deadline_display_elapsed'] is True
    assert row['deadline_display_status'] == 'document_date_current_unverified'
    assert row['central_decision'] == before['row']['central_decision']
