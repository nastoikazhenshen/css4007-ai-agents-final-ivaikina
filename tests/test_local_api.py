"""HTTP integration tests use fixture tenders in isolated temporary SQLite only.

Never confuse these synthetic/archival tests with live country source evidence.
"""
from __future__ import annotations

import hashlib
import json
import sqlite3
from datetime import datetime, timedelta, timezone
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


def test_current_official_notice_upgrades_ais_relevance_in_list_and_card(tmp_path, monkeypatch):
    from agent.card_presentation import revision
    from agent.notice_details import world_bank_url

    database = tmp_path / 'registry.sqlite3'
    monkeypatch.setattr(module, 'DB_PATH', database)
    run = json.loads((ROOT / 'collectors/fixtures/runs/tr_world_bank.json').read_text(encoding='utf-8'))
    notice = run['tenders'][0]
    notice.update(source_tender_id='OP00486054', title_original='400/154/33 kV Bayramiç Havza Substation',
                  description_original='Invitation for bids for the substation.',
                  tender_url='https://projects.worldbank.org/en/projects-operations/procurement-detail/OP00486054')
    url, identifier = world_bank_url(run['source_id'], notice['tender_url'], notice['source_tender_id'])
    with UnifiedRegistry(database) as registry:
        assert registry.ingest_run(run, now=NOW)['valid'] == 1
        original = registry.inventory(now=NOW)[0]
        assert original['commercial_scope'] == 'review'
        record_id = original['record_id']
        source_revision = revision(registry.db, original)
        details = {'text': 'The contract covers the 400/154/33 kV Bayramiç Havza air-insulated substation. '
                           'The works include design and construction of the 400/154/33 kV Bayramiç Havza substation.',
                   'url': url, 'identifier': identifier, 'source_revision': source_revision}
        for offset, changed in enumerate(({'source_revision': 'stale'}, {'identifier': 'OP00999999'},
                                          {'url': 'https://unapproved.example/notice'})):
            registry.store_research(record_id, 'official_notice_details', 'observed', {**details, **changed}, [],
                                    now=NOW + timedelta(seconds=offset))
            assert registry.inventory(now=NOW)[0]['commercial_scope'] == 'review'
        registry.store_research(record_id, 'official_notice_details', 'observed', details, [],
                                now=NOW + timedelta(seconds=3))
        assert registry.inventory(now=NOW)[0]['description'] == original['description']

    client = TestClient(module.app)
    listing = client.get('/api/v1/tenders').json()['items'][0]
    card = client.get('/api/v1/tenders/' + record_id).json()['row']
    for row in (listing, card):
        assert row['commercial_scope'] == 'adjacent'
        assert row['commercial_category'] == 'ais_substation'
        assert row['sales_status'] == 'deadline_review'
        assert row['central_decision'] == original['central_decision']
        assert row['bid_deadline'] == original['bid_deadline']
        assert row['contacts'] == original['contacts']
    assert card['description'] == details['text']


@pytest.mark.parametrize(('source_id', 'country', 'project_id', 'source_url', 'file_url'), [
    ('us_caiso_plan', 'US', 'caiso_test', 'https://www.caiso.com/appendix.pdf', 'https://www.caiso.com/appendix.pdf'),
    ('ar_energia_plan', 'AR', 'argentina_test', 'https://www.argentina.gob.ar/node/508006', 'https://www.argentina.gob.ar/plan.pdf'),
    ('tr_wb_projects', 'TR', 'P123456', 'https://projects.worldbank.org/en/projects-operations/project-detail/P123456',
     'https://documents1.worldbank.org/plan.pdf'),
])
def test_planned_project_preparation_uses_source_files_without_creating_tender(live_client, monkeypatch, tmp_path,
                                                                          source_id, country, project_id, source_url, file_url):
    from types import SimpleNamespace
    from urllib.parse import parse_qs
    import fitz
    import httpx
    from agent.official_research import OfficialReader
    from collectors.planning.models import project
    from scripts.local_operator import prepare_documents

    client, tender_id, database, workbench = live_client
    plan = project({'source_id': source_id, 'country_code': country}, 'Regional 230 kV transmission line', source_url,
                   'Regional 230 kV transmission line\nDescription\nRebuild the overhead circuit.\nType\nReliability',
                   key=project_id, completion='2031', locator='PDF page 1')
    plan.pop('description_original')  # Legacy records already on the user's machine.
    with fitz.open() as pdf:
        pdf.new_page().insert_text((30, 50), 'Rebuild the overhead circuit. Expected in-service date: 2031.')
        content = pdf.tobytes()
    capture_root = tmp_path / 'captures'
    digest = hashlib.sha256(content).hexdigest()
    if source_id=='us_caiso_plan':
        path = capture_root / 'plans' / 'documents' / (digest + '.pdf')
        path.parent.mkdir(parents=True)
        path.write_bytes(content)
        plan['documents'] = [{'source_url': file_url, 'local_path': str(path), 'sha256': digest}]
    with UnifiedRegistry(database) as db:
        assert db.ingest_plan(plan) == 'inserted'
    requests = []

    def reply(request):
        if request.url.path=='/robots.txt':
            return httpx.Response(404)
        requests.append(str(request.url))
        if request.url.path == '/api/v3/wds':
            assert parse_qs(request.url.query.decode())['projectid'] == [project_id]
            return httpx.Response(200, json={'documents': {
                'match': {'projectid': project_id, 'pdfurl': file_url, 'display_title': 'Official project scope'},
                'other': {'projectid': 'P999999', 'pdfurl': 'https://documents1.worldbank.org/other.pdf'},
            }})
        if str(request.url) == file_url and source_id!='us_caiso_plan':
            return httpx.Response(200, content=content, headers={'Content-Type': 'application/pdf'})
        if str(request.url) == source_url and source_id=='ar_energia_plan':
            return httpx.Response(200, text=f'<html><main><a href="{file_url}">Project scope</a></main></html>',
                                  headers={'Content-Type': 'text/html'})
        raise AssertionError(f'unexpected request {request.url}')

    init = OfficialReader.__init__
    monkeypatch.setattr(OfficialReader, '__init__', lambda self, policy, **kw:
                        init(self, policy, client=httpx.Client(transport=httpx.MockTransport(reply)), **kw))
    monkeypatch.delenv('OPENROUTER_API_KEY', raising=False)
    base = '/api/v1/planned-projects/' + project_id
    original = client.get(base).json()['row']
    assert 'Rebuild the overhead circuit.' in original['description']
    assert original['planned_completion_text'] == '2031' and original['bid_deadline'] is None
    assert client.get(base + '/documents').json()['auto_prepare']
    report = {'records': []}
    prepare_documents(SimpleNamespace(record_id=project_id, is_project=True, db=database, captures=capture_root,
                     documents=workbench, out=tmp_path/'result.json'), report)
    assert report['status'] == 'success', report
    docs = client.get(base + '/documents').json()
    assert not docs['auto_prepare'] and 'document_schedule' not in docs
    assert [item['url'] for item in docs['official_documents']] == [file_url]
    assert [item['sha256'] for item in docs['local_prepared']] == [digest]
    assert client.get(f'{base}/documents/{digest}/original').content == content
    assert 'Rebuild the overhead circuit' in client.get(f'{base}/documents/{digest}/text?target=original').text
    assert client.get(f'/api/v1/tenders/{tender_id}/documents/{digest}/original').status_code == 404
    assert client.get(f'/api/v1/planned-projects/future_test_plan/documents/{digest}/original').status_code == 404
    assert client.get('/api/v1/dashboard/summary').json()['active'] == 0
    if source_id=='us_caiso_plan':
        assert not requests


