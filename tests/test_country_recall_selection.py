"""No-network regressions for source search and relevant-card prioritization."""
from urllib.parse import parse_qs,urlsplit
from collectors.usa import sam
from scripts.agent_tools_live_country import select_for_enrichment


def test_sam_uses_documented_title_search(monkeypatch):
    monkeypatch.setenv('SAM_API_KEY','unit-test-only')
    url=sam.listing({'start':'2026-12-01','end':'2026-12-10',
                     'page_size':100,'query':'transmission'},None)
    params=parse_qs(urlsplit(url).query)
    assert params['title']==['transmission']
    assert params['limit']==['100']
    assert params['postedFrom']==['12/01/2026']
    assert 'title' not in parse_qs(urlsplit(sam.listing({'start':'2026-12-01',
          'end':'2026-12-10'},None)).query)


def test_sam_literal_null_ui_link_falls_back_to_canonical_url():
    from collectors.common.config import load
    record=sam.parse(load('us_sam'),{'noticeId':'abc123','title':
       'Overhead power line construction','uiLink':'null','active':'Yes'},
       '2026-12-10T00:00:00+00:00')
    assert record['tender_url']=='https://sam.gov/opp/abc123/view'


def test_enrichment_prefers_grid_project_over_unrelated_it_procurement():
    unrelated={'record_id':'a','project':{'title':'Server procurement for IT department',
               'description':'Office computers and servers'},
               'contacts':[],'procurement':{}}
    grid={'record_id':'b','project':{'title':'Construction of overhead electric power line 110 kV',
          'description':'Build 110 kV overhead transmission line'},
          'contacts':[{'email':'project@example.test'}],
          'procurement':{'deadline_date':'2026-12-20'}}
    assert select_for_enrichment([unrelated,grid],1)==[grid]
    assert select_for_enrichment([unrelated,grid],0)==[]


def test_canonical_scope_reads_nested_real_tender_record():
    from scripts.agent_tools_live_country import canonical_scope
    authentic={'record_id':'example', 'project':{
        'title':'Construction of overhead 115 kV electric transmission line',
        'description':'Reconstruction of transmission network'},
        'procurement':{}, 'contacts':[]}
    assert canonical_scope(authentic)['verdict']=='relevant'
    assert select_for_enrichment([{'record_id':'bad','project':{
        'title':'Office IT server licenses','description':'Software procurement'}},authentic],1)==[authentic]
    assert canonical_scope({'project':{'title':'Server equipment', 'description':'IT systems'}})['verdict']=='excluded'
