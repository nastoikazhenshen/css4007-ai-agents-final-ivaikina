import pytest
from agent.document_intelligence import select_passages,validate_findings
from agent.browser_research import render_official_page
from agent.official_research import SourcePolicy,ResearchBlocked

def test_evidence_and_numbers():
    documents=[{'url':'https://example.org/a.pdf','source_sha256':'abc','pages_total':2,'pages':[{'page':1,'text':'Supply 120 glass insulators rated 160 kN','complete':True,'method':'embedded_text'}]}]
    passages,coverage=select_passages(documents)
    assert coverage['limited_coverage']
    good={'category':'product','value_ru':'120 стеклянных изоляторов, 160 кН','quote':'Supply 120 glass insulators rated 160 kN','passage_id':'p1'}
    items,rejected=validate_findings({'findings':[good,{**good,'value_ru':'125 изоляторов'},{**good,'quote':'fabricated quote'}]},passages)
    assert len(items)==1 and rejected==2 and items[0]['page']==1
    assert items[0]['interpretation_unverified']

def test_browser_refuses_unapproved_url_before_network():
    class Reader:
        policy=SourcePolicy('test','BR',frozenset({'example.org'}),True,'confirmed_permitted',())
        def get(self,url):raise AssertionError('network called')
    with pytest.raises(ResearchBlocked,match='source_not_permitted'):
        render_official_page(Reader(),'https://unapproved.example/a')

def test_browser_tool_exposes_only_native_discovered_documents(monkeypatch):
    from agent.tools_impl import TenderTools
    from agent import browser_research
    class Reader:
        policy=SourcePolicy('test','BR',frozenset({'example.org'}),True,'confirmed_permitted',())
    tender={'source':{'source_id':'test','tender_url':'https://example.org/tender'},'project':{}}
    t=TenderTools(tender,enable_network=True,reader=Reader())
    t.policy=Reader.policy
    monkeypatch.setattr(browser_research,'render_official_page',lambda reader,url:(b'<html><body><a href="/spec.pdf">Specification</a><a href="https://evil.example/file.pdf">Unapproved</a></body></html>','Specification'))
    try:
        result=t.browse_official_source()
        assert result.status=='success'
        assert result.facts['documents']==[{'url':'https://example.org/spec.pdf','title':'Official linked document'}]
    finally:t.close()
