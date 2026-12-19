"""No-network data-loss, recovery and tamper regressions for persistent backend."""
from __future__ import annotations

from datetime import datetime,timezone
import gzip
import json
from pathlib import Path
import sqlite3
import zipfile

import httpx
import pytest

from collectors.common.config import load
from collectors.common.pagination import Pager,Page
from collectors.common.runtime import CollectorState, Fetcher
from scripts.durable_backup import make_backup,restore_backup,verify_backup


def setup_dataset(root):
    root=Path(root)
    captures=root/'captures'
    state_dir=captures/'US'/'us_sam'/'state'
    state=CollectorState(state_dir)
    state.raw('us_sam','https://api.sam.gov/opportunities/v2/search?api_key=REDACTED',
              datetime(2026,12,10,18,tzinfo=timezone.utc),
              b'{"opportunitiesData":[{"noticeId":"fixture"}],"totalRecords":1}')
    state.checkpoint('us_sam:mock',{'next_url':'https://api.sam.gov/search?api_key=REDACTED',
                                   'complete':False,'received':1})
    state.close()
    (captures/'US'/'us_sam').mkdir(parents=True,exist_ok=True)
    (captures/'US'/'us_sam'/'collector_run.json').write_text(
        '{"source_id":"us_sam","run_status":"partial"}')
    docs=captures/'US'/'us_sam'/'documents'
    docs.mkdir(parents=True)
    (docs/'original.pdf').write_bytes(b'%PDF-1.4\nfixture')
    # A live SQLite WAL may contain changes absent from the primary file.
    registry=root/'unified_registry.sqlite3'
    db=sqlite3.connect(registry)
    db.execute('PRAGMA journal_mode=WAL')
    db.execute('CREATE TABLE leads(id TEXT PRIMARY KEY, original TEXT)')
    db.execute('INSERT INTO leads VALUES (?,?)',('fixture','keep this record'))
    db.commit()
    return captures,registry,db


def test_online_sqlite_snapshot_preserves_wal_raw_pages_and_documents(tmp_path):
    captures,registry,db=setup_dataset(tmp_path)
    try:
        zip_path=tmp_path/'backup.zip'
        report=make_backup(registry,captures,zip_path)
        assert report['file_count']>=4
        assert report['source_count']>=1
        assert report['schema']=='tenderscout.backup.v1'
        assert verify_backup(zip_path)['file_count']==report['file_count']
        saved=restore_backup(zip_path,tmp_path/'recovered')
        assert saved['sqlite_integrity']=='ok'
        with sqlite3.connect(saved['registry']) as con:
            assert con.execute('SELECT original FROM leads').fetchone()[0]=='keep this record'
        with sqlite3.connect(tmp_path/'recovered/captures/US/us_sam/state/indonesia.sqlite') as con:
            assert con.execute('SELECT COUNT(*) FROM raw').fetchone()[0]==1
            assert json.loads(con.execute('SELECT payload FROM checkpoints').fetchone()[0])['received']==1
            assert b'fixture' in gzip.decompress(con.execute('SELECT body FROM raw').fetchone()[0])
        assert (tmp_path/'recovered/captures/US/us_sam/documents/original.pdf').read_bytes().startswith(b'%PDF')
        with zipfile.ZipFile(zip_path) as z:
            assert not any('api_key=' in name for name in z.namelist())
    finally:db.close()


def test_corrupted_backup_rejected_before_restore_changes(tmp_path):
    captures,registry,db=setup_dataset(tmp_path)
    try:
        src=tmp_path/'full.zip';make_backup(registry,captures,src)
        bad=tmp_path/'bad.zip'
        with zipfile.ZipFile(src) as zin,zipfile.ZipFile(bad,'w') as zout:
            for filename in zin.namelist():
                content=zin.read(filename)
                if filename.endswith('collector_run.json'):content+=b'ALTERED'
                zout.writestr(filename,content)
        with pytest.raises(ValueError,match='checksum|size mismatch'):
            verify_backup(bad)
        with pytest.raises(ValueError):
            restore_backup(bad,tmp_path/'restore_failed')
        assert not (tmp_path/'restore_failed').exists()
        assert sqlite3.connect(registry).execute('SELECT count(*) FROM leads').fetchone()[0]==1
    finally:db.close()


