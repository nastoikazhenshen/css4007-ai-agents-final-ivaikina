"""Evidence-bounded model fact persistence and central-routing regression."""
from copy import deepcopy
from datetime import datetime, timezone
import json
import pytest

from integration.unified_registry import UnifiedRegistry
from integration.evidence_enrichment import review_proposals, apply_review
from tests.test_unified_registry import fake_future, NOW

URL='https://www.plnbatam.com/pengumuman-pengadaan/'
EMAIL='tender-office@example.org'
CONTACT_QUOTE='Unit Pengadaan dan Penawaran: hubungi tender-office@example.org untuk tender ini.'
DEADLINE_QUOTE='Batas akhir pemasukan penawaran tanggal 12 Desember 2026 pukul 13:30 WIB'


def make_run(*, missing_deadline=False, with_contact=False):
    run=fake_future()
    if missing_deadline:
        raw=run['tenders'][0]['raw_payload']
        raw['bid_deadline_at_utc']=None
        raw['deadline_at_utc']=None
    if with_contact:
        run['tenders'][0]['raw_payload']['evidence'].append({
            'evidence_id':'ev-contact-unit','source_url':URL,
            'locator':'Official PDF tender contact email','observed_at':NOW.isoformat(),
            'original_excerpt':CONTACT_QUOTE})
    return run


def proposal_contact(email=EMAIL,excerpt=CONTACT_QUOTE,url=URL):
    return {'contact_email':email,'contact_name':None,'evidence':[
        {'field_path':'contacts.email','source_url':url,'excerpt':excerpt}]}


def proposal_deadline(excerpt=DEADLINE_QUOTE,clock='13:30',zone='Asia/Jakarta'):
    return {'deadline':'2026-12-12','deadline_time':clock,'timezone':zone,
        'evidence':[{'field_path':'procurement.deadline_date','source_url':URL,'excerpt':excerpt}]}


def review(db,prop):
    record_id=db.inventory(now=NOW)[0]['record_id']
    return db.review_ai_facts(record_id,prop,now=NOW,model='unit-test')


def test_existing_canonical_remains_immutable_and_verified_contact_attached(tmp_path):
    with UnifiedRegistry(tmp_path/'u.db') as db:
        db.ingest_run(make_run(with_contact=True),now=NOW)
        rid=db.inventory(now=NOW)[0]['record_id']
        original=db.get(rid)
        outcome=review(db,proposal_contact())
        assert outcome['accepted']==1 and outcome['effective_applied']
        assert db.get(rid)==original
        effective=db.get_enriched(rid)
        assert effective['assessment']['decision']=='pending_verification'
        assert effective['procurement']['status']=='unknown'
        assert any(c.get('email')==EMAIL and c.get('verified') for c in effective['contacts'])
        assert db.inventory(now=NOW)[0]['contact_verified']
        assert json.loads(db.db.execute('SELECT tender_json FROM candidate_inbox').fetchone()[0])==effective
        assert db.db.execute('PRAGMA integrity_check').fetchone()[0]=='ok'


def test_llm_forged_evidence_cannot_be_accepted(tmp_path):
    with UnifiedRegistry(tmp_path/'u.db') as db:
        db.ingest_run(make_run(),now=NOW)
        rid=db.inventory(now=NOW)[0]['record_id']
        outcome=review(db,proposal_contact())
        assert outcome['accepted']==0
        assert len(db.db.execute('SELECT * FROM fact_reviews').fetchall())==1
        assert db.get_enriched(rid)==db.get(rid)


def test_model_provided_fake_domain_and_wrong_email_rejected(tmp_path):
    with UnifiedRegistry(tmp_path/'u.db') as db:
        db.ingest_run(make_run(with_contact=True),now=NOW)
        for prop in [proposal_contact(url='https://phishing.example/fake'),
                     proposal_contact(email='another@example.org')]:
            assert review(db,prop)['accepted']==0
        assert len(db.db.execute('SELECT review_hash FROM fact_reviews').fetchall())==2


def test_generic_corporate_contact_not_promoted(tmp_path):
    run=make_run()
    run['tenders'][0]['raw_payload']['evidence'].append({
       'evidence_id':'ev-other','source_url':URL,'locator':'Official footer email',
       'observed_at':NOW.isoformat(),
       'original_excerpt':'Company corporate email: info@example.org'})
    with UnifiedRegistry(tmp_path/'u.db') as db:
        db.ingest_run(run,now=NOW)
        assert review(db,proposal_contact('info@example.org','Company corporate email: info@example.org'))['accepted']==0