def test_openrouter_probe_checks_translation_and_never_calls_without_key(live_client,monkeypatch):
    from agent.openrouter_client import Completion, FREE_MODELS, OpenRouterClient

    client,*_=live_client
    model=FREE_MODELS[0]
    calls=[]
    monkeypatch.setattr(OpenRouterClient,'catalog',lambda self:[{'id':model,'pricing':{'prompt':'0','completion':'0'}}])

    def complete(self,selected,messages,**kwargs):
        assert messages[-1]['content']=='Hola'
        calls.append(selected)
        return Completion(selected,{'content':'{"translation":"Hello"}'},'stop',{},0,0,'offline')

    monkeypatch.setattr(OpenRouterClient,'complete',complete)
    endpoint='/api/v1/providers/openrouter/check'
    monkeypatch.delenv('OPENROUTER_API_KEY',raising=False)
    assert client.post(endpoint).json()=={'status':'missing_key','models':[model]}
    assert calls==[]
    monkeypatch.setenv('OPENROUTER_API_KEY','offline-test-key')
    assert client.post(endpoint).json()=={'status':'ok','models':[model],'model':model}
    assert calls==[model]


def test_real_registry_api_preserves_plans_separate_and_read_only(live_client):
    client, rid, database, _ = live_client
    # Test fixture is stored in actual UnifiedRegistry tables, not mocked responses.
    before = database.read_bytes()
    summary = client.get("/api/v1/dashboard/summary")
    assert summary.status_code == 200
    assert summary.json()["tenders"] == 1
    assert summary.json()["planned_projects"] == 1
    assert summary.json()["active"] == 0
    assert client.get("/api/v1/tenders").json()["total"] == 0  # The archived fixture is an underground-only project.
    tender = client.get("/api/v1/tenders", params={"relevance":"all"}).json()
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
        annotate_row({'record_id': 'off-topic', 'record_type': 'tender',
                      'title_original': 'Rental of agricultural vehicles'}),
        annotate_row({'record_id': 'ambiguous-grid', 'record_type': 'tender',
                      'title_original': 'Reabilitação de alimentadores 13,8 kV'}),
    ]
    monkeypatch.setattr(module, 'inventory', lambda: rows)
    client = TestClient(module.app)
    shown = client.get('/api/v1/tenders').json()['items']
    assert {item['record_id']: item['commercial_scope'] for item in shown} == {'grid':'adjacent','ambiguous-grid':'adjacent'}
    excluded = client.get('/api/v1/tenders', params={'status': 'excluded'}).json()['items']
    assert [item['record_id'] for item in excluded] == ['lamps']
    outside = client.get('/api/v1/tenders', params={'relevance':'out_of_scope'}).json()['items']
    assert {item['record_id'] for item in outside} == {'lamps','off-topic'}
    assert client.get('/api/v1/tenders', params={'relevance':'all'}).json()['total'] == 4


def test_existing_indonesian_card_downloads_specification_linked_in_notice_pdf(tmp_path, monkeypatch):
    from types import SimpleNamespace
    import fitz
    import httpx
    from agent.card_presentation import revision
    from agent.official_research import OfficialReader
    from scripts.local_operator import prepare_documents

    run = json.loads((ROOT/'collectors/indonesia/fixtures/collector_runs/pln_batam.json').read_text())
    notice = next(row for row in run['tenders'] if row['source_tender_id']=='5bc1ca07119f888b6449d055')
    run['tenders'] = [notice]
    run['metrics']['records_emitted'] = 1
    announcement = notice['tender_url']
    attachment = 'https://www.plnbatam.com/download/specification'

    with fitz.open() as pdf:
        page = pdf.new_page()
        page.insert_text((40,60),'Official notice for the overhead transmission line bidding process.')
        page.insert_link({'kind':fitz.LINK_URI,'from':fitz.Rect(40,40,250,75),'uri':attachment})
        page.insert_link({'kind':fitz.LINK_URI,'from':fitz.Rect(40,80,250,110),'uri':'https://unrelated.example/file.pdf'})
        primary = pdf.tobytes()
    with fitz.open() as pdf:
        pdf.new_page().insert_text((40,60),'Technical specification for insulators for overhead transmission lines.')
        specification = pdf.tobytes()

    def reply(request):
        if request.url.path=='/robots.txt':
            return httpx.Response(404)
        content = {announcement:primary,attachment:specification}[str(request.url)]
        return httpx.Response(200,content=content,headers={'content-type':'application/pdf'})

    init = OfficialReader.__init__
    monkeypatch.setattr(OfficialReader,'__init__',lambda self,policy,**kw:
                        init(self,policy,client=httpx.Client(transport=httpx.MockTransport(reply)),**kw))
    monkeypatch.delenv('OPENROUTER_API_KEY',raising=False)
    db,workbench=tmp_path/'registry.sqlite3',tmp_path/'workbench'
    monkeypatch.setattr(module,'DB_PATH',db)
    monkeypatch.setattr(module,'WORKBENCH',workbench)
    with UnifiedRegistry(db) as reg:
        assert reg.ingest_run(run,now=NOW)['valid']==1
        row = reg.inventory(now=NOW)[0]
        rid = row['record_id']
        reg.store_research(rid,'official_notice_details','observed',
                           {'source_revision':revision(reg.db,row),'documents':[]},[])

    client=TestClient(module.app)
    base='/api/v1/tenders/'+rid+'/documents'
    assert client.get(base).json()['auto_prepare']
    prepare_documents(SimpleNamespace(record_id=rid,db=db,captures=tmp_path/'captures',
        documents=workbench,out=tmp_path/'report.json'),{'records':[]})
    result=client.get(base).json()
    assert not result['auto_prepare']
    assert {d['url'] for d in result['official_documents']}=={announcement,attachment}
    files={d['source_url']:d for d in result['local_prepared']}
    assert files[attachment]['extraction_complete']
    assert client.get(f"{base}/{files[attachment]['sha256']}/original").content==specification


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
        for _ in range(99):
            page = pdf.new_page()
            page.insert_text((40, 60), 'Bases de la convocatoria y requisitos tecnicos')
        page = pdf.new_page()
        page.insert_text((40, 60), '\n'.join([
            '1.2. ENTIDAD CONTRATANTE',
            'Domicilio legal: Avenida principal, bloque A, lote 11',
            'Municipalidad - Oficina de Logistica',
            'Telefono: 073-306053',
            'Correo electronico: oficina@example.test',
            '1.3. OBJETO DE LA CONVOCATORIA',
            'Presentación de ofertas: 28/12/2026 23:59',
        ]))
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
    assert not found['auto_prepare'] and found['local_prepared'][0]['pages_processed'] == 100
    assert found['official_documents'][0]['url'] == attachment
    assert client.get(base).json()['row']['official_reference'] == notice['source_tender_id']
    contacts = client.get(base).json()['row']['contacts']
    contact = next(c for c in contacts if c.get('email') == 'procurement@example.test')
    assert contact['email'] == 'procurement@example.test' and contact['evidence_location'] == 'Page 1'
    assert contact['evidence_url'] == 'https://prod1.seace.gob.pe/get/123' and not contact['verified']
    assert 'procurement@example.test' in contact['original_excerpt']
    assert contacts[0]['email'] == 'oficina@example.test'
    assert all(c['evidence_location'] == 'Page 101' and not c['verified'] for c in contacts[:2])
    assert contacts[1]['phone'] == '073-306053'
    assert found['document_schedule']['candidate']['deadline_date_proposed'] == '2026-12-28'
    assert found['document_schedule']['candidate']['page'] == 101
    assert file_url in requests and not any('unrelated.example' in target for target in requests)


