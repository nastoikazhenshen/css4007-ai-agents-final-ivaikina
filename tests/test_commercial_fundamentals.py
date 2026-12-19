"""Contract, lifecycle and commercial-category regression tests (all synthetic cases labelled)."""
from __future__ import annotations

from copy import deepcopy
from datetime import datetime, timezone
import hashlib
import json
import sqlite3
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator, FormatChecker

from integration.collector_to_tender import classify_record, convert, require_schema, deadline_expired
from integration.collector_validation import validate_run
from integration.candidate_store import CandidateInbox
from integration.commercial import initial_assessment
from integration.schema_version import upgrade_legacy_tender
from integration.pipeline import process_run
from integration.sheets_projection import project_sheet_row
from integrations.google_sheets.port import prepare_upsert
from contracts.validation.validate_tender import semantic_errors
from agent.tool_contract import AgentState

ROOT = Path(__file__).resolve().parents[1]
FIXTURE = ROOT/'tests/fixtures/collector_run_dayone_handoff.json'
NOW = datetime(2026,11,21,12,tzinfo=timezone.utc)
ALLOW = {'pln_batam':['plnbatam.com']}
SHA_PDF = 'f08e3e8baec80457a8028b042bd7301b013e77d0303417d95697a9a75550ff12'
SHA_JSON = '04d32adafb3709947b92d4811e153c658fff9a5d'  # GitHub blob SHA from handoff branch


def sample():return json.loads(FIXTURE.read_text(encoding='utf-8'))

def dayone():return convert(sample(),now=NOW)[0]

def evidence(path,text='verified by original tender notice'):
    t=sample()['tenders'][0]
    return {'field_path':path,'source_url':t['tender_url'], 'location':'official notice',
            'excerpt':text,'checked_at':'2026-11-21T12:00:00+00:00'}


def synthetic_notice(title, *, description='', status=None, deadline=None):
    run=sample(); n=run['tenders'][0]
    n['source_tender_id']=None
    n['title_original']=title
    n['description_original']=description or title
    n['buyer_original']=None
    n['tender_url']=None
    n['published_on']=None
    n['raw_status']=status
    n['deadline_text']=deadline
    n['documents']=[]
    n['contact_hints']=[]
    n['raw_payload']={}
    run['run_id']='synthetic_run_20261121';run['coverage']['reason']='synthetic test fixture'
    return run


def active_ugc():
    t=dayone()
    t['assessment'].update(commercial_relevance='relevant',
                           project_categories=['underground_cable'],
                           product_demand='unknown',decision='active',
                           is_power_line_project='yes')
    t['source']['official_url_verified']=True
    t['project']['scale']='industrial'
    t['project']['scale_reason']='Evidence-backed engineering scope'
    t['procurement']['status']='open'
    t['procurement']['deadline_date']='2027-01-12'
    t['procurement']['deadline_time']='13:30'
    t['procurement']['status_checked_at']='2026-11-21T12:00:00+00:00'
    t['audit']['last_checked_at']='2026-11-21T12:00:00+00:00'
    t['evidence'] += [evidence(p) for p in [
        'project.buyer_name','project.title','procurement.status',
        'procurement.deadline_date','assessment.commercial_relevance',
        'assessment.project_categories','project.scale']]
    return t


def test_original_collector_json_is_exact_github_blob():
    data=FIXTURE.read_bytes()
    assert hashlib.sha1(f'blob {len(data)}\0'.encode()+data).hexdigest()==SHA_JSON


def test_original_handoff_collector_validation_and_pdf_hash_metadata():
    run=sample();validate_run(run)
    assert run['metrics']['records_emitted']==1
    assert run['run_status']=='partial'
    docs=run['tenders'][0]['raw_payload']['documents']
    assert docs[0]['sha256']==SHA_PDF


def test_dayone_pipeline_history_and_separate_commercial_relevance(tmp_path):
    db=CandidateInbox(tmp_path/'inbox.sqlite3')
    result=process_run(sample(),inbox=db,now=NOW)
    assert len(result)==1
    tender,op=result[0]
    assert tender['assessment']['decision']=='history'
    assert tender['assessment']['commercial_relevance']=='potential'
    assert tender['assessment']['project_categories']==['underground_cable']
    assert tender['assessment']['product_demand']=='unknown'
    assert tender['project']['line_type']=='underground'
    assert tender['procurement']['deadline_date']=='2026-10-06'
    assert tender['procurement']['status']=='unknown'
    assert op['tab']=='Tender History'
    assert op['row']['tender_url']==sample()['tenders'][0]['tender_url']
    assert db.count()==1
    assert db.get(tender['record_id'])['record_id']==tender['record_id']
    # Idempotent ingestion.
    process_run(sample(),inbox=db,now=NOW)
    assert db.count()==1
    db.close()


def test_handoff_contacts_provenance_preserved():
    t=dayone()
    assert {x['email'] for x in t['contacts']}=={'procman.plnb@gmail.com','lakdan.korporat@plnbatam.com'}
    assert all(x['evidence_url'] for x in t['contacts'])


