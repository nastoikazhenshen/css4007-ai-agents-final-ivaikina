"""Unit and real captured Indonesia CollectorRun regression for unified registry."""
from __future__ import annotations

import csv
import json
from copy import deepcopy
from datetime import datetime, timezone
from pathlib import Path

import pytest

from integration.collector_to_tender import to_tender
from integration.unified_registry import UnifiedRegistry, deadline_bucket

ROOT=Path(__file__).resolve().parents[1]
NOW=datetime(2026,11,27,9,0,tzinfo=timezone.utc)
FIX=ROOT/'tests/fixtures/collector_run_dayone_handoff.json'
INDONESIA=ROOT/'collectors/indonesia/fixtures/collector_runs'


def sample():
    return json.loads(FIX.read_text(encoding='utf-8'))


@pytest.mark.parametrize(("source","payload","expected"),[
    ("br_compras",{"source_record":{"idCompra":"16014203000422026"}},
     "https://cnetmobile.estaleiro.serpro.gov.br/comprasnet-web/public/compras/acompanhamento-compra?compra=16014203000422026"),
    ("br_pncp",{"verified_detail":{"linkSistemaOrigem":"https://example.test/untrusted"}},
     "https://pncp.gov.br/app/editais/00394452000103/2026/24501"),
])
def test_brazil_inventory_exposes_public_page_for_existing_api_tender(tmp_path,source,payload,expected):
    run=sample()
    api_url="https://pncp.gov.br/api/consulta/v1/orgaos/00394452000103/compras/2026/24501"
    run.update(source_id=source,country_code="BR")
    tender=run["tenders"][0]
    tender.update(country_code="BR",tender_url=api_url,listing_url=api_url,raw_payload=payload)
    db=UnifiedRegistry(tmp_path/"registry.sqlite3")
    try:
        db.ingest_run(run)
        row,=db.inventory()
        assert row["official_page_url"]==expected
        assert row["direct_tender_url"]==api_url
        assert db.get(row["record_id"])["source"]["tender_url"]==api_url
    finally:
        db.close()


def fake_future():
    run=sample()
    run['run_id']='future_synthetic_bid_no_email'
    run['started_at']='2026-11-27T08:00:00+00:00'
    run['finished_at']='2026-11-27T08:30:00+00:00'
    raw=run['tenders'][0]
    raw['source_tender_id']='future_synthetic_220kV'
    raw['title_original']='Synthetic 220 kV overhead line procurement'
    raw['contact_hints']=[]
    raw['raw_payload']['contacts']=[]
    raw['raw_payload']['bid_deadline_at_utc']='2026-12-12T06:30:00+00:00'
    raw['raw_payload']['deadline_timezone']='Asia/Jakarta'
    raw['raw_payload']['deadline_basis']='bid_submission'
    raw['raw_payload']['evidence']=[{
      'evidence_id':'synthetic-bid-evidence','source_url':'https://www.plnbatam.com/pengumuman-pengadaan/',
      'locator':'PDF page 2 Pemasukan Penawaran','observed_at':'2026-11-27T08:00:00+00:00',
      'original_excerpt':'Batas akhir pemasukan penawaran tanggal 12 Desember 2026 pukul 13:30 WIB'
    }]
    return run


def test_future_deadline_without_email_is_retained_pending(tmp_path):
    run=fake_future()
    with UnifiedRegistry(tmp_path/'u.db') as db:
        result=db.ingest_run(run,now=NOW)
        assert result['received']==1 and result['valid']==1 and result['quarantined']==0,result
        row=db.inventory(now=NOW)[0]
        assert row['pipeline_bucket']=='future_bid_evidenced'
        assert row['central_decision']=='pending_verification'
        assert row['contact_needed'] is True
        assert row['bid_deadline']=='2026-12-12'
        assert row['deadline_evidence_verified'] is True
        assert row['direct_tender_url'].startswith('https://')
        assert db.db.execute('SELECT COUNT(*) FROM candidate_inbox').fetchone()[0]==1


def test_expired_date_not_in_current_list(tmp_path):
    record=to_tender(fake_future(),fake_future()['tenders'][0],now=NOW)
    record['procurement']['deadline_date']='2026-11-20'
    assert deadline_bucket(record,now=NOW)=='past_deadline_review'
    record['assessment']['decision']='history'
    assert deadline_bucket(record,now=NOW)=='history'
    record['assessment']['decision']='pending_verification'
    record['procurement']['deadline_date']=None
    assert deadline_bucket(record,now=NOW)=='deadline_unknown'
    record['procurement']['deadline_date']='2026-11-27'
    record['procurement']['deadline_time']=None
    assert deadline_bucket(record,now=NOW)=='today_time_unverified'


