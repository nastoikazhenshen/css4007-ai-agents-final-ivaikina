"""Deadline visibility is distinct from authoritative current bid validity."""
import csv
import json

import pytest

from integration.deadline_display import deadline_display_fields,source_deadline_parts
from integration.unified_registry import UnifiedRegistry
from pathlib import Path
from datetime import datetime,timezone

NOW=datetime(2026,11,27,9,0,tzinfo=timezone.utc)
FIX=Path(__file__).resolve().parents[1]/'tests/fixtures/collector_run_dayone_handoff.json'

def fake_future():
    run=json.loads(FIX.read_text(encoding='utf-8'))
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
    return run


@pytest.mark.parametrize('stamp,day,clock,zone,kind',[
    ('2026-12-22T09:00:00','2026-12-22','09:00',None,'unspecified'),
    ('2027-01-18T09:30:00','2027-01-18','09:30',None,'unspecified'),
    ('2026-12-12T13:30:00+07:00','2026-12-12','13:30','UTC+07:00','fixed_offset'),
    ('2026-12-12T06:30:00Z','2026-12-12','06:30','UTC+00:00','fixed_offset'),
    ('2027-01-14','2027-01-14',None,None,'unspecified'),
])
def test_source_deadline_keeps_original_walltime_without_guessing_zone(stamp,day,clock,zone,kind):
    parts=source_deadline_parts(stamp)
    assert parts=={'date':day,'time':clock,'timezone':zone,'timezone_type':kind}


@pytest.mark.parametrize('stamp',['2026-02-31T09:00:00',
    '2026-13-10T09:00:00','2026-12-22Tbad','2026-12-22 some guessing',
    '',None,{'date':'2026-12-22'}])
def test_unparseable_source_deadline_is_not_a_display_date(stamp):
    assert source_deadline_parts(stamp) is None


def test_source_native_is_visible_without_promoting_unverified_current_date():
    view=deadline_display_fields({'bid_deadline':None},
        {'deadline_text':'2026-12-22T09:00:00'},
        {'deadline_current_verified':False,'reason':'current_amendment_review_missing'})
    assert view['deadline_display_date']=='2026-12-22'
    assert view['deadline_display_time']=='09:00'
    assert view['deadline_display_timezone'] is None
    assert view['deadline_display_current_verified'] is False
    assert view['deadline_display_status']=='source_date_amendments_unverified'
    assert view['deadline_display_origin']=='source_native'


def test_canonical_date_is_not_overwritten_and_current_review_stays_distinct():
    item={'bid_deadline':'2027-01-20','bid_deadline_time':'14:00',
        'deadline_timezone':'America/Sao_Paulo'}
    result=deadline_display_fields(item,{'deadline_text':'2026-12-22T09:00:00'},
                                  {'deadline_current_verified':True})
    assert result['deadline_display_origin']=='canonical'
    assert result['deadline_display_date']=='2027-01-20'
    assert result['deadline_display_timezone']=='America/Sao_Paulo'
    assert result['deadline_display_status']=='current_verified'
    assert deadline_display_fields(item,{}, {'deadline_current_verified':False})[
        'deadline_display_status']=='canonical_date_current_unverified'


def test_real_registry_inventory_and_csv_preserve_source_date_as_display_only(tmp_path):
    run=fake_future()
    raw=run['tenders'][0]
    raw['raw_payload'].pop('bid_deadline_at_utc')
    raw['raw_payload'].pop('deadline_at_utc',None)
    raw['deadline_text']='2026-12-12T13:30:00'
    raw['raw_payload']['verification']={
        'submission_window_verified_open':True,'state':'open_verified',
        'proof_url':raw['tender_url'],'checked_at':NOW.isoformat()}
    with UnifiedRegistry(tmp_path/'database.sqlite3') as db:
        result=db.ingest_run(run,now=NOW)
        assert result['received']==result['valid']==1
        item=db.inventory(now=NOW)[0]
        assert item['bid_deadline'] is None
        assert item['deadline_display_date']=='2026-12-12'
        assert item['deadline_display_time']=='13:30'
        assert item['deadline_display_timezone'] is None
        assert item['source_deadline_window_verified'] is True
        assert item['deadline_current_verified'] is False
        assert item['deadline_display_status']=='source_date_amendments_unverified'
        assert item['central_decision']=='pending_verification'
        db.export(tmp_path/'reports',now=NOW)
        with (tmp_path/'reports/leads.csv').open(encoding='utf-8-sig',newline='') as f:
            exported=list(csv.DictReader(f))
        assert len(exported)==1
        assert exported[0]['bid_deadline']==''
        assert exported[0]['deadline_display_date']=='2026-12-12'
        assert exported[0]['deadline_display_status']=='source_date_amendments_unverified'
        obj=json.loads((tmp_path/'reports/all_candidates.json').read_text())
        assert obj['rows'][0]['deadline_display_date']=='2026-12-12'
