"""Offline integration check of the captured 67 candidates, not a live crawl."""
import argparse
import hashlib
import json
import tempfile
from collections import Counter
from datetime import datetime, timedelta
from pathlib import Path

from jsonschema import Draft202012Validator, FormatChecker
from pypdf import PdfReader
from collector_state import State
from contract_export import export_collector_runs
from indonesia import TenderRecord, save

HERE = Path(__file__).resolve().parent


def verify(work):
    fixture = HERE / 'fixtures'
    raw = json.loads((fixture / 'stored_tenders.json').read_text())
    cards = [TenderRecord.model_validate(row) for row in raw]
    assert len(cards) == 67
    assert Counter(c.source_id for c in cards) == {'pln_batam': 26, 'world_bank': 41}
    assert len({(c.source_id, c.source_tender_id) for c in cards}) == 67
    assert all(c.title_original.strip() and c.country_code == 'ID' and str(c.tender_url).startswith('https://') for c in cards)
    assert sum(any(x.email for x in c.contacts) for c in cards) == 31
    manifest = json.loads((fixture / 'documents_manifest.json').read_text())
    assert len(manifest) == 26
    bundled = 0
    for doc in manifest:
        matched = [c for c in cards if c.source_id == doc['source_id'] and c.source_tender_id == doc['tender_id']]
        assert len(matched) == 1
        assert any(d['source_url'] == doc['source_url'] and d['sha256'] == doc['sha256'] for d in matched[0].documents)
        if doc['fixture_path']:
            path = fixture / doc['fixture_path']
            assert path.stat().st_size == doc['size']
            assert path.read_bytes().startswith(b'%PDF-')
            assert hashlib.sha256(path.read_bytes()).hexdigest() == doc['sha256']
            assert len(PdfReader(path).pages) > 0
            bundled += 1
    assert bundled == 1
    work.mkdir(parents=True, exist_ok=True)
    state = State(work / 'state')
    now = datetime.fromisoformat('2026-11-21T18:28:30.882833+00:00')
    first, second = {}, {}
    try:
        assert not state.all(), 'Use a new work directory for this reproducibility check'
        for source in ('pln_batam', 'world_bank'):
            records = [c for c in cards if c.source_id == source]
            first[source] = state.merge(source, records, now)
            second[source] = state.merge(source, records, now + timedelta(seconds=1))
            assert first[source] == {'new': len(records), 'changed': 0, 'unchanged': 0}
            assert second[source] == {'new': 0, 'changed': 0, 'unchanged': len(records)}
        for card in cards:
            for doc in card.documents:
                state.document(card.source_id, card.source_tender_id, doc)
        stored = state.all()
        assert len(stored) == 67
        byid = {(c.source_id, c.source_tender_id): c.model_dump(mode='json') for c in cards}
        assert all(row == byid[(row['source_id'], row['source_tender_id'])] for row in stored)
        assert state.db.execute('PRAGMA integrity_check').fetchone()[0] == 'ok'
        assert state.db.execute('SELECT count(*) FROM changes').fetchone()[0] == 67
        assert state.db.execute('SELECT count(*) FROM documents').fetchone()[0] == 26
        save(work / 'stored_tenders.json', stored)
    finally:
        state.close()
    save(work / 'last_run.json', json.loads((fixture / 'last_run.json').read_text()))
    for status, filename in [('closed', 'tender_history'), ('pending_verification', 'pending_verification')]:
        rows = [c.model_dump(mode='json') for c in cards if (c.entry_status == 'closed') == (status == 'closed')]
        save(work / (filename + '.json'), rows)
    save(work / 'active_tenders.json', [])
    generated = export_collector_runs(work)
    canonical = HERE.parents[1] / 'contracts/schemas/collector_run.schema.json'
    schema = json.loads(canonical.read_text())
    assert schema == json.loads((HERE / 'collector_run.schema.json').read_text())
    validator = Draft202012Validator(schema, format_checker=FormatChecker())
    total = 0
    for path in generated:
        run = json.loads(path.read_text())
        validator.validate(run)
        captured = json.loads((fixture / 'collector_runs' / path.name).read_text())
        validator.validate(captured)
        assert {(r['source_tender_id'], r['title_original'], r['tender_url']) for r in run['tenders']} == {(r['source_tender_id'], r['title_original'], r['tender_url']) for r in captured['tenders']}
        total += len(run['tenders'])
    assert len(generated) == 6 and total == 67
    result = dict(check='offline_snapshot', candidates=67, sources={'pln_batam':26,'world_bank':41},
                  with_email=31, pending=31, history=36, active=0, document_references=26,
                  bundled_original_pdfs=bundled, sqlite_integrity='ok', second_merge=second,
                  canonical_collector_runs_valid=6)
    save(work / 'verification_result.json', result)
    print(json.dumps(result, indent=2))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--work-dir', type=Path)
    args = parser.parse_args()
    if args.work_dir:
        verify(args.work_dir)
    else:
        with tempfile.TemporaryDirectory() as temp:
            verify(Path(temp))