def test_no_fabricated_proof_or_unknown_timezone(tmp_path):
    run=fake_future();record=to_tender(run,run['tenders'][0],now=NOW)
    assert deadline_bucket(record,now=NOW)=='future_bid_evidenced'
    record['evidence']=[]
    assert deadline_bucket(record,now=NOW)=='future_bid_unverified'
    record['procurement']['deadline_timezone']=None
    assert deadline_bucket(record,now=NOW)=='future_bid_unverified'
    record['procurement']['status']='awarded'
    assert deadline_bucket(record,now=NOW)=='history'


def test_real_indonesia_all_six_runs_67_no_loss_no_duplicates(tmp_path):
    if not INDONESIA.is_dir():pytest.skip('Real six Indonesia capture files not present in standalone local check')
    runs=[json.loads(x.read_text(encoding='utf-8')) for x in sorted(INDONESIA.glob('*.json'))]
    assert len(runs)==6
    assert sum(len(r['tenders']) for r in runs)==67
    with UnifiedRegistry(tmp_path/'u.db') as db:
        reports=[db.ingest_run(r,now=NOW) for r in runs]
        assert sum(r['received'] for r in reports)==67
        assert sum(r['valid'] for r in reports)==67,reports
        assert db.count()==67
        assert db.db.execute('SELECT COUNT(*) FROM candidate_inbox').fetchone()[0]==67
        observations_before=db.db.execute('SELECT COUNT(*) FROM observations').fetchone()[0]
        for run in runs:db.ingest_run(run,now=NOW)
        assert db.count()==67
        assert db.db.execute('SELECT COUNT(*) FROM observations').fetchone()[0]==observations_before
        assert db.db.execute('PRAGMA integrity_check').fetchone()[0]=='ok'
        rows=db.inventory(now=NOW)
        assert len(rows)==67 and all(r['official_url'] for r in rows)
        assert any(r['pipeline_bucket']=='history' for r in rows)


def test_empty_new_capture_does_not_erase_earlier_candidates(tmp_path):
    with UnifiedRegistry(tmp_path/'u.db') as db:
        old=fake_future();db.ingest_run(old,now=NOW)
        empty=deepcopy(old);empty['run_id']='source_unavailable_followup'
        empty['tenders']=[];empty['metrics']['records_emitted']=0
        empty['run_status']='unavailable';empty['coverage']['verified_complete']=False
        assert db.ingest_run(empty,now=NOW)['received']==0
        assert db.count()==1 and db.inventory(now=NOW)[0]['pipeline_bucket']=='future_bid_evidenced'


def test_invalid_card_quarantined_preserves_raw(tmp_path):
    run=fake_future();run['tenders'][0]['country_code']='XX'
    with UnifiedRegistry(tmp_path/'u.db') as db:
        result=db.ingest_run(run,now=NOW)
        assert result['received']==1 and result['quarantined']==1
        assert db.count()==1
        row=db.inventory(now=NOW)[0]
        assert row['pipeline_bucket']=='quarantine_requires_review'
        assert row['official_url']
        assert db.db.execute('SELECT raw_json FROM observations').fetchone()[0]


def test_raw_revisions_preserved_and_source_metadata(tmp_path):
    run=fake_future()
    with UnifiedRegistry(tmp_path/'u.db') as db:
        a=db.ingest_run(run,now=NOW)
        raw_before=db.db.execute('SELECT raw_json FROM observations').fetchone()[0]
        altered=deepcopy(run);altered['run_id']='changed_notice_2';altered['finished_at']='2026-11-28T10:00:00+00:00'
        altered['tenders'][0]['description_original']='Updated original procurement text'
        b=db.ingest_run(altered,now=NOW)
        assert db.count()==1
        assert db.db.execute('SELECT COUNT(*) FROM observations').fetchone()[0]==2
        assert json.loads(raw_before)['title_original']=='Synthetic 220 kV overhead line procurement'
        assert db.db.execute('SELECT COUNT(*) FROM source_runs').fetchone()[0]==2
        assert db.get(db.inventory(now=NOW)[0]['record_id'])['project']['description']=='Updated original procurement text'