def test_saved_seace_attachments_download_even_when_oece_record_is_unavailable(tmp_path, monkeypatch):
    from types import SimpleNamespace
    import fitz
    import httpx
    from agent.card_presentation import revision
    from agent.official_research import OfficialReader
    from scripts.local_operator import prepare_documents

    run=json.loads((ROOT/'collectors/fixtures/runs/pe_oece.json').read_text())
    notice=run['tenders'][0]
    notice['title_original']='Supply of LED lamps for the school stadium'
    notice['description_original']=notice['title_original']
    endpoint='https://prod1.seace.gob.pe/SeaceWeb-PRO/SdescargarArchivoAlfresco?fileCode='
    specification=endpoint+'00000000-0000-4000-8000-000000000001'
    report_url=endpoint+'00000000-0000-4000-8000-000000000002'
    saved_documents=[
        {'title':'Bases Administrativas','url':specification,'kind':'other'},
        {'title':'Informe que sustenta la declaratoria de Desierto','url':report_url,'kind':'other'},
    ]
    with fitz.open() as pdf:
        pdf.new_page().insert_text((40,60),'Bases administrativas para la convocatoria del proceso.')
        content=pdf.tobytes()
    requests=[]

    def reply(request):
        url=str(request.url)
        if request.url.path=='/robots.txt':
            return httpx.Response(404)
        requests.append(url)
        if url==specification:
            return httpx.Response(200,content=content,headers={'content-type':'application/octet-stream',
                                  'content-disposition':'attachment; filename="Bases Administrativas.pdf"'})
        if url==report_url:
            return httpx.Response(403)
        if url==notice['tender_url']:
            return httpx.Response(503)
        raise AssertionError(url)

    init=OfficialReader.__init__
    monkeypatch.setattr(OfficialReader,'__init__',lambda self,policy,**kw:
                        init(self,policy,client=httpx.Client(transport=httpx.MockTransport(reply)),**kw))
    monkeypatch.delenv('OPENROUTER_API_KEY',raising=False)
    db,workbench=tmp_path/'registry.sqlite3',tmp_path/'workbench'
    monkeypatch.setattr(module,'DB_PATH',db)
    monkeypatch.setattr(module,'WORKBENCH',workbench)
    with UnifiedRegistry(db) as reg:
        assert reg.ingest_run(run,now=NOW)['valid']==1
        row=reg.inventory(now=NOW)[0]
        assert row['commercial_scope']=='out_of_scope'
        rid=row['record_id']
        reg.store_research(rid,'official_notice_details','observed',
                           {'source_revision':revision(reg.db,row),'documents':saved_documents},[])

    client=TestClient(module.app)
    base='/api/v1/tenders/'+rid+'/documents'
    assert client.get(base).json()['auto_prepare']
    result={'records':[]}
    prepare_documents(SimpleNamespace(record_id=rid,db=db,captures=tmp_path/'captures',
        documents=workbench,out=tmp_path/'report.json'),result)
    response=client.get(base).json()
    assert not response['auto_prepare']
    assert result['document_progress']['state']=='partial'
    states={item['url']:item['download_error'] for item in response['official_documents']}
    assert states=={specification:None,report_url:'access_restricted'}
    assert len(response['local_prepared'])==1
    digest=response['local_prepared'][0]['sha256']
    assert client.get(f'{base}/{digest}/original').content==content
    assert 'Bases administrativas' in client.get(f'{base}/{digest}/text?target=original').text
    assert specification in requests and report_url in requests


@pytest.mark.parametrize('source_id', ['br_pncp', 'br_compras'])
def test_saved_pncp_tender_discovers_missing_index_files_and_translates_both_languages(tmp_path, monkeypatch, source_id):
    from types import SimpleNamespace
    import fitz
    import httpx
    from agent.official_research import OfficialReader
    from agent.openrouter_client import Completion, ProviderError
    from collectors.brazil.pncp import parse
    from collectors.common.config import load
    from scripts import local_operator

    run = json.loads((ROOT/f'collectors/fixtures/runs/{source_id}.json').read_text())
    item = {'numeroControlePNCP':'12345678000190-1-000002/2026', 'anoCompra':2026,
            'sequencialCompra':2, 'orgaoEntidade':{'cnpj':'12345678000190','razaoSocial':'Utility'},
            'objetoCompra':'Reconstrução da linha aérea de transmissão 220 kV'}
    notice = parse(load(source_id),item,NOW.isoformat())
    run['tenders'] = [notice]
    index_url = 'https://pncp.gov.br/api/pncp/v1/orgaos/12345678000190/compras/2026/2/arquivos'
    with fitz.open() as pdf:
        pdf.new_page().insert_text((40,60),'Reconstrução da linha aérea de transmissão com tensão nominal de 220 kV.')
        document = pdf.tobytes()
    requests = []

    def reply(request):
        url = str(request.url)
        requests.append(url)
        if request.url.path=='/robots.txt':return httpx.Response(404)
        if url==index_url:return httpx.Response(200,json=[{'titulo':'Edital','sequencialDocumento':1}])
        if url==index_url+'/1':return httpx.Response(200,content=document,headers={'Content-Type':'application/pdf'})
        if url==notice['tender_url']:return httpx.Response(200,json=item)
        return httpx.Response(404)

    init = OfficialReader.__init__
    monkeypatch.setattr(OfficialReader,'__init__',lambda self,policy,**kw:
                        init(self,policy,client=httpx.Client(transport=httpx.MockTransport(reply)),**kw))
    monkeypatch.setenv('OPENROUTER_API_KEY','offline-test')
    calls = []

    class FreeProvider:
        def __init__(self, **_): pass
        def complete(self, model, messages, *, response_schema, **_):
            if 'translation' not in response_schema['properties']:
                return Completion(model,{'content':'{"findings":[]}'},'stop',{},0,0,'offline')
            calls.append(model)
            if model==local_operator.FREE_MODELS[0]:raise ProviderError('OpenRouter HTTP 429')
            translation = 'Rebuild the 220 kV overhead transmission line.' if 'English' in messages[0]['content'] else 'Реконструкция воздушной ЛЭП 220 кВ.'
            return Completion(model,{'content':json.dumps({'translation':translation})},'stop',{},0,0,'offline')

    monkeypatch.setattr(local_operator,'OpenRouterClient',FreeProvider)
    db,workbench=tmp_path/'registry.sqlite3',tmp_path/'workbench'
    monkeypatch.setattr(module,'DB_PATH',db)
    monkeypatch.setattr(module,'WORKBENCH',workbench)
    with UnifiedRegistry(db) as reg:
        assert reg.ingest_run(run,now=NOW)['valid']==1
        row=reg.inventory(now=NOW)[0]
        from agent.card_presentation import revision
        reg.store_research(row['record_id'],'official_notice_details','observed',{'source_revision':revision(reg.db,row)},[])
    rid=row['record_id']
    client=TestClient(module.app)
    base='/api/v1/tenders/'+rid+'/documents'
    assert client.get(base).json()['auto_prepare']
    report={'records':[]}
    local_operator.prepare_documents(SimpleNamespace(record_id=rid,db=db,captures=tmp_path/'captures',
        documents=workbench,out=tmp_path/'report.json'),report)
    response=client.get(base).json()
    assert not response['auto_prepare']
    assert response['official_documents'][0]['url']==index_url+'/1'
    entry=response['local_prepared'][0]
    assert entry['translation_status']==entry['translation_status_en']=='completed_unverified'
    assert 'воздушной' in client.get(f"{base}/{entry['sha256']}/text?target=ru").json()['data']['pages'][0]['translation']
    assert index_url in requests and index_url+'/1' in requests and len(calls)==3


