"""Synthetic regression tests for model selection, not live quality evidence."""
import json
from agent.evidence_selection import evidence_options,materialize_selection
from tests.test_verified_fact_review import make_run,CONTACT_QUOTE,DEADLINE_QUOTE,EMAIL,URL
from tests.test_unified_registry import NOW
from integration.unified_registry import UnifiedRegistry

def test_selection_to_sqlite_then_replay(tmp_path):
    run=make_run(missing_deadline=True,with_contact=True)
    with UnifiedRegistry(tmp_path/'r.db') as db:
        db.ingest_run(run,now=NOW)
        rid=db.inventory(now=NOW)[0]['record_id']
        record=db.get_enriched(rid)
        ev=[{'source_url':URL,'field_path':'contacts.email','excerpt':CONTACT_QUOTE,'checked_at':NOW.isoformat()},
            {'source_url':URL,'field_path':'procurement.deadline_date','excerpt':DEADLINE_QUOTE,'checked_at':NOW.isoformat()}]
        options=evidence_options(record,ev,now=NOW)
        assert len(options)==2
        raw=json.dumps({'selected_evidence_ids':list(options)})
        proposal,ids=materialize_selection(raw,options)
        assert len(ids)==2 and proposal['contact_email']==EMAIL
        result=db.review_ai_facts(rid,proposal,tool_evidence=ev,model='synthetic-selection-control',now=NOW)
        assert result['accepted']==2
        enriched=db.get_enriched(rid)
        assert enriched['assessment']['decision']=='pending_verification'
        db.ingest_run(run,now=NOW)
        assert db.get_enriched(rid)==enriched
        assert db.db.execute('PRAGMA integrity_check').fetchone()[0]=='ok'

def test_selection_rejects_invented_ids_or_status_and_allows_abstention():
    options={'ev_valid':{'contact_email':'a@example.org','evidence':[]}}
    assert materialize_selection('{"selected_evidence_ids":["ev_fake"]}',options) is None
    assert materialize_selection('{"selected_evidence_ids":["ev_valid"],"status":"active"}',options) is None
    assert materialize_selection('{"selected_evidence_ids":["ev_valid","ev_valid"]}',options) is None
    proposal,ids=materialize_selection('{"selected_evidence_ids":[]}',options)
    assert not ids and proposal['contact_email'] is None

def test_selection_never_trusts_unlinked_source_or_registration(tmp_path):
    with UnifiedRegistry(tmp_path/'r.db') as db:
        db.ingest_run(make_run(missing_deadline=True),now=NOW)
        rid=db.inventory(now=NOW)[0]['record_id']
        ev=[{'source_url':'https://evil.example/tender','field_path':'contacts.email','excerpt':CONTACT_QUOTE},
            {'source_url':URL,'field_path':'procurement.deadline_date','excerpt':'Registration 12 December 2026 at 13:30 WIB','checked_at':NOW.isoformat()}]
        assert not evidence_options(db.get(rid),ev,now=NOW)
