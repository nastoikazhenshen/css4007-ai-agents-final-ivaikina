"""Quality acceptance tests: no network or modifications to Indonesia collectors."""
import hashlib
import json
from copy import deepcopy
from pathlib import Path

from integration.live_quality import (
    audit_candidate, is_direct_official_url, is_official_url,
    _contact_evidence, _documents, rollup, empty_source_quality,
)
from integration.collector_to_tender import to_tender
from integration.candidate_store import CandidateInbox
from integration.pipeline import process_run

ROOT = Path(__file__).resolve().parents[1]
FOLDER = ROOT / 'collectors' / 'indonesia' / 'fixtures' / 'collector_runs'


def _runs():
    if not FOLDER.is_dir():
        import pytest
        pytest.skip('Requires source data from Indonesia collector merged into main')
    return {p.stem: json.loads(p.read_text()) for p in FOLDER.glob('*.json')}


def _one(source='pln_batam'):
    run = _runs()[source]
    notice = deepcopy(next(x for x in run['tenders'] if (x['raw_payload'].get('contacts') or [])))
    return run, notice


def _audit(run, notice, tmp_path):
    tender = to_tender(run, notice)
    db = CandidateInbox(tmp_path/'quality.sqlite3')
    db.upsert(notice, tender)
    result = audit_candidate(run, notice, tender, db, file_root=tmp_path)
    db.close()
    return result


def test_official_host_exact_and_subdomain_not_lookalikes():
    assert is_official_url('https://www.plnbatam.com/x.pdf','pln_batam')
    assert not is_official_url('https://www.plnbatam.com.evil.io/x.pdf','pln_batam')
    assert not is_official_url('http://www.plnbatam.com/x.pdf','pln_batam')
    assert not is_official_url('https://user@plnbatam.com/x.pdf','pln_batam')
    assert not is_official_url('https://search.worldbank.org/api/v2/procnotices','pln_batam')
    assert not is_direct_official_url({'tender_url':'https://www.plnbatam.com/pengumuman-pengadaan/',
                                       'listing_url':'https://www.plnbatam.com/pengumuman-pengadaan/'},'pln_batam')


def test_pln_email_only_verified_with_procurement_context(tmp_path):
    run, notice = _one()
    result = _audit(run, notice, tmp_path)
    assert result['has_email']
    assert result['has_verified_procurement_email']
    assert all(c['evidence_url'] for c in result['contact_evidence'] if c['verified_procurement_email'])
    misleading = deepcopy(notice)
    for ev in misleading['raw_payload']['evidence']:
        if 'procurement email' in (ev.get('locator') or '').lower():
            ev['original_excerpt'] = 'Other department reference: ' + (
                misleading['raw_payload']['contacts'][0]['email'] or '')
    misleading_audit = _audit(run, misleading, tmp_path)
    assert misleading_audit['has_email']
    assert not misleading_audit['has_verified_procurement_email']
    assert misleading_audit['has_unverified_email']


def test_contact_evidence_must_be_linked_and_on_official_url(tmp_path):
    run, notice = _one()
    contact = notice['raw_payload']['contacts'][0]
    verified, role, _, _ = _contact_evidence(contact,notice,run['source_id'])
    assert verified and role
    spoof = deepcopy(notice)
    e = next(e for e in spoof['raw_payload']['evidence'] if e['evidence_id'] in contact['evidence_ids'])
    e['source_url'] = 'https://plnbatam.com.attacker.example/fake.pdf'
    assert not _contact_evidence(spoof['raw_payload']['contacts'][0],spoof,run['source_id'])[1]
    spoof['raw_payload']['contacts'][0]['evidence_ids']=['some_other_id']
    assert not _contact_evidence(spoof['raw_payload']['contacts'][0],spoof,run['source_id'])[0]


def test_world_bank_structured_contact_requires_matching_notice_id(tmp_path):
    run, notice = _one('world_bank')
    original = _audit(run, notice, tmp_path)
    assert original['has_verified_procurement_email']
    assert original['contact_evidence'][0]['reason'] == 'official_api_contact_field'
    spoof = deepcopy(notice)
    for ev in spoof['raw_payload']['evidence']:
        if 'contact_*' in (ev.get('locator') or ''):
            ev['locator'] = '$.procnotices[id=OP00000000].contact_*'
    assert not _audit(run,spoof,tmp_path)['has_verified_procurement_email']


def test_sparse_card_survives_and_stays_pending(tmp_path):
    run, notice = _one()
    notice['raw_payload']['contacts'] = []
    notice['contact_hints'] = []
    notice['raw_payload']['documents'] = []
    notice['documents'] = []
    notice['tender_url'] = None
    notice['title_original'] = None
    notice['raw_payload']['title_original'] = None
    notice['raw_payload']['tender_url'] = None
    # Canonical CollectorRun permits null title/direct URL, provided a listing URL exists.
    run = deepcopy(run)
    run['tenders'] = [notice]
    run['metrics']['records_emitted'] = 1
    db=CandidateInbox(tmp_path/'sparse.sqlite3')
    converted=process_run(run,inbox=db)
    assert len(converted)==db.count()==1
    card = audit_candidate(run,notice,converted[0][0],db,file_root=tmp_path)
    assert card['no_contacts']
    assert not card['title_present'] and not card['tender_url_present']
    assert card['sqlite_raw_preserved'] and card['sqlite_tender_preserved']
    assert card['route']=='pending_verification'
    db.close()