@pytest.mark.parametrize('is_project',[False,True])
def test_old_turkish_ocr_can_translate_both_languages_without_paid_key(live_client, tmp_path, monkeypatch, is_project):
    from types import SimpleNamespace
    from agent.document_workbench import VERSION
    from agent.openrouter_client import Completion
    from scripts import local_operator

    client,rid,database,workbench=live_client
    source_url='https://example.org/source.pdf'
    if is_project:
        from collectors.planning.models import project
        rid='turkish_plan_ocr'
        source_url='https://www.sbb.gov.tr/source.pdf'
        with UnifiedRegistry(database) as registry:
            registry.ingest_plan(project({'country_code':'TR','source_id':'tr_sbb_plan'},'Power line project',
                                         source_url,'',key=rid))
    record_key='plan_'+rid if is_project else rid
    original=b'%PDF-1.7\nSynthetic historical OCR fixture'
    digest=hashlib.sha256(original).hexdigest()
    bundle=workbench/digest
    bundle.mkdir()
    (bundle/'original.pdf').write_bytes(original)
    (bundle/'source_refs.json').write_text(json.dumps({'links':[{'record_id':record_key,'document_url':source_url}]}))
    turkish='İstekli, organizasyon yapısı ve personel sayısını içeren listeyi sunacaktır.'
    (bundle/'extracted.json').write_text(json.dumps({'version':VERSION,'source_sha256':digest,'pages_total':1,
        'extraction_complete':True,'issues':[],'pages':[{'page':1,'text':turkish,'complete':True,'method':'ocr','needs_review':True}]}))
    monkeypatch.delenv('OPENAI_API_KEY',raising=False)
    monkeypatch.setenv('OPENROUTER_API_KEY','offline-test')
    translations={'English':'The bidder will submit a list of its organisational structure and staff numbers.',
                  'Russian':'Участник представит список организационной структуры и численности персонала.'}
    seen=[]

    class FreeProvider:
        def __init__(self, **_): pass
        def complete(self,model,messages,**_):
            assert messages[1]['content']==turkish
            lang=next(language for language in translations if language in messages[0]['content'])
            seen.append(lang)
            return Completion(model,{'content':json.dumps({'translation':translations[lang]})},'stop',{},0,0,'offline')

    def run_job(job,req):
        try:
            result={'records':[]}
            local_operator.translate_document(SimpleNamespace(action=req.action,record_id=rid,digest=digest,target=req.target,
                authorize_paid=req.authorize_paid,is_project=req.is_project,db=database,documents=workbench,budget=tmp_path/'unused.sqlite3',
                out=tmp_path/'translation-progress.json'),result)
            assert result['status']=='success'
        finally:
            module.LOCK.release()

    monkeypatch.setattr(local_operator,'OpenRouterClient',FreeProvider)
    monkeypatch.setattr(module,'_run_job',run_job)
    job=client.post('/api/v1/jobs',json={'action':'translate_document_free','record_id':rid,'document_digest':digest,
                                       'target':'both','is_project':is_project})
    assert job.status_code==202 and not job.json()['paid_llm_enabled']
    for locale,language in {'en':'English','ru':'Russian'}.items():
        segment='planned-projects' if is_project else 'tenders'
        response=client.get(f'/api/v1/{segment}/{rid}/documents/{digest}/text?target={locale}').json()
        assert response['data']['pages'][0]['translation']==translations[language]
    assert seen==['English','Russian'] and not (tmp_path/'unused.sqlite3').exists()


def test_free_overview_uses_notice_when_no_document_is_available(live_client,monkeypatch,tmp_path):
    from types import SimpleNamespace
    import httpx
    from agent.official_research import OfficialReader
    from agent.openrouter_client import Completion
    from scripts import local_operator

    client,rid,database,root=live_client
    description='Primary and secondary distribution networks in Vice.'

    class Provider:
        def __init__(self,**_): pass
        def check(self,model): pass
        def complete(self,model,messages,*,response_schema,**_):
            if 'title_en' in response_schema['properties']:
                data={'title_en':'Distribution in Vice','description_en':description,'summary_en':'Distribution works',
                      'relevance_en':'Review required','technical_values':[]}
            else:
                data={'title_ru':'Распределительные сети в Висе','description_ru':'Первичные и вторичные сети',
                      'summary_ru':'Работы по электроснабжению','relevance_ru':'Требуется проверка'}
            return Completion(model,{'content':json.dumps(data)},'stop',{},0,0,'offline')

    original_fetch=local_operator.fetch_documents
    def before_download(*args,**kwargs):
        row=client.get('/api/v1/tenders/'+rid).json()['row']
        assert not row.get('presentation_ru')
        return original_fetch(*args,**kwargs)

    init=OfficialReader.__init__
    monkeypatch.setattr(OfficialReader,'__init__',lambda self,policy,**kw:
                         init(self,policy,client=httpx.Client(transport=httpx.MockTransport(lambda _:httpx.Response(404))),**kw))
    monkeypatch.setattr(local_operator,'fetch_documents',before_download)
    monkeypatch.setenv('OPENROUTER_API_KEY','offline-test')
    monkeypatch.setattr(local_operator,'OpenRouterClient',Provider)
    local_operator.prepare_documents(SimpleNamespace(record_id=rid,db=database,captures=tmp_path/'captures',
        documents=root,out=tmp_path/'overview.json'),{'records':[]})
    row=client.get('/api/v1/tenders/'+rid).json()['row']
    assert row['presentation_ru']['title_ru']=='Распределительные сети в Висе'
    assert row['presentation_en']['description_en']==description