def test_report_only_csv_import_never_supersedes_source(tmp_path):
    run=fake_future()
    rid=to_tender(run,run['tenders'][0],now=NOW)['record_id']
    path=tmp_path/'audit.csv'
    with path.open('w',encoding='utf-8',newline='') as fh:
        w=csv.DictWriter(fh,['record_id','country','title_original','official_url','route','deadline_date','contact_email'])
        w.writeheader();w.writerow(dict(record_id=rid,country='ID',title_original='Prior report title',
                              official_url='https://www.plnbatam.com/',route='active',
                              deadline_date='2026-12-02',contact_email='guess@example.org'))
    with UnifiedRegistry(tmp_path/'u.db') as db:
        assert db.import_summary_csv(path)['inserted']==1
        assert db.inventory(now=NOW)[0]['pipeline_bucket']=='reported_only_requires_refresh'
        assert db.inventory(now=NOW)[0]['contact_verified'] is False
        db.ingest_run(run,now=NOW)
        row=db.inventory(now=NOW)[0]
        assert row['title_original']=='Synthetic 220 kV overhead line procurement'
        assert row['central_decision']=='pending_verification'
        assert db.db.execute('SELECT COUNT(*) FROM observations').fetchone()[0]==2
        db.import_summary_csv(path)
        assert db.inventory(now=NOW)[0]['title_original']=='Synthetic 220 kV overhead line procurement'


def test_planned_projects_separate_and_never_active(tmp_path):
    plan=dict(record_type='planned_project_proposal',interface_version='draft-0.1',
       project_key='plantest1234',country_code='US',source_id='us_caiso_plan',
       title_original='New 230 kV transmission line planned',
       official_plan_url='https://www.caiso.com/documents/transmission-plan.pdf',
       company=None,contact_hints=[],planned_completion_text='2029',source_status_text='Active',
       tender_url=None,bid_deadline_at_utc=None,not_an_open_tender=True,
       ohl_relevance='potential',documents=[],evidence=[dict(
       source_url='https://www.caiso.com/documents/transmission-plan.pdf',locator='page 12',
       original_excerpt='New 230 kV transmission line',observed_at=NOW.isoformat())],
       fetched_at=NOW.isoformat())
    with UnifiedRegistry(tmp_path/'u.db') as db:
        assert db.ingest_plan(plan)=='inserted'
        db.ingest_run(fake_future(),now=NOW)
        snapshot=db.snapshot(now=NOW)
        assert snapshot['planned_projects']==1
        assert snapshot['actionable_future_bid_count']==1
        assert db.db.execute('SELECT COUNT(*) FROM candidate_inbox').fetchone()[0]==1
        planned=next(x for x in snapshot['rows'] if x['pipeline_bucket']=='planned_project')
        assert planned['not_an_open_tender'] is True
        assert planned['bid_deadline'] is None


def test_research_never_mutates_record_or_route(tmp_path):
    with UnifiedRegistry(tmp_path/'u.db') as db:
        db.ingest_run(fake_future(),now=NOW)
        rid=db.inventory(now=NOW)[0]['record_id']
        canonical=db.get(rid)
        h=db.store_research(rid,'search_official_contact','partial',
                            {'email':'guess@example.org'},[{'source_url':'https://www.plnbatam.com'}],now=NOW)
        assert len(h)==64 and len(db.last_research(rid))==1
        assert db.get(rid)==canonical
        assert db.get(rid)['assessment']['decision']=='pending_verification'


def test_export_separates_future_unknown_history_plans(tmp_path):
    with UnifiedRegistry(tmp_path/'u.db') as db:
        db.ingest_run(fake_future(),now=NOW)
        target=tmp_path/'out';s=db.export(target,now=NOW)
        assert s['total']==1 and s['actionable_future_bid_count']==1
        assert len(json.loads((target/'future_deadlines.json').read_text()))==1
        assert json.loads((target/'history.json').read_text())==[]
        assert (target/'leads.csv').exists()


def test_bad_new_version_keeps_last_valid_observation(tmp_path):
    run=fake_future()
    with UnifiedRegistry(tmp_path/'u.db') as db:
        db.ingest_run(run,now=NOW)
        rid=db.inventory(now=NOW)[0]['record_id']
        previous=db.get(rid)
        bad=deepcopy(run)
        bad['run_id']='new_broken_notice_capture'
        bad['finished_at']='2026-11-28T08:00:00+00:00'
        bad['tenders'][0]['title_original']=''  # fails TenderRecord title schema
        res=db.ingest_run(bad,now=NOW)
        assert res['quarantined']==1
        assert db.get(rid)==previous
        assert len(db.inventory(now=NOW))==1
        assert db.db.execute('SELECT COUNT(*) FROM observations').fetchone()[0]==2


def test_same_tender_id_different_sources_preserves_both(tmp_path):
    a=fake_future();b=deepcopy(a)
    b['run_id']='second_source_same_id'
    b['source_id']='alternative_source'
    with UnifiedRegistry(tmp_path/'u.db') as db:
        assert db.ingest_run(a,now=NOW)['valid']==1
        assert db.ingest_run(b,now=NOW)['valid']==1
        assert db.count()==2
        assert {x['source_id'] for x in db.inventory(now=NOW)}=={'pln_batam','alternative_source'}


