"""Country-portal URI normalization with raw-source preservation and revalidation."""
import json
import pytest
import sqlite3
from copy import deepcopy
from datetime import datetime,timezone
from pathlib import Path
from integration.collector_to_tender import require_schema, to_tender
from integration.official_uri import encoded_official_uri, normalize_tender_urls
from integration.unified_registry import UnifiedRegistry
from tests.test_unified_registry import fake_future, NOW

AR_RAW='https://contratar.gob.ar/PLIEGO/VistaPreviaPliegoCiudadano.aspx?qs=abc|def|ghi='
AR_NORMAL='https://contratar.gob.ar/PLIEGO/VistaPreviaPliegoCiudadano.aspx?qs=abc%7Cdef%7Cghi='


def test_literal_pipe_represented_by_percent_encoded_url():
    assert encoded_official_uri(AR_RAW)==AR_NORMAL
    assert encoded_official_uri(AR_NORMAL)==AR_NORMAL
    assert encoded_official_uri('https://evil.example/path?q=abc|foo')=='https://evil.example/path?q=abc|foo'
    assert encoded_official_uri('http://contratar.gob.ar/path?q=a|b')=='http://contratar.gob.ar/path?q=a|b'


def test_input_tender_and_evidence_stays_immutable():
    record={'schema_version':'1.1.0','source':{'tender_url':AR_RAW,'source_url':AR_RAW},
      'documents':[{'url':AR_RAW}],'contacts':[{'evidence_url':AR_RAW}],
      'evidence':[{'source_url':AR_RAW}]}
    result=normalize_tender_urls(record)
    assert result['source']['tender_url']==AR_NORMAL
    assert result['documents'][0]['url']==AR_NORMAL
    assert result['contacts'][0]['evidence_url']==AR_NORMAL
    assert result['evidence'][0]['source_url']==AR_NORMAL
    assert record['source']['tender_url']==AR_RAW


def test_central_adapter_encodes_canonical_url_not_original_collector_run():
    run=fake_future()
    raw=run['tenders'][0]
    raw['tender_url']=AR_RAW
    raw['documents']=[]
    raw['raw_payload']['documents']=[]
    value=to_tender(run,raw,now=NOW)
    assert value['source']['tender_url']==AR_NORMAL
    assert raw['tender_url']==AR_RAW
    require_schema(value,'tender.v1_1.schema.json')


def test_legacy_uri_repair_is_idempotent_and_retains_raw_observation(tmp_path):
    run=fake_future()
    raw=run['tenders'][0]
    raw['tender_url']=AR_NORMAL  # stage-one JSON Schema requires a URI-safe value
    raw['documents']=[]
    with UnifiedRegistry(tmp_path/'u.db') as db:
        assert db.ingest_run(run,now=NOW)['valid']==1
        rid=db.inventory(now=NOW)[0]['record_id']
        good=db.get(rid)
        old=deepcopy(good)
        old['source']['tender_url']=AR_RAW
        # Simulate prior source-library bug, using same raw input and record ID.
        archived_raw=deepcopy(raw)
        archived_raw['tender_url']=AR_RAW
        db.db.execute('UPDATE leads SET canonical_json=?,raw_json=? WHERE record_id=?',
                      (json.dumps(old),json.dumps(archived_raw),rid))
        db.db.execute('UPDATE candidate_inbox SET tender_json=?,raw_json=? WHERE record_id=?',
                      (json.dumps(old),json.dumps(archived_raw),rid))
        db.db.commit()
        observations_before=db.db.execute('SELECT COUNT(*) FROM observations').fetchone()[0]
        result=db.repair_legacy_official_uri_encoding(now=NOW)
        assert result['repaired']==1 and result['failed']==[]
        assert db.get(rid)['source']['tender_url']==AR_NORMAL
        assert db.db.execute('SELECT COUNT(*) FROM observations').fetchone()[0]==observations_before+1
        assert json.loads(db.db.execute('SELECT raw_json FROM leads').fetchone()[0])['tender_url']==AR_RAW
        assert db.repair_legacy_official_uri_encoding(now=NOW)['repaired']==0
        assert db.db.execute('PRAGMA integrity_check').fetchone()[0]=='ok'


def test_argentina_original_invalid_collector_run_recovered_without_dropping(tmp_path):
    from integration.official_uri import normalized_ar_collector_run
    from integration.collector_validation import validate_run
    run=fake_future()
    run['source_id']='ar_contratar'
    run['country_code']='AR'
    run['tenders'][0]['country_code']='AR'
    run['tenders'][0]['listing_url']='https://contratar.gob.ar/ListarAperturaProxima.aspx'
    run['tenders'][0]['tender_url']=AR_RAW
    run['tenders'][0]['documents']=[]
    run['tenders'][0]['contact_hints']=[]
    run['tenders'][0]['raw_payload']['contacts']=[]
    run['tenders'][0]['raw_payload']['documents']=[]
    # JSON Schema URI format-checker behavior differs by installed optional
    # format libraries: some accept a literal pipe, some reject it. In both
    # cases the canonical adapter must normalize the URL losslessly.
    try:
        validate_run(run)
        stage_one_accepts_pipe=True
    except (ValueError,AssertionError):
        stage_one_accepts_pipe=False
    fixed=normalized_ar_collector_run(run)
    validate_run(fixed)
    assert run['tenders'][0]['tender_url']==AR_RAW
    with UnifiedRegistry(tmp_path/'u.db') as db:
        result=db.ingest_run(run,now=NOW)
        assert result['stage_one_uri_normalized'] is (not stage_one_accepts_pipe)
        assert result['valid']==1 and result['quarantined']==0,result
        assert db.count()==1
        rid=db.inventory(now=NOW)[0]['record_id']
        assert db.get(rid)['source']['tender_url']==AR_NORMAL
        assert json.loads(db.db.execute('SELECT payload_json FROM source_runs').fetchone()[0])['tenders'][0]['tender_url']==AR_RAW
        assert json.loads(db.db.execute('SELECT raw_json FROM leads').fetchone()[0])['tender_url']==AR_RAW