def test_uploaded_document_runs_local_extraction_without_becoming_official_evidence(live_client,monkeypatch):
    import fitz
    from agent.document_intelligence import select_passages, validate_findings
    from agent.manual_documents import uploaded_analysis_documents

    client,rid,_,root=live_client
    monkeypatch.delenv('OPENROUTER_API_KEY',raising=False)
    base=f'/api/v1/tenders/{rid}/documents'
    before=client.get(base).json()
    phrase='Supply 120 glass insulators rated 160 kN'
    with fitz.open() as pdf:
        page=pdf.new_page()
        page.insert_text((40,60),phrase)
        page.insert_text((40,90),'Bid submission deadline 22 January 2030 at 12:00')
        page.insert_text((40,120),'Tender procurement contact: manual@example.test')
        original=pdf.tobytes()

    params={'filename':'Bases Administrativas.pdf'}
    headers={'content-type':'application/octet-stream','origin':'http://localhost:8000'}
    accepted=client.post(base+'/upload',params=params,headers=headers,content=original)
    assert accepted.status_code==202 and not accepted.json()['paid_llm_enabled']
    job=next(j for j in client.get('/api/v1/jobs').json() if j['id']==accepted.json()['id'])
    assert job['action']=='prepare_upload' and job['status']=='success',job
    response=client.get(base).json()
    [item]=response['local_prepared']
    assert item['uploaded_filename']==params['filename'] and item['source_url'] is None
    assert item['has_extracted_text'] and item['extraction_complete']
    assert response['official_documents']==before['official_documents']
    assert response['document_schedule']==before['document_schedule']
    assert response['uploaded_deadline']['deadline_date_proposed']=='2030-01-22'
    assert not response['uploaded_deadline']['current_status_verified']
    detail=client.get(f'/api/v1/tenders/{rid}').json()
    row=detail['row']
    assert all(c.get('email')!='manual@example.test' for c in row.get('contacts',[]))
    assert any(f['category']=='contact' and f['manual_upload'] and 'manual@example.test' in f['quote']
               for f in row['presentation_ru']['technical_analysis']['findings'])
    digest=item['sha256']
    [uploaded]=detail['uploaded_contacts']
    assert uploaded['email']=='manual@example.test' and uploaded['page']==1 and not uploaded['verified']
    assert uploaded['evidence_url']==response['uploaded_deadline']['source_url']==f'{base}/{digest}/original'
    assert client.get(f'{base}/{digest}/original').content==original
    assert phrase in client.get(f'{base}/{digest}/text?target=original').text
    assert client.get(f'/api/v1/tenders/tender_{"0"*24}/documents/{digest}/original').status_code==404
    assert client.post(base+'/upload', params=params, headers=headers, content=b'<html>not a file').status_code==415
    assert client.post(base+'/upload', params=params,headers={**headers,'origin':'https://example.test'},content=original).status_code==403

    passages,_=select_passages(uploaded_analysis_documents(root,rid))
    answers={'findings':[{'category':'product','value_ru':'120 изоляторов','passage_id':'p1','quote':phrase}]}
    findings,rejected=validate_findings(answers,passages)
    assert rejected==0 and findings[0]['manual_upload'] and findings[0]['url'] is None


def test_cached_official_pdf_contact_and_seace_calendar_reach_main_card(tmp_path, monkeypatch):
    import fitz
    from agent.card_presentation import revision, store
    from agent.document_intelligence import original_findings
    from agent.document_workbench import prepare_document, store_tender_binding

    db_path, root = tmp_path/'registry.sqlite3', tmp_path/'documents'
    monkeypatch.setattr(module, 'DB_PATH', db_path)
    monkeypatch.setattr(module, 'WORKBENCH', root)
    run = json.loads((ROOT/'collectors/fixtures/runs/pe_oece.json').read_text())
    url = 'https://prod1.seace.gob.pe/SeaceWeb-PRO/SdescargarArchivoAlfresco?fileCode=public-fixture'
    source = tmp_path/'bases.pdf'
    calendar = 'Según el cronograma de la ficha de selección de la convocatoria publicada en el SEACE.'
    with fitz.open() as pdf:
        page = pdf.new_page()
        page.insert_text((40, 50), 'Correo electrónico: logistica@example.test')
        page = pdf.new_page()
        page.insert_text((40, 50), calendar)
        page.insert_text((40, 75), 'Presentación de ofertas: 00:01 hasta las 23:59 (hora peruana).')
        pdf.save(source)
    original, bundle = prepare_document(source, root)
    with UnifiedRegistry(db_path) as db:
        assert db.ingest_run(run, now=NOW)['valid']==1
        row=db.inventory(now=NOW)[0]
        rid=row['record_id']
        store_tender_binding(bundle,rid,url)
        technical=original_findings([{**original,'url':url}])
        found=next(f for f in technical['findings'] if f['category']=='contact')
        technical['findings'].extend([
            {**found,'value_ru':'invented@example.test'},
            {**found,'value_ru':'unbound@example.test','quote':'Correo electrónico: unbound@example.test',
             'url':'https://unrelated.example/bases.pdf'},
        ])
        store(db.db,row,revision(db.db,row),{'technical_analysis':technical})

    client=TestClient(module.app)
    base='/api/v1/tenders/'+rid
    detail=client.get(base).json()
    [contact]=[c for c in detail['row']['contacts'] if c.get('email')]
    assert (contact['email'],contact['evidence_url'],contact['page'],contact['verified'])==(
        'logistica@example.test',url,1,False)
    assert not detail['uploaded_contacts']
    assert all(c.get('email') != contact['email'] for c in detail['canonical']['contacts'])
    result=client.get(base+'/documents').json()
    assert result['calendar_reference']=={'source_url':url,'page':2,'original_excerpt':calendar}
    assert not result['document_schedule']['candidate'] and not result['uploaded_deadline']


def test_batch_upload_prepares_three_formats_in_one_job(live_client,monkeypatch):
    from io import BytesIO
    from zipfile import ZipFile
    import fitz
    from openpyxl import Workbook

    client,rid,_,root=live_client
    monkeypatch.delenv('OPENROUTER_API_KEY',raising=False)
    monkeypatch.delenv('OPENAI_API_KEY',raising=False)
    base=f'/api/v1/tenders/{rid}/documents'
    with fitz.open() as pdf:
        pdf.new_page().insert_text((40,60),'Overhead transmission line rated at 115 kV.')
        original=pdf.tobytes()
    word=BytesIO()
    with ZipFile(word,'w') as archive:
        archive.writestr('word/document.xml','<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body><w:p><w:r><w:t>Supply 120 porcelain insulators for the overhead line.</w:t></w:r></w:p></w:body></w:document>')
    excel=BytesIO()
    book=Workbook()
    book.active.append(['Line accessories','Supply 60 units for this procurement'])
    book.save(excel)
    files=[('files',('Notice.pdf',original)),('files',('Requirements.docx',word.getvalue())),
           ('files',('Quantities.xlsx',excel.getvalue()))]
    invalid=client.post(base+'/upload',files=files[:1]+[('files',('broken.pdf',b'not a supported file'))])
    assert invalid.status_code==415 and not list((root/'.uploads'/rid).glob('*'))
    accepted=client.post(base+'/upload',files=files)
    assert accepted.status_code==202 and not accepted.json()['paid_llm_enabled']
    [job]=[item for item in client.get('/api/v1/jobs').json() if item['action']=='prepare_upload']
    assert job['status']=='success' and job['id']==accepted.json()['id']
    documents=client.get(base).json()['local_prepared']
    assert {item['uploaded_filename'] for item in documents}=={'Notice.pdf','Requirements.docx','Quantities.xlsx'}
    card=client.get(f'/api/v1/tenders/{rid}').json()['row']
    assert set(card['presentation_ru']['technical_analysis']['documents'])=={item['sha256'] for item in documents}
    assert not (root/'.uploads'/rid).exists() or not list((root/'.uploads'/rid).glob('*'))