def test_dayone_documents_optional_spec_not_fake():
    t=dayone(); assert t['specification_status']=='registration_required'
    assert not any(d['kind']=='specification' for d in t['documents'])
    assert project_sheet_row(t,now=NOW)['specification_url'] is None


def test_history_not_official_closure_claim():
    t=dayone()
    assert t['procurement']['status']=='unknown'
    assert deadline_expired(t,now=NOW)
    assert semantic_errors(t,None,now=NOW)==[]


def test_underground_is_not_automatically_excluded_when_future_candidate():
    t=dayone()
    t['procurement']['deadline_date']='2027-01-12'
    assert classify_record(t,now=NOW)[0]=='pending_verification'


def test_insulator_only_procurement_is_candidate_not_excluded():
    run=synthetic_notice('Supply of glass suspension insulators for overhead power lines')
    t=convert(run,now=NOW)[0]
    assert 'insulators' in t['assessment']['project_categories']
    assert t['assessment']['commercial_relevance']=='potential'
    assert t['assessment']['decision']=='pending_verification'
    assert t['assessment']['product_demand']=='unknown'
    assert semantic_errors(t,None,now=NOW)==[]
    assert project_sheet_row(t,now=NOW)['target_sheet']=='Pending Verification'


def test_line_fittings_only_procurement_is_candidate():
    t=convert(synthetic_notice('Procurement of transmission line hardware fittings'),now=NOW)[0]
    assert 'line_fittings' in t['assessment']['project_categories']
    assert t['assessment']['decision']=='pending_verification'


def test_grid_project_potential_until_semantic_review():
    t=convert(synthetic_notice('Electrical grid modernization and network upgrade'),now=NOW)[0]
    assert 'grid_project' in t['assessment']['project_categories']
    assert t['assessment']['commercial_relevance']=='potential'
    assert t['assessment']['decision']=='pending_verification'


def test_very_incomplete_candidate_kept_without_made_up_facts(tmp_path):
    run=synthetic_notice(None)
    n=run['tenders'][0]
    n.update(description_original=None,buyer_original=None,tender_url=None,contact_hints=[],documents=[])
    t=convert(run,now=NOW)[0]
    assert t['procurement']['tender_number'] is None
    assert t['source']['tender_url'] is None
    assert t['project']['buyer_name'] is None
    assert t['project']['title'] is None
    assert t['contacts']==[] and t['documents']==[]
    assert t['assessment']['decision']=='pending_verification'
    assert t['assessment']['commercial_relevance']=='uncertain'
    db=CandidateInbox(tmp_path/'inbox.sqlite3'); result=process_run(run,inbox=db,now=NOW)
    assert db.count()==1
    assert result[0][1]['tab']=='Pending Verification'
    db.close()


def test_duplicate_candidate_identity_rejected():
    run=synthetic_notice('Transmission line equipment')
    run['tenders'].append(deepcopy(run['tenders'][0]));run['metrics']['records_emitted']=2
    with pytest.raises(ValueError,match='Duplicate candidate identity'):
        validate_run(run)


def test_collector_country_mismatch_rejected():
    run=sample();run['tenders'][0]['country_code']='US'
    with pytest.raises(ValueError,match='Country mismatch'):validate_run(run)


def test_old_v1_schema_unmodified_and_upgrade_adapter():
    old=json.loads((ROOT/'tests/fixtures/dayone_tender_v1_0.json').read_text())
    assert old['schema_version']=='1.0.0'
    require_schema(old,'tender.schema.json')
    upgraded=upgrade_legacy_tender(old)
    require_schema(upgraded,'tender.v1_1.schema.json')
    assert upgraded['assessment']['commercial_relevance'] in ('potential','uncertain')
    assert 'underground_cable' in upgraded['assessment']['project_categories']


def test_schema_versioned_batch_with_original_v11_tender():
    batch={'schema_version':'1.1.0','run_id':'run_dayone_20261121',
           'generated_at':'2026-11-21T12:00:00Z','records':[dayone()],'errors':[]}
    require_schema(batch,'batch.v1_1.schema.json')


def test_future_ugc_may_be_active_only_when_all_existing_gates_verified():
    t=active_ugc()
    require_schema(t,'tender.v1_1.schema.json')
    assert semantic_errors(t,ALLOW,now=NOW)==[]
    row=project_sheet_row(t,allowlist=ALLOW,now=NOW)
    assert row['target_sheet']=='Active Tenders'


def test_v11_active_contact_buyer_and_unknown_scale_are_optional():
    t=active_ugc();t['contacts']=[];t['project']['buyer_name']=None
    t['project']['scale']='unknown'
    assert semantic_errors(t,ALLOW,now=NOW)==[]
    t['project']['scale']='small'
    assert semantic_errors(t,ALLOW,now=NOW)


def test_active_requires_official_url_allowlist_and_status():
    t=active_ugc();t['source']['official_url_verified']=False;t['procurement']['status']='unknown'
    errors=semantic_errors(t,ALLOW,now=NOW)
    assert any('official URL' in e for e in errors)
    assert any('status=open' in e for e in errors)