def test_verified_future_submission_date_without_email_remains_pending(tmp_path):
    with UnifiedRegistry(tmp_path/'u.db') as db:
        db.ingest_run(make_run(missing_deadline=True),now=NOW)
        rid=db.inventory(now=NOW)[0]['record_id']
        assert db.get(rid)['procurement']['deadline_date'] is None
        r=review(db,proposal_deadline())
        assert r['accepted']==1,r
        eff=db.get_enriched(rid)
        assert eff['procurement']['deadline_date']=='2026-12-12'
        assert eff['procurement']['deadline_time']=='13:30'
        assert eff['procurement']['deadline_timezone']=='Asia/Jakarta'
        assert eff['assessment']['decision']=='pending_verification'
        row=db.inventory(now=NOW)[0]
        assert row['pipeline_bucket']=='future_bid_evidenced'
        assert row['contact_needed'] is True
        assert len(row['contacts'])==0


def test_registration_date_not_bid_deadline(tmp_path):
    run=make_run(missing_deadline=True)
    run['tenders'][0]['raw_payload']['evidence'][0]['original_excerpt']='Batas akhir pendaftaran 12 Desember 2026 pukul 13:30 WIB'
    with UnifiedRegistry(tmp_path/'u.db') as db:
        db.ingest_run(run,now=NOW)
        prop=proposal_deadline('Batas akhir pendaftaran 12 Desember 2026 pukul 13:30 WIB')
        assert review(db,prop)['accepted']==0
        assert db.inventory(now=NOW)[0]['pipeline_bucket']=='deadline_unknown'


def test_bogus_timezone_or_time_rejected(tmp_path):
    with UnifiedRegistry(tmp_path/'u.db') as db:
        db.ingest_run(make_run(missing_deadline=True),now=NOW)
        assert review(db,proposal_deadline(zone='Europe/London'))['accepted']==0
        assert review(db,proposal_deadline(clock='15:30'))['accepted']==0


def test_model_cannot_change_active_or_status(tmp_path):
    with UnifiedRegistry(tmp_path/'u.db') as db:
        db.ingest_run(make_run(missing_deadline=True),now=NOW)
        prop=proposal_deadline()
        prop.update({'status':'open','decision':'active','commercial_relevance':'relevant'})
        assert review(db,prop)['accepted']==1
        rid=db.inventory(now=NOW)[0]['record_id']
        assert db.get_enriched(rid)['assessment']['decision']=='pending_verification'
        assert db.db.execute('SELECT state FROM candidate_inbox').fetchone()[0]=='pending_verification'


def test_review_idempotent_and_source_revision_change_requires_reverify(tmp_path):
    with UnifiedRegistry(tmp_path/'u.db') as db:
        run=make_run(with_contact=True)
        db.ingest_run(run,now=NOW)
        rid=db.inventory(now=NOW)[0]['record_id']
        a=review(db,proposal_contact());b=review(db,proposal_contact())
        assert a['review_hash']==b['review_hash']
        assert db.db.execute('SELECT COUNT(*) FROM fact_reviews').fetchone()[0]==1
        changed=deepcopy(run)
        changed['run_id']='next-official-run'
        changed['finished_at']='2026-11-28T07:00:00+00:00'
        changed['tenders'][0]['description_original']='Changed source contents, check new evidence'
        db.ingest_run(changed,now=datetime(2026,11,28,tzinfo=timezone.utc))
        effective=db.get_enriched(rid)
        assert not any(c.get('email')==EMAIL and c.get('verified') for c in effective['contacts'])
        assert db.db.execute('SELECT COUNT(*) FROM fact_reviews').fetchone()[0]==1
        assert db.db.execute('SELECT COUNT(*) FROM observations').fetchone()[0]==2


def test_unauthorized_record_and_planned_project_rejected(tmp_path):
    with UnifiedRegistry(tmp_path/'u.db') as db:
        with pytest.raises(ValueError):db.review_ai_facts('not_present',proposal_contact())
        assert db.db.execute('SELECT COUNT(*) FROM fact_reviews').fetchone()[0]==0


def test_original_67_indonesia_can_be_replayed_with_review_system(tmp_path):
    from pathlib import Path
    root=Path(__file__).resolve().parents[1]/'collectors/indonesia/fixtures/collector_runs'
    runs=[json.loads(p.read_text()) for p in sorted(root.glob('*.json'))]
    assert len(runs)==6 and sum(len(run['tenders']) for run in runs)==67
    with UnifiedRegistry(tmp_path/'u.db') as db:
        for run in runs:db.ingest_run(run,now=NOW)
        assert db.count()==67
        first=db.inventory(now=NOW)[0]
        assert db.review_ai_facts(first['record_id'],{'contact_email':'invented@example.org'},now=NOW)['accepted']==0
        assert db.count()==67
        assert db.db.execute('PRAGMA integrity_check').fetchone()[0]=='ok'


def test_stale_submitted_deadline_evidence_not_promoted(tmp_path):
    run=make_run(missing_deadline=True)
    run['tenders'][0]['raw_payload']['evidence'][0]['observed_at']='2026-11-20T00:00:00+00:00'
    with UnifiedRegistry(tmp_path/'u.db') as db:
        db.ingest_run(run,now=NOW)
        r=review(db,proposal_deadline())
        assert r['accepted']==0
        assert any(e['reason']=='source_evidence_stale_or_undated' for e in r['rejected'])
        assert db.inventory(now=NOW)[0]['pipeline_bucket']=='deadline_unknown'