def test_project_upload_reassesses_scope_and_labels_contact_and_date_as_leads(live_client, monkeypatch):
    import fitz
    from collectors.planning.models import project

    client, tender_id, database, _ = live_client
    monkeypatch.delenv('OPENROUTER_API_KEY', raising=False)
    monkeypatch.delenv('OPENAI_API_KEY', raising=False)
    item = project({'source_id': 'us_caiso_plan', 'country_code': 'US'}, 'Regional reliability program',
                   'https://www.caiso.com/projects', '', key='regional_reliability')
    with UnifiedRegistry(database) as db:
        assert db.ingest_plan(item) == 'inserted'
    base = '/api/v1/planned-projects/regional_reliability'
    assert client.get(base).json()['row']['sales_status'] == 'planned_review'
    files = []
    for title, lines in (
        ('Scope.pdf', 'Construction of the 230 kV overhead transmission line.\nProject contact: works@example.org.'),
        ('Dates.pdf', 'Planned commissioning: 2033.\nSubmission deadline: 25/12/2026.'),
    ):
        with fitz.open() as pdf:
            pdf.new_page().insert_text((35, 50), lines)
            files.append(('files', (title, pdf.tobytes())))
    accepted = client.post(base + '/documents/upload', files=files)
    assert accepted.status_code == 202 and not accepted.json()['paid_llm_enabled']
    response = client.get(base).json()
    row = response['row']
    assert row['commercial_scope'] == 'direct' and row['sales_status'] == 'planned_relevant'
    assert row['bid_deadline'] is None and row['planned_completion_text'] is None
    assert response['uploaded_contacts'][0]['email'] == 'works@example.org'
    assert not response['uploaded_contacts'][0]['verified']
    assert response['uploaded_contacts'][0]['evidence_url'].startswith(base + '/documents/')
    [milestone] = row['presentation_ru']['project_milestones']
    assert milestone['value'] == '2033' and milestone['manual_upload']
    docs = client.get(base + '/documents').json()
    assert 'document_schedule' not in docs
    assert {doc['uploaded_filename'] for doc in docs['local_prepared']} == {'Scope.pdf', 'Dates.pdf'}
    digest = docs['local_prepared'][0]['sha256']
    assert client.get(f"{base}/documents/{digest}/original").status_code == 200
    assert client.get(f"/api/v1/tenders/{tender_id}/documents/{digest}/original").status_code == 404
    assert any(row['record_id'] == item['project_key'] for row in client.get('/api/v1/documents').json()['items'])
    assert client.get(base + '/history').json()['deadline_reviews'] == []
    assert not client.get('/api/v1/tenders', params={'status':'active'}).json()['items']


def test_shared_plan_pdf_only_uses_the_original_quoted_project_block(tmp_path, monkeypatch):
    from types import SimpleNamespace
    import fitz
    from collectors.planning.models import project
    from scripts import local_operator

    first = ('Reconstruction of the 115 kV overhead transmission line.\n'
             'Expected in service date\n2034\nProject contact: north@example.org.')
    second = ('Another project: 400 kV transmission line construction.\n'
              'Expected in service date\n2040\nProject contact: south@example.org.')
    url = 'https://www.caiso.com/appendix.pdf'
    with fitz.open() as pdf:
        page = pdf.new_page()
        page.insert_text((35, 50), first)
        page.insert_text((35, 185), second)
        content = pdf.tobytes()
    digest = hashlib.sha256(content).hexdigest()
    capture_root = tmp_path / 'captures'
    original = capture_root / 'plans' / 'documents' / (digest + '.pdf')
    original.parent.mkdir(parents=True)
    original.write_bytes(content)
    database = tmp_path / 'registry.sqlite3'
    item = project({'source_id': 'us_caiso_plan', 'country_code': 'US'}, 'Northern system reinforcement',
                   url, first, key='northern', locator='PDF page 1; Name / Description')
    item['documents'] = [{'source_url': url, 'local_path': str(original), 'sha256': digest}]
    with UnifiedRegistry(database) as db:
        assert db.ingest_plan(item) == 'inserted'
    workbench = tmp_path / 'workbench'
    monkeypatch.setattr(module, 'DB_PATH', database)
    monkeypatch.setattr(module, 'WORKBENCH', workbench)
    monkeypatch.delenv('OPENROUTER_API_KEY', raising=False)
    args = SimpleNamespace(is_project=True, record_id='northern', db=database, captures=capture_root,
                           documents=workbench, out=tmp_path/'result.json')
    report = {'records': []}
    local_operator.prepare_documents(args, report)
    assert report['status'] == 'success', report
    client = TestClient(module.app)
    base = '/api/v1/planned-projects/northern'
    row = client.get(base).json()['row']
    assert row['planned_completion_text'] == '2034' and row['bid_deadline'] is None
    [contact] = row['contacts']
    assert contact['email'] == 'north@example.org' and contact['evidence_url'] == url and contact['page'] == 1
    presentation = row['presentation_ru']
    assert presentation['technical_analysis']['findings']
    assert '2040' not in json.dumps(presentation) and 'south@example.org' not in json.dumps(presentation)
    assert presentation['project_translatable_inputs'] == []
    # The official file is still available in full in the reader.
    assert 'south@example.org' in client.get(f'{base}/documents/{digest}/text?target=original').text


def test_opted_in_project_openai_review_uses_scoped_context_once(live_client, tmp_path, monkeypatch):
    from types import SimpleNamespace
    from agent.card_presentation import revision
    from scripts import local_operator

    _, _, database, workbench = live_client
    monkeypatch.setenv('OPENAI_API_KEY','offline-test')
    calls = []

    class Provider:
        def __init__(self, *args, **kwargs):
            assert kwargs['authorize_paid'] and kwargs['record_limit'] == local_operator.TENDER_LIMIT
            self.budget = SimpleNamespace(stopped=lambda:False, db=SimpleNamespace(close=lambda:None))

        def check_available(self):
            pass

    def graph(agent, canonical, model, **kwargs):
        assert canonical['not_an_open_tender'] and not kwargs['enable_network']
        assert kwargs['document_context'] == evidence and kwargs['documents'] == {}
        calls.append(kwargs['research_goal'])
        return {'status':'completed','research_evidence':[]}

    monkeypatch.setattr(local_operator, 'ReleasePaidProvider', Provider)
    monkeypatch.setattr(local_operator, 'budget_public', lambda *args: {
        'stop_reason':None, 'remaining_reserved_budget_usd':5, 'tender_reserved_usd':0, 'per_tender_limit_usd':.05,
    })
    monkeypatch.setattr(local_operator, 'run_research_graph', graph)
    monkeypatch.setattr(local_operator, 'save_display_card', lambda *args, **kwargs:None)
    monkeypatch.setattr(local_operator, 'analyze_prepared_documents', lambda *args, **kwargs:None)
    args = SimpleNamespace(budget=tmp_path/'unused.sqlite3', documents=workbench, reports=tmp_path,
                           captures=tmp_path/'captures', out=tmp_path/'report.json')
    evidence = [{'excerpt':'Design a 230 kV overhead line.', 'location':'page 4'}]
    errors = []
    with UnifiedRegistry(database) as registry:
        key = 'plan_future_test_plan'
        row = registry.inventory(record_ids=(key,))[0]
        rev = revision(registry.db,row)
        presentation = {'document_context_hash':'known-document-evidence'}
        for _ in range(2):
            local_operator.run_prepared_openai_review(args, {}, registry, row, rev, registry.get(key),
                presentation, [], {}, evidence, lambda *error:errors.append(error))
        assert not errors and len(calls) == 1
        assert presentation['openai_document_review_status'] == 'completed'
        assert registry.last_research(key)[0]['tool'] == 'local_orchestrator'
    assert not (tmp_path/'unused.sqlite3').exists()


