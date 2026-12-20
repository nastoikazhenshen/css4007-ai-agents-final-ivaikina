"""No real API calls: paid workflow shares one conservative ledger across providers."""
from decimal import Decimal
import pytest

from agent.openai_provider import MODEL, ProviderError
from agent.release_paid import DOCUMENT_TRANSLATION_LIMIT, TENDER_LIMIT, ReleasePaidProvider, paid_snapshot, safe_model_trace


def test_explicit_authorization_and_shared_cap(tmp_path):
    path=tmp_path/'paid.sqlite3'
    with pytest.raises(ValueError):
        ReleasePaidProvider(path)
    a=ReleasePaidProvider(path,authorize_paid=True,api_key='test')
    b=ReleasePaidProvider(path,authorize_paid=True,api_key='test')
    a.budget.reserve(Decimal('4.80'))
    with pytest.raises(ProviderError,match='paid_budget_exhausted'):
        b.budget.reserve(Decimal('0.21'))
    b.budget.reserve(Decimal('0.20'))
    r=paid_snapshot(path)
    assert r['reserved_usd']==5 and r['unmatched_reservations']==2
    assert not r['all_usage_measured']


def test_tender_cap_is_atomic_and_keeps_old_global_reservations(tmp_path):
    import sqlite3
    path=tmp_path/'paid.sqlite3'
    with sqlite3.connect(path) as db:
        db.execute('CREATE TABLE paid_reservations(id INTEGER PRIMARY KEY, micros INTEGER NOT NULL)')
        db.execute('INSERT INTO paid_reservations(micros) VALUES (900000)')
        db.execute('CREATE TABLE paid_budget_stop(reason TEXT NOT NULL)')
    assert paid_snapshot(path)['reserved_usd']==0.9
    a=ReleasePaidProvider(path,authorize_paid=True,record_id='tender_a',record_limit='0.05')
    b=ReleasePaidProvider(path,authorize_paid=True,record_id='tender_a',record_limit='0.05')
    a.budget.reserve(Decimal('0.03'))
    b.budget.reserve(Decimal('0.02'))
    with pytest.raises(ProviderError,match='paid_tender_budget_exhausted'):
        a.budget.reserve(Decimal('0.000001'))
    b.budget.record_id='tender_b'
    b.budget.reserve(Decimal('0.05'))
    snapshot=paid_snapshot(path,record_id='tender_a')
    assert snapshot['reserved_usd']==1 and snapshot['tender_reserved_usd']==0.05
    assert snapshot['remaining_reserved_budget_usd']==4 and snapshot['stop_reason'] is None


def test_durable_usage_and_shared_fail_closed(tmp_path,monkeypatch):
    path=tmp_path/'paid.sqlite3'
    a=ReleasePaidProvider(path,authorize_paid=True,api_key='test')
    def fake(endpoint,payload):
        if endpoint=='/input_tokens':return {'input_tokens':100}
        return {'id':'resp_fake','status':'completed','model':MODEL,
                'usage':{'input_tokens':100,'output_tokens':20},
                'output':[{'type':'message','content':[{'type':'output_text','text':'OK'}]}]}
    monkeypatch.setattr(a,'_post',fake)
    a.complete(MODEL,[{'role':'user','content':'OK'}],max_tokens=64)
    b=ReleasePaidProvider(path,authorize_paid=True,api_key='test')
    assert paid_snapshot(path)['all_usage_measured']
    assert paid_snapshot(path)['audited_requests']==1
    def fail(endpoint,payload):
        if endpoint=='/input_tokens':return {'input_tokens':100}
        raise ProviderError('simulated connection failure')
    monkeypatch.setattr(b,'_post',fail)
    with pytest.raises(ProviderError):
        b.complete(MODEL,[{'role':'user','content':'OK'}],max_tokens=64)
    assert paid_snapshot(path)['paid_request_reservations']==2
    assert not paid_snapshot(path)['all_usage_measured']
    with pytest.raises(ProviderError,match='paid_budget_stopped'):
        a.complete(MODEL,[{'role':'user','content':'OK'}],max_tokens=64)


def test_document_translation_after_card_budget_uses_same_reservations(tmp_path):
    path=tmp_path/'paid.sqlite3'
    for limit,new_reservation in ((TENDER_LIMIT,'0.05'),(DOCUMENT_TRANSLATION_LIMIT,'0.05')):
        provider=ReleasePaidProvider(path,authorize_paid=True,record_id='tender_a',record_limit=limit)
        provider.budget.reserve(Decimal(new_reservation))
        with pytest.raises(ProviderError,match='paid_tender_budget_exhausted'):
            provider.budget.reserve(Decimal('0.000001'))
        provider.budget.db.close()
    snapshot=paid_snapshot(path,record_id='tender_a')
    assert snapshot['per_tender_limit_usd']==0.05
    assert snapshot['document_translation_limit_usd']==snapshot['tender_reserved_usd']==0.10
    assert snapshot['remaining_reserved_budget_usd']==4.90


def test_trace_preserves_actual_tool_and_verifier_separation():
    row=safe_model_trace({'record_id':'real-id','country':'BR',
        'agent':{'native_tool_calls':1,'tools':[{'name':'inspect_document','status':'success',
                 'actual_model_tool_call':True,'raw_secret':'never exported'}],
                 'research_evidence':[{'raw':'not exported'}]},
        'review':{'accepted':0,'rejected':[{'reason':'unbound_evidence'}]}})
    assert row['tools'][0]['actual_model_tool_call']
    assert row['verified_facts_accepted']==0 and row['verified_facts_rejected']==1
    assert 'raw_secret' not in str(row) and 'not exported' not in str(row)


def test_missing_paid_ledger_is_not_proof_of_usage(tmp_path):
    r=paid_snapshot(tmp_path/"missing.sqlite3")
    assert r["status"]=="not_started"
    assert not r["all_usage_measured"] and r["reserved_usd"]==0
