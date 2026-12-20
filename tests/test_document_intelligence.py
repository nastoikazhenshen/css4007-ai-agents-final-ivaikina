import json
import sqlite3
from types import SimpleNamespace

import pytest
from agent.document_intelligence import analyze,retrieve_passages,select_passages,validate_findings
from agent.document_retrieval import EXTRA_LIMIT,MAX_EVIDENCE_CHARS,contact_value_quoted
from agent.browser_research import render_official_page
from agent.official_research import SourcePolicy,ResearchBlocked
from scripts.evaluate_document_rag import evaluate,evidence_hit,fixtures

def test_evidence_and_numbers():
    documents=[{'url':'https://example.org/a.pdf','source_sha256':'abc','pages_total':2,'pages':[{'page':1,'text':'Supply 120 glass insulators rated 160 kN','complete':True,'method':'embedded_text'}]}]
    passages,coverage=select_passages(documents)
    assert coverage['limited_coverage']
    good={'category':'product','value_ru':'120 стеклянных изоляторов, 160 кН','quote':'Supply 120 glass insulators rated 160 kN','passage_id':'p1'}
    items,rejected=validate_findings({'findings':[good,{**good,'value_ru':'125 изоляторов'},{**good,'quote':'fabricated quote'}]},passages)
    assert len(items)==1 and rejected==2 and items[0]['page']==1
    assert items[0]['interpretation_unverified']


def test_commercial_assessment_cites_grid_scope_and_separate_material_rows():
    from agent.document_assessment import context, evaluate as assess_documents

    url='https://prod1.seace.gob.pe/bases.pdf'
    grid='El proyecto comprende la obra de redes primarias en un nivel de tensión de 10-22.9 KV,'
    insulator='2.02 AISLADOR POLIMERICO TIPO SUSPENSION DE 36 KV Und. 24.00'
    fitting='3.06 GRAPA DE ANCLAJE TIPO PISTOLA 16-50 mm² Und. 24.00'
    doc={'url':url,'source_sha256':'official','pages_total':139,'pages':[
        {'page':31,'text':grid},
        {'page':33,'text':'SUMINISTRO DE MATERIALES\n'+insulator},
        {'page':34,'text':fitting},
    ]}
    negated={'url':None,'source_sha256':'upload','manual_upload':True,
             'pages':[{'page':1,'text':'El contrato no incluye grapas de anclaje.'}]}
    assessment=assess_documents([doc,negated], {})
    assert assessment['level']=='direct'
    assert assessment['pages_readable']==4 and assessment['pages_total']==140
    assert {entry['category']:(entry['page'],entry['quote'],entry['url'])
            for entry in assessment['evidence']}=={
        'grid_project':(31,grid,url), 'insulators':(33,insulator,url), 'line_fittings':(34,fitting,url),
    }
    assert {entry['location'] for entry in context([],{},assessment,[doc,negated])}=={'page 31','page 33','page 34'}
    assert assess_documents([negated], {})['evidence']==[]


def test_ais_document_cites_facility_works_without_confirming_components():
    from agent.document_assessment import evaluate as assess_documents

    quote = 'Construcción de subestación de 220 kV aislada en aire.'
    url = 'https://example.org/specifications.pdf'
    document = {'url': url, 'source_sha256': 'official', 'pages': [{'page': 3, 'text': quote}]}
    assessment = assess_documents([document], {})
    assert assessment['level'] == 'adjacent'
    assert [(entry['category'], entry['quote'], entry['url'], entry['page'])
            for entry in assessment['evidence']] == [('ais_substation', quote, url, 3)]


def test_paired_document_rag_experiment():
    output=evaluate()
    for case in output['cases']:
        assert case['baseline_preserved'] and all(case['rag'].values())
        assert 0<=case['rag_chars']-case['baseline_chars']<=EXTRA_LIMIT*MAX_EVIDENCE_CHARS
    assert any(case['baseline']!=case['rag'] for case in output['cases'])
    assert output['contract_accepted']=={
        'clean': {'strict':True,'repair':True},
        'schema_drift': {'strict':False,'repair':True},
        'fabricated_quote': {'strict':False,'repair':False},
        'fabricated_number': {'strict':False,'repair':False},
    }
    assert output['scope_accepted']=={'correct_tender':True,'wrong_tender':False}


def test_missing_fts5_preserves_original_evidence(monkeypatch):
    def unavailable(_):
        raise sqlite3.OperationalError('no such module: fts5')

    monkeypatch.setattr('agent.document_retrieval.sqlite3.connect',unavailable)
    _,document,targets=next(fixtures())
    passages,coverage=retrieve_passages([document])
    assert coverage['retrieval']=='pattern_fallback'
    assert all(evidence_hit(passages,document,target) for target in targets.values())


def test_rag_uses_one_analysis_call_and_keeps_missed_fields_with_original_pages():
    _,document,targets=next(fixtures())
    calls=[]

    class Provider:
        def complete(self,model,messages,*,max_tokens,response_schema):
            calls.append(max_tokens)
            passages=json.loads(messages[1]['content'])
            page,quote=targets['technical']
            passage=next(row for row in passages if row['page']==page)
            invalid={'category':'technical','value_ru':'22.9 кВ','quote':quote,'passage_id':[]}
            accepted={'category':'technical','text_ru':'22.9 кВ','excerpt':quote,'evidence_id':passage['id']}
            return SimpleNamespace(finish_reason='stop',message={'content':json.dumps({'findings':[invalid,accepted]})})

    findings=analyze(Provider(),'offline-test',[document])
    assert calls==[3200] and findings['rejected']==1
    for category,(page,quote) in targets.items():
        evidence=next(f for f in findings['findings'] if f['category']==category)
        assert evidence['page']==page and evidence['url']==document['url'] and quote in evidence['quote']
        assert evidence['original_only']==(category!='technical')
    assert not contact_value_quoted('vendor@example.org','Supplier email: vendor@example.org')

def test_browser_refuses_unapproved_url_before_network():
    class Reader:
        policy=SourcePolicy('test','BR',frozenset({'example.org'}),True,'confirmed_permitted',())
        def get(self,url):raise AssertionError('network called')
    with pytest.raises(ResearchBlocked,match='source_not_permitted'):
        render_official_page(Reader(),'https://unapproved.example/a')


def test_long_peruvian_bases_surface_late_quantities_before_template_boilerplate(tmp_path):
    import fitz
    from agent.document_intelligence import original_findings, with_embedded_tail
    from agent.document_workbench import prepare_document

    path=tmp_path/'bases.pdf'
    phrase='Red primaria 22.9 kV. Suministro de 120 aisladores de porcelana.'
    with fitz.open() as pdf:
        for _ in range(100):
            pdf.new_page().insert_text((36,60),'BASES ESTANDAR. SIMBOLOGIA UTILIZADA. Especificaciones de la entidad.')
        pdf.new_page().insert_text((36,60),phrase)
        pdf.save(path)
    data,_=prepare_document(path,tmp_path/'workbench',max_pages=100,ocr_langs='eng')
    assert data['pages_processed']==100 and not data['extraction_complete']
    doc=with_embedded_tail({**data,'url':None,'manual_upload':True},tmp_path/'workbench')
    result=original_findings([doc])
    assert result['coverage']['pages_readable']==101
    assert any(finding['page']==101 and '120 aisladores' in finding['quote'] for finding in result['findings'])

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