def test_no_finished_json_creates_review_record_not_new_contact(tmp_path):
    with UnifiedRegistry(tmp_path/'u.db') as db:
        db.ingest_run(make_run(with_contact=True),now=NOW)
        rid=db.inventory(now=NOW)[0]['record_id']
        out=db.review_ai_facts(rid,None,now=NOW,model='nemotron-test')
        assert out['accepted']==0 and out['rejected'][0]['reason']=='missing_or_invalid_model_json'
        assert db.db.execute('select count(*) from fact_reviews').fetchone()[0]==1
        assert db.get(rid)==db.get_enriched(rid)


def test_same_source_replay_preserves_verified_effective_in_inbox(tmp_path):
    with UnifiedRegistry(tmp_path/'u.db') as db:
        run=make_run(with_contact=True)
        assert db.ingest_run(run,now=NOW)['valid']==1
        rid=db.inventory(now=NOW)[0]['record_id']
        assert db.review_ai_facts(rid,proposal_contact(),now=NOW)['accepted']==1
        saved=json.loads(db.db.execute('SELECT tender_json FROM candidate_inbox').fetchone()[0])
        assert db.ingest_run(run,now=NOW)['valid']==1
        again=json.loads(db.db.execute('SELECT tender_json FROM candidate_inbox').fetchone()[0])
        assert again==saved==db.get_enriched(rid)
        assert db.get(rid)!=saved


def test_source_revision_change_removes_stale_effective_in_inbox(tmp_path):
    with UnifiedRegistry(tmp_path/'u.db') as db:
        run=make_run(with_contact=True)
        db.ingest_run(run,now=NOW)
        rid=db.inventory(now=NOW)[0]['record_id']
        assert db.review_ai_facts(rid,proposal_contact(),now=NOW)['accepted']==1
        changed=deepcopy(run)
        changed['run_id']='new_source_revision_2'
        changed['finished_at']='2026-11-28T05:00:00+00:00'
        changed['tenders'][0]['description_original']='Fresh changed source with no new contact evidence'
        db.ingest_run(changed,now=datetime(2026,11,28,tzinfo=timezone.utc))
        stored=json.loads(db.db.execute('SELECT tender_json FROM candidate_inbox').fetchone()[0])
        assert stored==db.get_enriched(rid)==db.get(rid)
        assert not any(c.get('email')==EMAIL and c.get('verified') for c in stored['contacts'])


def test_older_collector_replay_does_not_overwrite_newer_inbox_revision(tmp_path):
    with UnifiedRegistry(tmp_path/'u.db') as db:
        old=make_run(with_contact=True)
        db.ingest_run(old,now=NOW)
        newer=deepcopy(old)
        newer['run_id']='later_2026_11_28'
        newer['finished_at']='2026-11-28T14:00:00+00:00'
        newer['tenders'][0]['description_original']='Newer official corrected description'
        db.ingest_run(newer,now=datetime(2026,11,28,14,tzinfo=timezone.utc))
        rid=db.inventory(now=NOW)[0]['record_id']
        assert db.get(rid)['project']['description']=='Newer official corrected description'
        db.ingest_run(old,now=NOW)
        assert db.get(rid)['project']['description']=='Newer official corrected description'
        inbox=db.db.execute('SELECT raw_json,tender_json FROM candidate_inbox WHERE record_id=?',(rid,)).fetchone()
        assert json.loads(inbox[0])['description_original']=='Newer official corrected description'
        assert json.loads(inbox[1])==db.get_enriched(rid)
        assert db.db.execute('PRAGMA integrity_check').fetchone()[0]=='ok'

def test_successive_contact_and_deadline_reviews_preserve_both_facts(tmp_path):
    with UnifiedRegistry(tmp_path/'u.db') as db:
        run=make_run(missing_deadline=True,with_contact=True)
        db.ingest_run(run,now=NOW)
        rid=db.inventory(now=NOW)[0]['record_id']
        assert review(db,proposal_contact())['accepted']==1
        assert review(db,proposal_deadline())['accepted']==1
        effective=db.get_enriched(rid)
        assert any(c.get('email')==EMAIL and c.get('verified') for c in effective['contacts'])
        assert effective['procurement']['deadline_date']=='2026-12-12'
        assert effective['assessment']['decision']=='pending_verification'
        assert json.loads(db.db.execute('SELECT tender_json FROM candidate_inbox').fetchone()[0])==effective
        assert review(db,proposal_contact())['replayed']
        assert db.db.execute('SELECT COUNT(*) FROM fact_reviews').fetchone()[0]==2
        assert db.get(rid)['procurement']['deadline_date'] is None