def test_historical_report_route_active_is_not_promoted(tmp_path):
    prior=tmp_path/'report.csv'
    prior.write_text('record_id,country,title_original,official_url,route,deadline_date,contact_email\n'
        'old-001,PE,Transmission project,https://contratacionesabiertas.oece.gob.pe/,active,2027-01-01,\n',
        encoding='utf-8')
    with UnifiedRegistry(tmp_path/'u.db') as db:
        db.import_summary_csv(prior)
        view=db.snapshot(now=NOW)
        assert view['total']==1
        assert view['actionable_future_bid_count']==0
        assert view['rows'][0]['pipeline_bucket']=='reported_only_requires_refresh'
        assert view['rows'][0]['central_decision'] is None


def test_archived_projects_remain_separate_from_current_bids(tmp_path):
    with UnifiedRegistry(tmp_path/'u.db') as db:
        db.ingest_run(sample(),now=NOW)
        view=db.snapshot(now=NOW)
        assert view['actionable_future_bid_count']==0
        assert all(x['pipeline_bucket'] not in {'future_bid_evidenced','future_bid_unverified'}
                   for x in view['rows'] if x['pipeline_bucket']=='history')


def test_live_pncp_uses_future_proposal_window_not_today(monkeypatch,tmp_path):
    from types import SimpleNamespace
    from scripts import tenderscout_sync
    from datetime import date
    captured=[]
    def fake_execute(cmd,**kwargs):
        captured.append(cmd)
        return SimpleNamespace(returncode=1,stderr='temporary source unavailable',stdout='')
    monkeypatch.setattr(tenderscout_sync.subprocess,'run',fake_execute)
    monkeypatch.setattr(tenderscout_sync,'ingest',lambda args:{'snapshot':{'total':0},'source_run_count':0})
    args=SimpleNamespace(capture_root=str(tmp_path/'captures'),db=str(tmp_path/'registry.sqlite'),
        output=str(tmp_path/'report'),countries=['BR'],lookback_days=365,
        pncp_forward_days=90,scope='bounded',max_pages=1,document_limit=0,
        item_limit=0,timeout_seconds=30,include_plans=False,run_dir=[],plan_dir=[])
    report=tenderscout_sync.collect(args)
    pncp=next(x for x in captured if 'br_pncp' in x)
    compras=next(x for x in captured if 'br_compras' in x)
    pncp_end=date.fromisoformat(pncp[pncp.index('--end')+1])
    compras_end=date.fromisoformat(compras[compras.index('--end')+1])
    assert pncp_end>date.today()
    assert compras_end==date.today()
    assert len(report['live_sources'])==2


def test_source_native_future_bid_is_visible_without_canonical_date_or_email(tmp_path):
    run=fake_future()
    raw=run['tenders'][0]
    raw['raw_payload'].pop('bid_deadline_at_utc')
    raw['raw_payload'].pop('deadline_at_utc',None)
    raw['raw_payload']['verification']={
        'submission_window_verified_open':True,
        'state':'open_verified',
        'proof_url':raw['tender_url'],
        'checked_at':NOW.isoformat(),
    }
    raw['deadline_text']='2026-12-12T13:30:00+07:00'
    with UnifiedRegistry(tmp_path/'u.db') as db:
        assert db.ingest_run(run,now=NOW)['valid']==1
        rows=db.inventory(now=NOW)
        assert len(rows)==1
        assert rows[0]['pipeline_bucket']=='future_bid_source_verified'
        assert rows[0]['source_deadline_original']=='2026-12-12T13:30:00+07:00'
        assert rows[0]['source_deadline_window_verified'] is True
        assert rows[0]['central_decision']=='pending_verification'
        assert rows[0]['contact_needed'] is True
        view=db.export(tmp_path/'report',now=NOW)
        assert view['actionable_future_bid_count']==1
        assert view['source_native_future_bid_count']==1
        assert len(json.loads((tmp_path/'report'/'future_deadlines.json').read_text()))==1


def test_old_source_native_verification_is_not_current_open_proof(tmp_path):
    run=fake_future()
    t=run['tenders'][0]
    t['raw_payload'].pop('bid_deadline_at_utc')
    t['raw_payload'].pop('deadline_at_utc',None)
    t['deadline_text']='2026-12-12T13:30:00'  # no zone
    t['raw_payload']['verification']={
      'submission_window_verified_open':True,
      'proof_url':t['tender_url'],
      'checked_at':'2026-11-18T09:00:00+00:00',
    }
    with UnifiedRegistry(tmp_path/'u.db') as db:
        assert db.ingest_run(run,now=NOW)['valid']==1
        row=db.inventory(now=NOW)[0]
        assert row['pipeline_bucket']=='future_bid_unverified'
        assert row['source_deadline_window_verified'] is False
        assert row['central_decision']!='active'
