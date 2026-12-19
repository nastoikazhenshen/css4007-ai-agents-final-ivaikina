"""Synthetic regression controls; no live OCR or procurement claims."""
import fitz
from agent.tools_impl import TenderTools
from agent.orchestrator import BoundedOrchestrator,AgentLimits
from tests.test_official_research import tender,reader
from tests.test_openrouter_agent import FakeModel,answer_tool
from agent.openrouter_client import FREE_MODELS

def test_reused_notice_and_exact_access_reason(tmp_path):
    rd=reader(tmp_path,'<p>No contact disclosed</p>')
    t=tender()
    with_tools=TenderTools(t,reader=rd,enable_network=True,registry_root=tmp_path)
    a=with_tools.search_official_contact()
    assert any(x['reason']=='access_restricted' for x in a.facts['network_issues'])
    before=rd.requests
    b=with_tools.verify_status_and_deadline()
    assert b.facts['network_result']=='fetched'
    assert rd.requests<=before+1
    with_tools.close()

def test_late_pdf_page_and_translation_original(tmp_path):
    t=tender();url=t['documents'][0]['url']
    p=tmp_path/'notice.pdf'
    with fitz.open() as doc:
        for i in range(15):
            page=doc.new_page()
            page.insert_text((50,50),'General procurement specifications and instructions' if i!=14 else 'Tender procurement contact: tender@example.org')
        doc.save(p)
    tool=TenderTools(t,document_files={url:p},document_root=tmp_path)
    res=tool.translate_and_extract(url)
    assert res.facts['original_excerpts_preserved']
    assert any(x['location']=='PDF page 15' and x.get('field_path')=='contacts.email' for x in res.evidence)
    tool.close()

def test_invalid_calls_count_toward_budget():
    fake=FakeModel([answer_tool('not_a_tool')])
    result=BoundedOrchestrator(fake,limits=AgentLimits(max_actions=1)).run(tender(),FREE_MODELS[0])
    assert result['status']=='action_limit'
    assert result['native_tool_calls']==1
    assert result['executed_tool_calls']==0
    assert result['result_state']=='incomplete'

def test_token_overrun_stops_before_tool():
    fake=FakeModel([answer_tool('inspect_tender')])
    # FakeModel emits 90 tokens; remaining threshold also prevents a tiny request.
    result=BoundedOrchestrator(fake,limits=AgentLimits(max_tokens=100)).run(tender(),FREE_MODELS[0])
    assert result['status']=='token_limit'
    assert result['executed_tool_calls']==0

def test_tool_json_stays_valid_under_large_response():
    import json
    from agent.orchestrator import compact_tool_payload
    result={'status':'partial','facts':{'description':'a'*20000,'image_ids_for_vision':['approved']},
            'evidence':[{'excerpt':'b'*20000,'field_path':'contacts.email'}]}
    payload=compact_tool_payload(result,limit=1000)
    assert len(payload)<=1000
    assert json.loads(payload)['facts']['image_ids_for_vision']==['approved']

def test_mixed_date_labels_and_timezone():
    from agent.official_research import parse_dates_with_evidence
    s='Bid deadline 18 December 2026 at 14:00 UTC. Registration 5 December 2026 at 10:00. Opening of bids 19 December 2026.'
    result=parse_dates_with_evidence(s,'https://official.example/tender')
    assert [x['deadline_date_proposed'] for x in result]==['2026-12-18']
    x=parse_dates_with_evidence('Batas akhir pemasukan penawaran 18 Desember 2026 pukul 14:00 WITA','https://official.example/tender')
    assert x[0]['timezone_proposed']=='Asia/Makassar'

def test_paid_provider_stops_after_unknown_usage(tmp_path,monkeypatch):
    import pytest
    from agent.openai_provider import OpenAIProvider,Budget,MODEL
    from agent.openrouter_client import ProviderError
    p=tmp_path/'budget.sqlite'
    client=OpenAIProvider(Budget(p),enabled=True,api_key='mock')
    monkeypatch.setattr(client,'_post',lambda path,payload: {'input_tokens':100} if path else {'status':'completed','usage':{}})
    with pytest.raises(ProviderError):client.complete(MODEL,[{'role':'user','content':'test'}])
    assert Budget(p).stopped()
    with pytest.raises(ProviderError):OpenAIProvider(Budget(p),enabled=True,api_key='mock').complete(MODEL,[])

def test_pdf_page_cache_reuses_progress_and_invalidates_on_change(tmp_path):
    from agent.document_pages import extract_pdf_pages
    p=tmp_path/'source.pdf';cache=tmp_path/'cache'
    with fitz.open() as doc:
        for i in range(3):doc.new_page().insert_text((40,40),f'Official source text page {i+1}')
        doc.save(p)
    first=extract_pdf_pages(p,cache_root=cache)
    assert first['pages_scanned']==3 and first['pages_reused']==0
    # Simulate an interrupted extraction with one page not yet saved.
    next(cache.rglob('00002.json')).unlink()
    second=extract_pdf_pages(p,cache_root=cache)
    assert second['pages_reused']==2 and first['parts']==second['parts']
    with fitz.open() as doc:
        doc.new_page().insert_text((40,40),'Revised procurement source document')
        doc.save(tmp_path/'new.pdf')
    third=extract_pdf_pages(tmp_path/'new.pdf',cache_root=cache)
    assert third['pages_reused']==0 and third['parts'][0]['sha256']!=first['parts'][0]['sha256']


def test_pdf_generic_translation_quote_is_contiguous(tmp_path):
    t=tender();url=t['documents'][0]['url'];p=tmp_path/'notice.pdf'
    with fitz.open() as doc:
        page=doc.new_page()
        page.insert_text((40,40),'Tender deadline submission instructions. Contact tender@example.org.\nDeadline submission requires sealed offers.')
        doc.save(p)
    with fitz.open(p) as doc: original=doc[0].get_text()
    tool=TenderTools(t,document_files={url:p},document_root=tmp_path)
    try:
        result=tool.translate_and_extract(url)
        assert result.facts['original_excerpts_preserved']
        assert result.facts['excerpts'][0]['text'] in original
        assert all(e['excerpt'] in original for e in result.evidence if e.get('excerpt') and not e.get('field_path'))
    finally:tool.close()