def test_saved_pdf_requires_matching_sha_and_safe_path(tmp_path):
    root = tmp_path/'run'
    root.mkdir()
    blob=b'%PDF-1.4\nexample\n'
    doc=root/'x.pdf';doc.write_bytes(blob)
    notice={'raw_payload':{'documents':[{'source_url':'https://www.plnbatam.com/wp-content/uploads/2026/01/x.pdf',
      'document_kind':'tender_document','download_status':'downloaded','local_path':str(doc),
      'sha256':hashlib.sha256(blob).hexdigest()}]}}
    stats,issues=_documents(notice,root)
    assert stats['pdf_references']==1 and stats['saved_files_sha256_verified']==1 and not issues
    notice['raw_payload']['documents'][0]['sha256']='0'*64
    bad,issues=_documents(notice,root)
    assert bad['saved_files_hash_mismatch']==1 and issues
    notice['raw_payload']['documents'][0]['local_path']=str(tmp_path/'outside.pdf')
    dubious,issues=_documents(notice,root)
    assert dubious['saved_files_unverifiable']==1


def test_snapshot_full_quality_audit_67_and_no_change(tmp_path):
    runs = _runs()
    assert set(runs)=={'pln_batam','world_bank','pln_eproc','pln_vms','spse_esdm','spse_jabarprov'}
    inbox=CandidateInbox(tmp_path/'snapshot.sqlite3')
    rows=[]
    quality_by_src={key: empty_source_quality(key) for key in runs}
    for source, run in sorted(runs.items()):
        outputs=process_run(run,inbox=inbox)
        quality=[audit_candidate(run,notice,tender,inbox,file_root=tmp_path)
                 for notice,(tender,op) in zip(run['tenders'],outputs,strict=True)]
        rows.extend(quality)
        quality_by_src[source]['quality']=rollup(quality)
    assert len(rows)==inbox.count()==67
    overall=rollup(rows)
    assert overall['candidates']==67
    assert overall['with_email']==31
    assert overall['documents']==26
    assert overall['pdf_references'] == 26
    assert overall['raw_sqlite_preserved']==67
    assert overall['tender_sqlite_preserved']==67
    assert overall['normalized_fields_preserved']==67
    assert overall['active']==0
    assert quality_by_src['pln_batam']['quality']['candidates']==26
    assert quality_by_src['world_bank']['quality']['candidates']==41
    assert all(row['country_preserved'] for row in rows)
    original_changes=inbox.db.total_changes
    for run in runs.values(): process_run(run,inbox=inbox)
    assert inbox.db.total_changes==original_changes
    assert inbox.db.execute('PRAGMA integrity_check').fetchone()[0]=='ok'
    inbox.close()


def test_live_acceptance_report_all_six_sources_without_network(tmp_path, monkeypatch):
    """Exercise the real acceptance CLI using copied snapshots, not an actual crawl.

    Only the CI job performs live HTTP; this checks report wiring + persistence.
    """
    import sys
    import shutil
    from types import SimpleNamespace
    from scripts import verify_indonesia_live

    def fake_subprocess(cmd, **kwargs):
        output_dir = Path(cmd[cmd.index('--output') + 1])
        target = output_dir / 'collector_runs'
        target.mkdir(parents=True)
        for file in FOLDER.glob('*.json'):
            shutil.copy2(file,target / file.name)
        return SimpleNamespace(returncode=0, stdout='offline fixture', stderr='')

    monkeypatch.setattr(verify_indonesia_live.subprocess, 'run', fake_subprocess)
    monkeypatch.setattr(sys, 'argv', ['verify_indonesia_live.py', '--output-dir',str(tmp_path/'accept')])
    assert verify_indonesia_live.main() == 0
    dest = tmp_path/'accept'
    report = json.loads((dest/'live_acceptance.json').read_text())
    quality = report['quality_totals']
    assert len(report['source_quality']) == 6
    assert len(report['candidate_quality']) == 67
    assert report['counts']['notices_collected'] == 67
    assert quality['with_email'] == 31
    assert quality['with_verified_procurement_email'] <= quality['with_email']
    assert quality['with_unverified_email'] <= quality['with_email']
    assert quality['raw_sqlite_preserved'] == 67
    assert quality['normalized_fields_preserved'] == 67
    assert quality['active'] == 0
    assert report['pipeline_errors'] == []
    assert len((dest/'candidate_quality.csv').read_text().splitlines())==68
    for sid in ('spse_esdm', 'spse_jabarprov', 'pln_vms','pln_eproc'):
        assert report['source_quality'][sid]['quality']['candidates'] == 0


def test_tender_record_uses_same_contact_role_proof(tmp_path):
    run, notice = _one('world_bank')
    ok = to_tender(run,notice)
    assert any(c['verified'] and c['kind'] == 'tender_specific' and c['evidence_url']
               for c in ok['contacts'])
    spoof=deepcopy(notice)
    for ev in spoof['raw_payload']['evidence']:
        if 'contact_*' in (ev.get('locator') or ''):
            ev['locator']='$.procnotices[id=OP00000000].contact_*'
    flagged=to_tender(run,spoof)
    assert all(not c['verified'] for c in flagged['contacts'])
    assert all(c['kind']=='generic_corporate' for c in flagged['contacts'])