def test_refresh_visible_excerpts_uses_saved_quote_and_only_requested_locale(live_client,monkeypatch,tmp_path):
    from types import SimpleNamespace
    from agent.card_presentation import revision,store
    from agent.openrouter_client import Completion
    from scripts import local_operator

    client,rid,db,root=live_client
    quote='Instalación y puesta en servicio de la red de media tensión.'
    with UnifiedRegistry(db) as registry:
        row=registry.inventory(record_ids=(rid,))[0]
        store(registry.db,row,revision(registry.db,row),{'technical_analysis':{
            'findings':[{'quote':quote,'page':18,'category':'technical','value_ru':quote}]}})
    calls=[]

    class Provider:
        def complete(self,model,messages,**kwargs):
            assert 'English' in messages[0]['content']
            supplied=json.loads(messages[1]['content'])
            calls.extend(supplied.values())
            translated={key:'Installation and commissioning of the medium-voltage network.'
                        for key,value in supplied.items() if value==quote}
            return Completion(model,{'content':json.dumps(translated)},'stop',{},0,0,'offline')

    monkeypatch.setattr(local_operator,'free_card_client',Provider)
    args=SimpleNamespace(record_id=rid,db=db,documents=root,out=tmp_path/'display.json',target='en',authorize_paid=False)
    report={'records':[]}
    local_operator.translate_card_display(args,report)
    assert report['status']=='success' and quote in calls
    stored=client.get(f'/api/v1/tenders/{rid}').json()['row']['presentation_ru']
    assert stored['display_translations']['snippets'][quote]=={'en':'Installation and commissioning of the medium-voltage network.'}
    assert stored['technical_analysis']['findings'][0]['page']==18


def test_upload_preparation_translates_both_languages_when_free_provider_is_configured(live_client,monkeypatch,tmp_path):
    from types import SimpleNamespace
    import fitz
    from agent.manual_documents import stage_upload
    from agent.openrouter_client import Completion
    from scripts import local_operator

    client,rid,database,root=live_client
    translations={'English':'Supply the insulators for the transmission line.',
                  'Russian':'Поставка изоляторов для линии электропередачи.'}

    class Provider:
        def __init__(self, **_): pass

        def complete(self,model,messages,**_):
            language=next(lang for lang in translations if lang in messages[0]['content'])
            return Completion(model,{'content':json.dumps({'translation':translations[language]})},'stop',{},0,0,'offline')

    monkeypatch.setenv('OPENROUTER_API_KEY','offline-test')
    monkeypatch.setattr(local_operator,'OpenRouterClient',Provider)
    with fitz.open() as pdf:
        pdf.new_page().insert_text((40,60),'Suministro de aisladores para la linea de transmision.')
        digest=stage_upload(root,rid,'bases.pdf',pdf.tobytes())
    args=SimpleNamespace(action='prepare_upload',record_id=rid,digest=digest,db=database,documents=root,
                         out=tmp_path/'upload-progress.json',budget=tmp_path/'unused.sqlite3')
    report={'records':[]}
    local_operator.prepare_upload(args,report)
    assert report['status']=='success',report
    base=f'/api/v1/tenders/{rid}/documents/{digest}/text'
    for locale,language in {'en':'English','ru':'Russian'}.items():
        pages=client.get(f'{base}?target={locale}').json()['data']['pages']
        assert pages[0]['translation']==translations[language]
    assert not args.budget.exists()


@pytest.mark.parametrize('manual,automatic_openai',[(False,False),(True,False),(True,True)],
                         ids=['official-download','manual-upload','late-upload-openai'])
def test_thai_document_reassesses_card_and_list_after_translation(live_client,monkeypatch,tmp_path,manual,automatic_openai):
    from io import BytesIO
    from types import SimpleNamespace
    import zipfile
    import httpx
    from agent.official_research import OfficialReader
    from agent.openrouter_client import Completion
    from scripts import local_operator

    client,_,db,workbench=live_client
    official='https://procurement.mea.or.th/Procurement/Detail/test-115'
    attachment='https://procurement.mea.or.th/Procurement/Files/test-115.docx'
    original='ประกวดราคาจ้างก่อสร้างสายส่งระบบ ๑๑๕ เควี ในจังหวัดสงขลา'
    english='Construction of a 115 kV transmission line in Songkhla.'
    russian='Строительство линии электропередачи 115 кВ в Сонгкхле.'
    run=json.loads((ROOT/'collectors/fixtures/runs/th_mea_synthetic.json').read_text())
    notice=run['tenders'][0]
    notice.update(tender_url=official,title_original='ประกาศเชิญชวน (e-bidding)',description_original='ประกาศประกวดราคา')
    with UnifiedRegistry(db) as registry:
        assert registry.ingest_run(run,now=NOW)['valid']==1
        rid=next(row['record_id'] for row in registry.inventory(now=NOW) if row['country']=='TH')
    base='/api/v1/tenders/'+rid
    initial=client.get(base).json()['row']
    assert initial['commercial_scope'] not in ('direct','adjacent')

    file=BytesIO()
    xml='<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
    with zipfile.ZipFile(file,'w') as archive:
        archive.writestr('word/document.xml',xml+f'<w:body><w:p><w:r><w:t>{original}</w:t></w:r></w:p></w:body></w:document>')

    def respond(request):
        if str(request.url)==official:
            page='ประกาศประกวดราคา' if manual else f'<a href="{attachment}">Procurement specification</a>'
            return httpx.Response(200,text=page,
                                  headers={'content-type':'text/html'})
        if str(request.url)==attachment:
            return httpx.Response(200,content=file.getvalue(),headers={'content-type':'application/octet-stream'})
        return httpx.Response(404)

    init=OfficialReader.__init__
    monkeypatch.setattr(OfficialReader,'__init__',lambda self,policy,**kw:
                         init(self,policy,client=httpx.Client(transport=httpx.MockTransport(respond)),**kw))
    operations=[]

    class Provider:
        def __init__(self,**_): pass
        def check(self,model): pass

        def complete(self,model,messages,*,response_schema,**_):
            fields=response_schema['properties']
            if 'translation' in fields:
                operations.append('translation')
                if not manual and len(operations)==1:
                    result={'translation':original}
                else:
                    result={'translation':english if 'English' in messages[0]['content'] else russian}
            elif 'findings' in fields:
                operations.append('technical')
                rows=json.loads(messages[1]['content'])
                passage=next(row for row in rows if original in row['text'])
                assert passage['page_translation']==english
                result={'findings':[{'category':'technical','value_ru':'ЛЭП 115 кВ','passage_id':passage['id'],'quote':original}]}
            elif 'title_ru' in fields:
                excerpts=json.loads(messages[1]['content'])['original_excerpts']
                operations.append('grounded' if excerpts else 'metadata')
                if excerpts:
                    assert excerpts[0]['translation']==english and original in excerpts[0]['excerpt']
                result={'title_ru':'Объявление о закупке','description_ru':russian if excerpts else 'Электронные торги.',
                        'summary_ru':russian if excerpts else 'Общее объявление.',
                        'relevance_ru':'Подходит, работы на ЛЭП 115 кВ.' if excerpts else 'Требуется проверка.'}
            else:
                source=json.loads(messages[1]['content'])
                grounded='115' in source['summary_ru']
                result={'title_en':'Procurement notice','description_en':english if grounded else 'Electronic bidding.',
                        'summary_en':english if grounded else 'General notice.',
                        'relevance_en':'Relevant, work on a 115 kV line.' if grounded else 'Review needed.',
                        'technical_values':['115 kV' for _ in source['technical_values']]}
            return Completion(model,{'content':json.dumps(result)},'stop',{},0,0,'offline')

    monkeypatch.setenv('OPENROUTER_API_KEY','offline-test')
    monkeypatch.setattr(local_operator,'OpenRouterClient',Provider)
    args=SimpleNamespace(record_id=rid,db=db,captures=tmp_path/'captures',documents=workbench,out=tmp_path/'report.json',
                         reports=tmp_path/'reports',budget=tmp_path/'paid.sqlite3',authorize_paid=automatic_openai)
    if automatic_openai:
        monkeypatch.setenv('OPENAI_API_KEY','offline-test')

        class PaidProvider(Provider):
            def __init__(self,path,*,authorize_paid,record_id,record_limit):
                assert authorize_paid and record_id==rid and record_limit=='0.05'
                self.budget=SimpleNamespace(stopped=lambda:False,db=SimpleNamespace(close=lambda:None))

            def check_available(self): pass

            def complete(self,model,messages,*,response_schema,**kwargs):
                assert model==local_operator.MODEL and 'translation' not in response_schema['properties']
                return super().complete(model,messages,response_schema=response_schema,**kwargs)

        def graph(agent,record,model,*,document_context,**kwargs):
            assert isinstance(agent.client,PaidProvider) and model==local_operator.MODEL
            assert operations==['metadata','translation','translation']
            assert original in document_context[0]['excerpt'] and document_context[0]['translation']==english
            operations.append('openai_graph')
            return {'status':'completed','research_evidence':[]}

        monkeypatch.setattr(local_operator,'ReleasePaidProvider',PaidProvider)
        monkeypatch.setattr(local_operator,'run_research_graph',graph)
        local_operator.prepare_documents(args,{'records':[]})
        assert operations==['metadata']
    if manual:
        from agent.manual_documents import stage_upload
        args.digest=stage_upload(workbench,rid,'works.docx',file.getvalue())
        local_operator.prepare_upload(args,{'records':[]})
        if automatic_openai:
            args.digest=stage_upload(workbench,rid,'works.docx',file.getvalue())
            local_operator.prepare_upload(args,{'records':[]})
    else:
        local_operator.prepare_documents(args,{'records':[]})
    assert operations==(['metadata'] if automatic_openai else [])+['translation']*(2 if manual else 3)+(
        ['openai_graph'] if automatic_openai else [])+['technical','grounded']
    card=client.get(base).json()['row']
    assert card['commercial_scope']=='adjacent' and card['central_decision']==initial['central_decision']
    assert card['deadline_current_verified']==initial['deadline_current_verified']
    assert card['presentation_en']['summary_en']==english
    assert card['presentation_en']['description_en']==english
    saved=card['presentation_ru']
    assert saved['document_assessment']['manual_upload']==manual
    assert saved['document_assessment']['quote']==original and saved['document_assessment']['page']==1
    assert saved['document_overview_hash']==saved['document_context_hash']
    if automatic_openai:
        assert saved['openai_document_review_hash']==saved['document_context_hash']
    assert saved['technical_analysis']['findings'][0]['value_ru']=='ЛЭП 115 кВ'
    assert next(row for row in client.get('/api/v1/tenders?relevance=all').json()['items'] if row['record_id']==rid)['commercial_scope']=='adjacent'
    [doc]=client.get(base+'/documents').json()['local_prepared']
    assert doc['translation_status']==doc['translation_status_en']=='completed_unverified'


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
    assert c.get('/api/v1/tenders',params={'status':'active'}).json()['total']==0
    path='/api/v1/records/'+rid+'/operator-state'
    assert c.post(path,json={'viewed':True,'shortlisted':True}).status_code==200
    row=c.get('/api/v1/tenders/'+rid).json()['row']
    assert row['viewed_at'] and row['shortlisted']
    assert row['central_decision']==before
    active=c.get('/api/v1/tenders',params={'status':'active'}).json()
    assert [item['record_id'] for item in active['items']]==[rid]
    assert active['items'][0]['shortlisted']
    assert c.get('/api/v1/tenders').json()['items'][0]['shortlisted']
    summary=c.get('/api/v1/dashboard/summary').json()
    assert summary['active']==0 and summary['active_worklist']==1
    assert c.get('/api/v1/shortlist').json()['total']==1
    assert c.post('/api/v1/records/future_test_plan/operator-state',json={'is_project':True,'shortlisted':True}).status_code==200
    assert c.get('/api/v1/shortlist').json()['total']==2
    assert c.get('/api/v1/tenders',params={'status':'active'}).json()['total']==1
    assert c.post(path,json={'shortlisted':False}).status_code==200
    assert c.get('/api/v1/shortlist').json()['total']==1
    assert c.get('/api/v1/tenders',params={'status':'active'}).json()['total']==0
    assert c.get('/api/v1/tenders/'+rid).json()['row']['viewed_at']


