"""Integrated routing tests with controlled snapshots, not claimed live amendments."""
import hashlib,json
from copy import deepcopy
from datetime import datetime,timedelta,timezone
from types import SimpleNamespace
from agent.official_research import SourcePolicy
from integration.unified_registry import UnifiedRegistry
from tests.test_verified_fact_review import make_run,proposal_contact,EMAIL
from tests.test_unified_registry import NOW
from scripts.final_acceptance import assess

LATE=datetime(2026,12,13,0,0,tzinfo=timezone.utc)

def capture(record,*,now=LATE,extension=False,complete=True):
    url=record['source']['tender_url'];tid=record['procurement']['tender_number']
    amend='https://www.plnbatam.com/amendment-123.pdf'
    def doc(key,source,text,prev=None):
        return {'document_id':key,'url':source,'checked_at':now.isoformat(),'text':text,
                'sha256':hashlib.sha256(text.encode()).hexdigest(),'status':'fetched','supersedes':prev}
    docs=[doc('base',url,tid+'. Bid deadline: 2026-12-12 06:30 UTC')]
    if extension:docs.append(doc('A',amend,tid+'. Supersedes document base. Extended bid deadline: 2026-12-25 06:30 UTC','base'))
    return {'tender_id':tid,'url':url,'amendment_index_complete':complete,'required_urls':[d['url'] for d in docs],'documents':docs}

def review(db,rid,monkeypatch,snapshot,now=LATE):
    from integration import temporal_reliability
    monkeypatch.setattr(temporal_reliability,'capture_from_tools',lambda *_:(snapshot,None))
    r=db.get_enriched(rid)
    tools=SimpleNamespace(tender=r,policy=SourcePolicy.load(r['source']['source_id']))
    return db.review_current_deadline(rid,tools,now=now)

def test_expired_source_date_without_current_proof_not_history(tmp_path):
    run=make_run(with_contact=True)
    with UnifiedRegistry(tmp_path/'registry.db') as db:
        assert db.ingest_run(run,now=LATE)['valid']==1
        rid=db.inventory(now=LATE)[0]['record_id']
        original=db.get(rid)
        assert original['assessment']['decision']=='history'
        row=db.inventory(now=LATE)[0]
        assert row['central_decision']=='pending_verification' and row['pipeline_bucket']=='past_deadline_review'
        assert not row['deadline_current_verified']
        assert db.db.execute('SELECT state FROM candidate_inbox').fetchone()[0]=='pending_verification'
        db.export(tmp_path/'out',now=LATE)
        assert json.loads((tmp_path/'out/history.json').read_text())==[]
        assert len(json.loads((tmp_path/'out/needs_verification.json').read_text()))==1
        assert db.get(rid)==original
        assert assess(db.path,now=LATE)['status']=='pass'


def test_clear_non_target_scope_projects_away_from_current_tenders(tmp_path):
    from contracts.validation.validate_tender import semantic_errors

    run = make_run()
    title = 'Supply of LED lamps for a transmission line project'
    run['tenders'][0]['title_original'] = title
    with UnifiedRegistry(tmp_path / 'registry.db') as db:
        assert db.ingest_run(run, now=NOW)['valid'] == 1
        row = db.inventory(now=NOW)[0]
        assert row['sales_status'] == row['central_decision'] == 'excluded'
        effective, _ = db.effective_view(row['record_id'], now=NOW)
        assert semantic_errors(effective, None, now=NOW) == []
        assert any(e['field_path'] == 'assessment.commercial_relevance' and e['excerpt'] == title
                   for e in effective['evidence'])
        assert db.get(row['record_id'])['assessment']['decision'] != 'excluded'


def test_extension_applied_only_in_effective_export_replay_and_expiry(tmp_path,monkeypatch):
    run=make_run(with_contact=True)
    with UnifiedRegistry(tmp_path/'registry.db') as db:
        assert db.ingest_run(run,now=NOW)['valid']==1
        rid=db.inventory(now=NOW)[0]['record_id']
        assert db.review_ai_facts(rid,proposal_contact(),now=NOW)['accepted']==1
        original=db.get(rid);before=db.get_enriched(rid)
        assert any(c['email']==EMAIL and c['verified'] for c in before['contacts'])
        # The raw replay crosses the old deadline, but must not create a new
        # source revision and silently discard the confirmed contact.
        rev=db.db.execute('SELECT revision_hash FROM leads').fetchone()[0]
        assert db.ingest_run(run,now=LATE)['valid']==1
        assert db.db.execute('SELECT revision_hash FROM leads').fetchone()[0]==rev
        assert db.get_enriched(rid)==before
        result=review(db,rid,monkeypatch,capture(before,extension=True))
        assert result['decision']=='eligible_for_business_validation',result
        row=db.inventory(now=LATE)[0]
        assert row['bid_deadline']=='2026-12-25' and row['deadline_current_verified']
        assert row['deadline_current_proof']['document_id']=='A'
        assert row['central_decision']=='pending_verification' and row['contact_verified']
        assert db.get(rid)==original and db.get_enriched(rid)==before
        db.export(tmp_path/'one',now=LATE)
        assert db.ingest_run(run,now=LATE)['valid']==1
        db.export(tmp_path/'two',now=LATE)
        assert (tmp_path/'one/all_candidates.json').read_bytes()==(tmp_path/'two/all_candidates.json').read_bytes()
        later=LATE+timedelta(days=3)
        stale=db.inventory(now=later)[0]
        assert not stale['deadline_current_verified'] and stale['central_decision']=='pending_verification'
        assert stale['bid_deadline']=='2026-12-12' and stale['contact_verified']
        assert assess(db.path,now=LATE)['status']=='pass'

