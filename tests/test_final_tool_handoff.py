"""Regression controls for the final model handoff; no live quality claims."""
import json
from agent.evidence_selection import materialize_selection,translation_passages
from agent.official_research import classify_dates_with_evidence
from agent.orchestrator import BoundedOrchestrator,AgentLimits
from agent.openrouter_client import Completion,FREE_MODELS
from tests.test_openrouter_agent import tender,answer_tool,FakeModel

def test_translated_text_and_ocr_are_not_verifier_evidence():
    p=translation_passages({'evidence':[{'source_url':'https://example.org/a.pdf','location':'PDF page 1','excerpt':'İhale dokümanı hakkında bilgi almak için iletişim.'}]})
    k=next(iter(p))
    v={'selected_evidence_ids':[],'translations':{k:'Contact for information about the tender document.'},'ocr_observations':['unknown@example.org']}
    proposal,ids=materialize_selection(json.dumps(v),{},translations=p,ocr=True)
    assert not ids and not proposal['evidence'] and proposal['contact_email'] is None
    v['translations']={'invented':'wrong'}
    assert materialize_selection(json.dumps(v),{},translations=p,ocr=True) is None

def test_native_call_count_even_with_invalid_usage():
    class BadUsage(FakeModel):
        def complete(self,model,messages,**kwargs):
            return Completion(model,answer_tool('inspect_tender'),'stop',{'total_tokens':-1},0.,.1,'test')
    r=BoundedOrchestrator(BadUsage([])).run(tender(),FREE_MODELS[0])
    assert r['status']=='usage_missing'
    assert r['native_tool_calls']==1 and r['executed_tool_calls']==0

def test_real_turkish_final_offer_wording_is_not_registration():
    s='İhale son teklif verme tarih ve saati 02.12.2026 saat 14:00 şeklindedir.'
    rows=classify_dates_with_evidence(s,'https://cms.tredas.com.tr/example.pdf')
    assert rows[0]['date_type']=='submission'
    assert rows[0]['deadline_date_proposed']=='2026-12-02'
    assert rows[0]['timezone_proposed']=='unconfirmed'


def test_compact_last_exchange_does_not_replay_all_old_tools():
    from agent.orchestrator import compact_decision_context,compact_tool_payload
    base=[{'role':'system','content':'system'},{'role':'user','content':'goal'}]
    report={'tool_attempts':[{'name':'inspect_document','status':'success','argument_summary':{'document_url':'https://example.org/a.pdf'}}],
            'research_evidence':[{'source_url':'https://example.org/a.pdf','excerpt':'Original evidence','field_path':'contacts.email'}],
            'approved_image_ids':['image_a']}
    exchange=[{'role':'assistant','tool_calls':answer_tool('inspect_tender')['tool_calls'],'content':''},
              {'role':'tool','tool_call_id':'call_1','content':'{}'}]
    result=compact_decision_context(base,report,exchange,tender())
    assert result[-2:]==exchange and len(result)==5
    assert 'image_a' in result[2]['content']
    payload=compact_tool_payload({'status':'success','facts':{'excerpts':[{'text':'x'*50000}]},'evidence':[]})
    assert len(payload)<=3200 and json.loads(payload)['status']=='success'

def test_fenced_selection_and_exact_schema():
    from agent.evidence_selection import selection_schema
    options={'ev_valid':{'contact_email':'procurement@example.org','evidence':[]}}
    assert materialize_selection('```json\n{"selected_evidence_ids":["ev_valid"]}\n```',options)[1]==['ev_valid']
    schema=selection_schema(options,{'tr_a':{'original':'text'}},ocr=True)
    assert set(schema['required'])=={'selected_evidence_ids','translations','ocr_observations'}
    assert schema['properties']['selected_evidence_ids']['items']['enum']==['ev_valid']
    assert not schema['additionalProperties']


def test_strict_final_with_no_candidates_is_schema_bound(monkeypatch):
    """Real provider capability path, no actual API or source access."""
    monkeypatch.setattr("agent.orchestrator.evidence_options", lambda *a, **k: {})
    class StrictProvider:
        supports_finalization=True
        supports_response_schema=True
        def __init__(self):self.calls=[]
        def complete(self,model,messages,**kwargs):
            self.calls.append(kwargs)
            if kwargs.get("tools"):
                name=kwargs["tools"][0]["function"]["name"]
                msg=answer_tool(name)
            else:
                assert kwargs["response_schema"]["required"]==["selected_evidence_ids"]
                assert "NO eligible evidence IDs" in messages[0]["content"]
                msg={"content":'{"selected_evidence_ids":[]}'}
            return Completion(model,msg,"stop",{"prompt_tokens":20,"completion_tokens":10,"total_tokens":30},0.,.01,"test")
    client=StrictProvider()
    result=BoundedOrchestrator(client,limits=AgentLimits(max_actions=2,max_completions=3)).run(tender(),FREE_MODELS[0])
    assert result["status"]=="completed" and result["executed_tool_calls"]==2
    assert result["proposal_method"]=="model_evidence_selection"
    assert result["facts_model_proposed"]["deadline"] is None
    assert result["facts_model_proposed"]["contact_email"] is None
    assert result["canonical_record_modified"] is False


def test_strict_final_format_correction_is_bounded_and_never_executes_tools(monkeypatch):
    monkeypatch.setattr("agent.orchestrator.evidence_options", lambda *a, **k: {})
    class StrictProvider:
        supports_finalization=True
        supports_response_schema=True
        def __init__(self,valid):self.calls=[];self.valid=valid
        def complete(self,model,messages,**kwargs):
            self.calls.append(kwargs)
            if kwargs.get("tools"):msg=answer_tool("inspect_tender")
            else:
                assert kwargs.get("response_schema")
                msg={"content":'{"selected_evidence_ids":[]}' if self.valid and len(self.calls)==3 else '{"selected_evidence_ids":["invented"]}'}
            return Completion(model,msg,"stop",{"prompt_tokens":20,"completion_tokens":10,"total_tokens":30},0.,.01,"test")
    for valid in (True,False):
        client=StrictProvider(valid)
        report=BoundedOrchestrator(client,limits=AgentLimits(max_actions=1,max_completions=4)).run(tender(),FREE_MODELS[0])
        assert len(client.calls)==3 and report["final_format_retries"]==1
        assert all(c["tools"] is None for c in client.calls[1:])
        assert report["executed_tool_calls"]==1
        assert report["status"]==("completed" if valid else "invalid_final_json")
        if not valid:assert report["facts_model_proposed"] is None


def test_strict_final_no_extra_completion_beyond_budget(monkeypatch):
    monkeypatch.setattr("agent.orchestrator.evidence_options",lambda *a,**k:{})
    class StrictProvider:
        supports_finalization=True
        supports_response_schema=True
        def __init__(self):self.calls=0
        def complete(self,model,messages,**kwargs):
            self.calls+=1
            msg=answer_tool("inspect_tender") if kwargs.get("tools") else {"content":'{"selected_evidence_ids":["invented"]}'}
            return Completion(model,msg,"stop",{"prompt_tokens":20,"completion_tokens":10,"total_tokens":30},0.,.01,"test")
    client=StrictProvider()
    result=BoundedOrchestrator(client,limits=AgentLimits(max_actions=1,max_completions=2)).run(tender(),FREE_MODELS[0])
    assert result["status"]=="invalid_final_json" and client.calls==2
    assert result["final_format_retries"]==0