def test_active_view_combines_verified_and_shortlisted_once_before_paging(monkeypatch):
    rows=[
        {'record_id':'verified','record_type':'tender','central_decision':'active','commercial_scope':'direct'},
        {'record_id':'both','record_type':'tender','central_decision':'active','commercial_scope':'direct','shortlisted':True},
        {'record_id':'selected','record_type':'tender','central_decision':'history','commercial_scope':'out_of_scope','shortlisted':True},
        {'record_id':'pending','record_type':'tender','central_decision':'pending_verification','commercial_scope':'direct'},
        {'record_id':'plan','record_type':'planned_project','shortlisted':True},
    ]
    monkeypatch.setattr(module,'inventory',lambda:rows)
    client=TestClient(module.app)
    first=client.get('/api/v1/tenders',params={'status':'active','page_size':2}).json()
    second=client.get('/api/v1/tenders',params={'status':'active','page_size':2,'page':2}).json()
    assert first['total']==second['total']==3
    assert {row['record_id'] for row in first['items']}=={'both','selected'}
    assert [row['record_id'] for row in second['items']]==['verified']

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


def test_retrieved_deadline_is_rechecked_on_its_original_pdf_page(live_client,tmp_path):
    import fitz
    from agent.card_presentation import revision, store
    from agent.document_workbench import prepare_pdf, store_tender_binding

    client,rid,db_path,root=live_client
    url='https://www.plnbatam.com/official-bid-document.pdf'
    source=tmp_path/'notice.pdf'
    quote='Bid submission deadline: 22 January 2030 at 12:00.'
    with fitz.open() as pdf:
        pdf.new_page().insert_text((40,50),'Invitation to bid for construction of a power line.')
        pdf.new_page().insert_text((40,50),quote)
        pdf.save(source)
    original,bundle=prepare_pdf(source,root,max_pages=1)
    store_tender_binding(bundle,rid,url)
    findings=[{'category':'schedule','quote_matched':True,'sha256':bundle.name,'url':url,'page':2,'quote':quote},
              {'category':'schedule','quote_matched':True,'sha256':bundle.name,'url':url,'page':2,
               'quote':'Bid submission deadline: 30 January 2030 at 12:00.'}]
    with UnifiedRegistry(db_path) as db:
        row=db.inventory(record_ids=(rid,))[0]
        store(db.db,row,revision(db.db,row),{'technical_analysis':{'findings':findings}})
    base=f'/api/v1/tenders/{rid}'
    result=client.get(base+'/documents').json()['document_schedule']
    assert original['pages_processed']==1 and result['candidate']['page']==2
    assert result['candidate']['deadline_date_proposed']=='2030-01-22'
    assert not result['conflicting'] and not client.get(base).json()['row']['deadline_current_verified']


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
    rows = client.get('/api/v1/tenders',params={'date_from':'2025-07-08','date_to':'2025-07-08','relevance':'all'}).json()['items']
    row = next(row for row in rows if row['record_id'] == rid)
    assert row['deadline_display_date'] == '2025-07-08'
    assert row['deadline_display_elapsed'] is True
    assert row['deadline_display_status'] == 'document_date_current_unverified'
    assert row['central_decision'] == before['row']['central_decision']