def test_active_stale_check_rejected():
    t=active_ugc();t['procurement']['status_checked_at']='2026-11-01T00:00:00+00:00'
    assert any('48 hours' in e for e in semantic_errors(t,ALLOW,now=NOW))


def test_active_refuses_unconfirmed_commercial_relevance():
    t=active_ugc();t['assessment']['commercial_relevance']='potential'
    assert any('commercial relevance' in e for e in semantic_errors(t,ALLOW,now=NOW))


def test_active_refuses_missing_commercial_evidence():
    t=active_ugc();t['evidence']=[e for e in t['evidence'] if e['field_path']!='assessment.commercial_relevance']
    assert any('evidence for commercial' in e for e in semantic_errors(t,ALLOW,now=NOW))


def test_sheets_projection_cannot_bypass_active_gate():
    t=dayone();t['assessment']['decision']='active'
    with pytest.raises(ValueError,match='business validation failed'):
        project_sheet_row(t,now=NOW)


def test_excluded_requires_confirmed_irrelevance_and_evidence():
    t=convert(synthetic_notice('Renovation of school roof'),now=NOW)[0]
    t['assessment']['decision']='excluded';t['assessment']['commercial_relevance']='irrelevant'
    assert any('source evidence' in e for e in semantic_errors(t,None,now=NOW))
    t['evidence'].append(evidence('assessment.commercial_relevance','Only school roof works, no electrical goods'))
    assert semantic_errors(t,None,now=NOW)==[]
    assert project_sheet_row(t,now=NOW) is None


def test_no_document_does_not_exclude():
    t=convert(synthetic_notice('Purchase of insulators for electric transmission'),now=NOW)[0]
    assert t['documents']==[]
    assert t['specification_status']=='not_checked'
    assert t['assessment']['decision']=='pending_verification'


def test_pdf_digest_can_be_verified_when_original_pdf_mounted():
    pdf=ROOT/'collectors/indonesia/handoff/dayone/official_notice.pdf'
    if not pdf.exists():pytest.skip('Original PDF bytes are GitHub-only; SHA-256 independently verified via connector')
    assert hashlib.sha256(pdf.read_bytes()).hexdigest()==SHA_PDF


def test_agent_contract_enforces_action_cap():
    state=AgentState(record_id='tender_12345',source_id='pln_batam',budget_actions=2,budget_documents=1)
    assert state.can_call('inspect_document')
    state.documents_used=1
    assert not state.can_call('inspect_document')
    state.steps_used=2
    assert not state.can_call('inspect_tender')


def test_confirmed_insulator_only_can_be_active_with_all_hard_gates():
    """Synthetic positive, proves no false OHL-only scope requirement remains."""
    t=active_ugc()
    t['project']['title']='Supply of certified suspension insulators'
    t['project']['description']='Supply of glass suspension insulators for the transmission operator'
    t['project']['line_type']='unknown'
    t['project']['work_types']=[]
    t['assessment']['is_power_line_project']='no'  # True: standalone product purchase, not OHL construction.
    t['assessment']['commercial_relevance']='relevant'
    t['assessment']['project_categories']=['insulators']
    t['assessment']['product_demand']='confirmed'
    assert semantic_errors(t,ALLOW,now=NOW)==[]
    assert project_sheet_row(t,allowlist=ALLOW,now=NOW)['target_sheet']=='Active Tenders'


def test_sktt_signal_kept_as_underground_candidate():
    cats,commercial,demand,line=initial_assessment('Pembangunan Saluran Kabel Tegangan Tinggi SKTT 150 kV',None)
    assert cats==['underground_cable']
    assert commercial=='potential'
    assert line=='yes'
    assert demand=='unknown'


def test_missing_bid_deadline_not_coerced_from_registration_deadline():
    run=sample()
    run['tenders'][0]['raw_payload']['bid_deadline_at_utc']=None
    t=convert(run,now=NOW)[0]
    assert t['procurement']['deadline_date'] is None
    assert t['assessment']['decision']=='pending_verification'


def test_old_underground_exclusion_gets_reconsidered_not_trusted():
    old=json.loads((ROOT/'tests/fixtures/dayone_tender_v1_0.json').read_text())
    old['assessment']['decision']='excluded'
    old['assessment']['reason']='Explicitly underground cable construction, outside overhead-line scope.'
    upgraded=upgrade_legacy_tender(old)
    assert upgraded['assessment']['decision']=='pending_verification'
    assert 'underground_cable' in upgraded['assessment']['project_categories']
    require_schema(upgraded,'tender.v1_1.schema.json')


def test_error_source_run_does_not_delete_existing_candidates(tmp_path):
    db=CandidateInbox(tmp_path/'inbox.sqlite3')
    process_run(sample(),inbox=db,now=NOW)
    failed=sample();failed['run_status']='unavailable';failed['tenders']=[];failed['metrics']['records_emitted']=0
    # A source outage has no authority to erase previously collected tenders.
    process_run(failed,inbox=db,now=NOW)
    assert db.count()==1
    db.close()
