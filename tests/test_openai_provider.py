import pytest
from decimal import Decimal
from agent.openai_provider import Budget,OpenAIProvider,MODEL,responses_input
from agent.openrouter_client import ProviderError,MissingKey,ModelUnavailable
from agent.orchestrator import BoundedOrchestrator

def test_persistent_budget(tmp_path):
    p=tmp_path/'budget.sqlite'
    Budget(p).reserve(Decimal('.99'))
    with pytest.raises(ProviderError):Budget(p).reserve(Decimal('.02'))

def test_explicit_opt_in(tmp_path):
    b=Budget(tmp_path/'b')
    with pytest.raises(ModelUnavailable):OpenAIProvider(b).complete(MODEL,[])
    with pytest.raises(MissingKey):OpenAIProvider(b,enabled=True,api_key='').complete(MODEL,[])

def test_responses_vision_and_tool_history():
    x=responses_input([{'role':'user','content':[{'type':'image_url','image_url':{'url':'data:image/png;base64,abc'}}]},{'role':'assistant','tool_calls':[{'id':'c','function':{'name':'inspect_tender','arguments':'{}'}}]},{'role':'tool','tool_call_id':'c','content':'{}'}])
    assert x[0]['content'][0]['type']=='input_image'
    assert x[1]['type']=='function_call'
    assert x[2]['type']=='function_call_output'

def test_provider_native_call_and_usage(tmp_path,monkeypatch):
    p=OpenAIProvider(Budget(tmp_path/'b'),enabled=True,api_key='mock')
    requests=[]
    def post(endpoint,payload):
        requests.append((endpoint,payload))
        if endpoint:return {'input_tokens':100}
        return {'status':'completed','usage':{'input_tokens':100,'output_tokens':30},'output':[{'type':'function_call','call_id':'x','name':'inspect_tender','arguments':'{}'}]}
    monkeypatch.setattr(p,'_post',post)
    response=p.complete(MODEL,[{'role':'user','content':'test'}])
    assert response.message['tool_calls'][0]['id']=='x'
    assert response.usage['total_tokens']==130
    assert requests[1][1]['store'] is False
    assert p.ledger[0]['reserved_usd']>=response.cost_usd


def test_live_tool_framing_delta_fits_conservative_reserve(tmp_path,monkeypatch):
    p=OpenAIProvider(Budget(tmp_path/'b'),enabled=True,api_key='mock')
    def post(endpoint,payload):
        if endpoint:return {'input_tokens':455}
        return {'status':'completed','usage':{'input_tokens':533,'output_tokens':15},'output':[{'type':'function_call','call_id':'x','name':'inspect_tender','arguments':'{}'}]}
    monkeypatch.setattr(p,'_post',post)
    result=p.complete(MODEL,[{'role':'user','content':'test'}])
    assert result.message['tool_calls'][0]['function']['name']=='inspect_tender'
    assert p.ledger[0]['input_preflight_delta']==78
    assert not p.budget.stopped()

def test_usage_beyond_reserved_input_still_halts(tmp_path,monkeypatch):
    p=OpenAIProvider(Budget(tmp_path/'b'),enabled=True,api_key='mock')
    def post(endpoint,payload):
        if endpoint:return {'input_tokens':455}
        return {'status':'completed','usage':{'input_tokens':712,'output_tokens':15},'output':[]}
    monkeypatch.setattr(p,'_post',post)
    with pytest.raises(ProviderError):p.complete(MODEL,[{'role':'user','content':'test'}])
    assert p.budget.stopped()

def test_cache_write_cost_accounting():
    from agent.openai_provider import standard_cost
    assert standard_cost(1448,26,{'cached_tokens':0,'cache_write_tokens':1445,'cache_write_tokens_details':{'ttl_30m_tokens':1445,'ttl_12h_tokens':0}})==pytest.approx(.000193925)


def test_remaining_token_budget_prevents_paid_request(tmp_path,monkeypatch):
    p=OpenAIProvider(Budget(tmp_path/'b'),enabled=True,api_key='mock')
    calls=[]
    def post(endpoint,payload):
        calls.append(endpoint)
        return {'input_tokens':455}
    monkeypatch.setattr(p,'_post',post)
    with pytest.raises(ProviderError,match='token_preflight_limit'):
        p.complete(MODEL,[{'role':'user','content':'test'}],remaining_tokens=600)
    assert calls==['/input_tokens'] and not p.ledger
    assert not p.budget.stopped()
