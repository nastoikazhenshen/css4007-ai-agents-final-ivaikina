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
