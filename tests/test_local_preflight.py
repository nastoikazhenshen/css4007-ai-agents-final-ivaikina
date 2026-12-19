"""Local preflight is deliberately offline, keyless, and non-destructive."""
import sqlite3

from scripts.local_preflight import preflight


def test_preflight_initializes_empty_local_folders_without_inventing_records(tmp_path,monkeypatch):
    # Interpreter and imports are checked in the running test environment.
    result=preflight(tmp_path/'registry.sqlite3',tmp_path/'captures',
        tmp_path/'backups',initialize=True)
    assert not result['database_exists']
    assert result['sqlite_integrity']=='not_created'
    assert result['network_requests_made']==result['model_requests_made']==0
    assert (tmp_path/'captures').is_dir() and (tmp_path/'backups').is_dir()


def test_preflight_reports_existing_real_sqlite_without_mutating_it(tmp_path):
    db=tmp_path/'registry.sqlite3'
    with sqlite3.connect(db) as con:
        con.execute('CREATE TABLE leads(record_id TEXT)')
        con.execute('INSERT INTO leads VALUES (?)',('retained',))
        con.execute('CREATE TABLE source_runs(run_id TEXT)')
        con.execute('INSERT INTO source_runs VALUES (?)',('r1',))
    original=db.read_bytes()
    result=preflight(db,tmp_path/'captures',tmp_path/'backups')
    assert result['database_exists']
    assert result['canonical_leads']==1 and result['stored_source_runs']==1
    assert result['sqlite_integrity']=='ok'
    assert db.read_bytes()==original
    assert result['network_requests_made']==0