def test_latest_unavailable_review_revokes_current_proof_without_losing_contact(tmp_path,monkeypatch):
    run=make_run(with_contact=True)
    with UnifiedRegistry(tmp_path/'registry.db') as db:
        db.ingest_run(run,now=NOW)
        rid=db.inventory(now=NOW)[0]['record_id']
        db.review_ai_facts(rid,proposal_contact(),now=NOW)
        record=db.get_enriched(rid)
        result=review(db,rid,monkeypatch,capture(record))
        assert result['decision']=='history_candidate'
        assert db.inventory(now=LATE)[0]['central_decision']=='history'
        assert db.db.execute('SELECT state FROM candidate_inbox').fetchone()[0]=='history'
        next_time=LATE+timedelta(minutes=1)
        result=review(db,rid,monkeypatch,capture(record,now=next_time,complete=False),now=next_time)
        row=db.inventory(now=next_time)[0]
        assert row['central_decision']=='pending_verification' and row['contact_verified']
        assert not row['deadline_current_verified']
        assert db.db.execute('SELECT state FROM candidate_inbox').fetchone()[0]=='pending_verification'
        assert db.db.execute('SELECT COUNT(*) FROM temporal_reviews').fetchone()[0]==2

def test_model_research_cannot_forge_temporal_review(tmp_path):
    with UnifiedRegistry(tmp_path/'registry.db') as db:
        db.ingest_run(make_run(),now=LATE)
        rid=db.inventory(now=LATE)[0]['record_id']
        db.store_research(rid,'deadline_reliability','eligible_for_business_validation',
                          {'deadline_current_verified':True,'deadline':'2027-01-01'},[],now=LATE)
        row=db.inventory(now=LATE)[0]
        assert not row['deadline_current_verified']
        assert row['central_decision']=='pending_verification'
        assert db.db.execute('SELECT COUNT(*) FROM temporal_reviews').fetchone()[0]==0

def test_unparsed_extension_cannot_validate_previous_date(tmp_path):
    from integration.temporal_reliability import check_deadline
    with UnifiedRegistry(tmp_path/'registry.db') as db:
        db.ingest_run(make_run(),now=LATE)
        record=db.get_enriched(db.inventory(now=LATE)[0]['record_id'])
        s=capture(record)
        url='https://www.plnbatam.com/amendment-123.pdf'
        body=s['tender_id']+'. The deadline is extended, see attachment.'
        s['required_urls'].append(url);s['documents'].append({'document_id':'A','url':url,'checked_at':LATE.isoformat(),'text':body,'sha256':hashlib.sha256(body.encode()).hexdigest(),'status':'fetched','supersedes':None})
        result=check_deadline(s,tender_id=s['tender_id'],official_url=s['url'],permitted=SourcePolicy.load('pln_batam').permitted,now=LATE)
        assert result['decision']=='pending_verification' and result['proof'] is None


def test_direct_pdf_and_truncation_are_distinguished():
    import fitz
    from integration.temporal_reliability import capture_text
    with fitz.open() as pdf:
        page=pdf.new_page()
        page.insert_text((40,40),'DEMO tender. Bid deadline 25 December 2026 12:00 UTC.')
        data=pdf.tobytes()
    text,complete=capture_text({'content':data,'content_type':'application/pdf'})
    assert complete and 'Bid deadline' in text
    text,complete=capture_text({'content':b'x'*50000,'content_type':'text/plain'})
    assert not complete and len(text)==45000
    with fitz.open() as pdf:
        pdf.new_page()
        scanned=pdf.tobytes()
    assert capture_text({'content':scanned,'content_type':'application/pdf'})==('',False)

def test_active_requires_both_temporal_proof_and_existing_business_rules(tmp_path):
    from integration.effective_routing import current_projection
    from contracts.validation.validate_tender import semantic_errors
    with UnifiedRegistry(tmp_path/'registry.db') as db:
        db.ingest_run(make_run(with_contact=True),now=NOW)
        rid=db.inventory(now=NOW)[0]['record_id']
        assert db.review_ai_facts(rid,proposal_contact(),now=NOW)['accepted']==1
        r=db.get_enriched(rid);url=r['source']['tender_url']
        r['source']['official_url_verified']=True
        if r['source']['source_url']==url:r['source']['source_url']='https://www.plnbatam.com/'
        r['project']['scale']='industrial'
        r['project']['buyer_name']='Test buyer'
        r['assessment']['commercial_relevance']='relevant'
        r['assessment']['project_categories']=['overhead_line']
        r['assessment']['decision']='active'
        r['procurement'].update(status='open',status_checked_at=LATE.isoformat(),deadline_date='2026-12-25',deadline_time='06:30',deadline_timezone='UTC')
        for field in ('project.buyer_name','project.title','procurement.status','procurement.deadline_date','assessment.commercial_relevance','assessment.project_categories'):
            r['evidence'].append({'field_path':field,'source_url':url,'excerpt':'Controlled test proof for '+field,'location':'test','checked_at':LATE.isoformat()})
        assert not semantic_errors(r,{'pln_batam':['www.plnbatam.com','plnbatam.com']},now=LATE)
        s=capture(r,extension=True)
        verified,meta=current_projection(r,s,now=LATE)
        assert verified['assessment']['decision']=='active' and meta['deadline_current_verified']
        blocked,meta=current_projection(r,None,now=LATE)
        assert blocked['assessment']['decision']=='pending_verification' and not meta['deadline_current_verified']
        r['contacts']=[]
        r['assessment']['decision']='pending_verification'
        promoted,meta=current_projection(r,s,now=LATE)
        assert promoted['assessment']['decision']=='active' and meta['deadline_current_verified']