def test_restore_does_not_overwrite_existing_live_database(tmp_path):
    captures,registry,db=setup_dataset(tmp_path)
    try:
        archive=tmp_path/'safe.zip';make_backup(registry,captures,archive)
        existing=tmp_path/'live';existing.mkdir()
        (existing/'registry.sqlite3').write_bytes(b'original-production-database')
        with pytest.raises(FileExistsError):restore_backup(archive,existing)
        assert (existing/'registry.sqlite3').read_bytes()==b'original-production-database'
        with pytest.raises(FileExistsError):make_backup(registry,captures,archive)
    finally:db.close()


def test_symlink_is_not_copied_into_private_archive(tmp_path):
    captures,registry,db=setup_dataset(tmp_path)
    try:
        unsafe=captures/'US'/'us_sam'/'api_key_secret.json'
        unsafe.write_text('TEST-SHOULD-NOT-COPY')
        (captures/'US'/'us_sam'/'link.pdf').symlink_to(unsafe)
        dest=tmp_path/'safe.zip';make_backup(registry,captures,dest)
        with zipfile.ZipFile(dest) as zipf:
            assert not any('api_key_secret' in n or 'link.pdf' in n for n in zipf.namelist())
    finally:db.close()


def test_pagination_preserved_after_network_error_then_new_process_resume(tmp_path,monkeypatch):
    monkeypatch.setenv('SAM_API_KEY','UNIT-TEST')
    url='https://api.sam.gov/opportunities/v2/search?api_key=UNIT-TEST'
    next_url=url+'&offset=1'
    count={'page1':0,'page2':0}
    def first(req):
        if 'offset' in req.url.params:
            count['page2']+=1
            return httpx.Response(429,json={'error':'quota exceeded'})
        count['page1']+=1
        return httpx.Response(200,json={'items':[{'id':'one'}],'total':2,'next':next_url})
    conf=load('us_sam');state=CollectorState(tmp_path/'sam_state')
    with httpx.Client(transport=httpx.MockTransport(first)) as client:
        fetch=Fetcher(conf,state,client=client,sleep=lambda _:None,interval=0)
        parse=lambda obj,_url:Page(obj['items'],obj.get('next'),obj['total'])
        pager=Pager(fetch,'sam-fixture',url,parse,lambda r:r['id']).collect()
    assert not pager.complete and len(pager.rows)==1
    assert pager.error.code=='http_429'
    assert count=={'page1':1,'page2':1}
    state.close()
    def second(req):
        assert req.url.params['offset']=='1'
        return httpx.Response(200,json={'items':[{'id':'two'}],'total':2,'next':None})
    state=CollectorState(tmp_path/'sam_state')
    with httpx.Client(transport=httpx.MockTransport(second)) as client:
        fetch=Fetcher(conf,state,client=client,sleep=lambda _:None,interval=0)
        resumed=Pager(fetch,'sam-fixture',url,parse,lambda r:r['id'],resume=True).collect()
    assert resumed.complete and len(resumed.rows)==2
    assert [x[0]['id'] for x in resumed.rows]==['one','two']
    state.close()


def test_opt_in_backup_cli_writes_parseable_receipt_without_network(monkeypatch,tmp_path):
    from scripts import tenderscout_sync as sync
    from scripts import durable_backup
    registry=tmp_path/'registry.sqlite3'
    registry.write_bytes(b'placeholder; CLI stub does not open database')
    out=tmp_path/'reports'
    backups=tmp_path/'backups'
    def fake_ingest(args):
        return {'snapshot':{'total':1},'source_run_count':1,
                'candidate_inbox_count':1,'sqlite_integrity':'ok','errors':[]}
    def fake_backup(db,captures,dest):
        assert str(db)==str(registry)
        assert dest.parent==backups
        return {'file_count':2,'total_uncompressed_bytes':2048}
    monkeypatch.setattr(sync,'ingest',fake_ingest)
    monkeypatch.setattr(durable_backup,'make_backup',fake_backup)
    monkeypatch.setattr('sys.argv',['tenderscout_sync.py','ingest',
        '--db',str(registry),'--output',str(out),'--backup-dir',str(backups)])
    sync.main()
    report=json.loads((out/'backup_receipt.json').read_text())
    assert report['file_count']==2
    assert report['verified'] is True
