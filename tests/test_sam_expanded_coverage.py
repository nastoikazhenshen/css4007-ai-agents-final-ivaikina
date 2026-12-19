"""Offline regression of public SAM.gov high-recall, credential redaction and description identity."""
from datetime import date
from urllib.parse import parse_qs, urlsplit
import json

import httpx
import pytest

from collectors.usa import sam
from collectors.run import execute
from collectors.common.runtime import safe_url


def test_profile_has_separate_titles_and_naics_not_one_word():
    focused=sam.profile_scopes('focused')
    expanded=sam.profile_scopes('expanded')
    assert len(focused)>=9 and len(expanded)>len(focused)
    assert {'kind':'naics','ncode':'237130'} in expanded
    assert expanded[0]=={'kind':'naics','ncode':'237130'}  # First preserve sector-specific recall.
    assert expanded[1]=={'kind':'title','title':'transmission line'}
    assert {'kind':'title','title':'bird diverter'} in expanded
    assert any(x.get('title')=='insulator' for x in expanded)
    assert any(x.get('title')=='OPGW' for x in expanded)
    assert len({tuple(sorted(x.items())) for x in expanded})==len(expanded)
    with pytest.raises(ValueError):sam.profile_scopes('not-a-profile')


def test_naics_scope_is_true_official_api_parameter(monkeypatch):
    monkeypatch.setenv('SAM_API_KEY','UNIT_TEST_DO_NOT_LOG')
    opts={'start':'2026-11-10','end':'2026-12-10','page_size':75}
    url=sam.listing(opts,{'kind':'naics','ncode':'237130'})
    q=parse_qs(urlsplit(url).query)
    assert q['ncode']==['237130']
    assert 'title' not in q
    assert q['postedFrom']==['11/10/2026'] and q['postedTo']==['12/10/2026']
    assert q['limit']==['75']
    assert 'UNIT_TEST_DO_NOT_LOG' not in safe_url(url)


@pytest.mark.parametrize('url',[
    'http://api.sam.gov/prod/opportunities/v1/noticedesc?noticeid=abc',
    'https://not-api.sam.gov/prod/opportunities/v1/noticedesc?noticeid=abc',
    'https://api.sam.gov/prod/opportunities/v1/noticedesc?noticeid=other',
    'https://api.sam.gov/admin?noticeid=abc',
    'https://api.sam.gov:9999/prod/opportunities/v1/noticedesc?noticeid=abc',
    'null',
])
def test_description_link_rejects_wrong_identity_or_origin(url):
    assert sam.description_link({'noticeId':'abc','description':url}) is None


def test_description_link_discards_source_supplied_key():
    result=sam.description_link({'noticeId':'abc',
        'description':'https://api.sam.gov/prod/opportunities/v1/noticedesc?noticeid=abc&api_key=ATTACKER'})
    assert result=='https://api.sam.gov/prod/opportunities/v1/noticedesc?noticeid=abc'
    assert 'ATTACKER' not in result


def test_description_fetch_official_evidence_not_live_status(monkeypatch):
    monkeypatch.setenv('SAM_API_KEY','FICTITIOUS_TEST_ONLY')
    class Response:
        content=b'<main>Construction of overhead 115 kV power transmission line.</main>'
        headers={'content-type':'text/html'}
        text=content.decode()
    class FakeFetch:
        def get(self,url):
            assert urlsplit(url).hostname=='api.sam.gov'
            assert parse_qs(urlsplit(url).query)['api_key']==['FICTITIOUS_TEST_ONLY']
            return Response()
    from collectors.common.config import load
    row={'noticeId':'abc','title':'Grid improvement','active':'Yes',
        'description':'https://api.sam.gov/prod/opportunities/v1/noticedesc?noticeid=abc'}
    record=sam.parse(load('us_sam'),row,'2026-12-10T00:00:00+00:00')
    assert record['description_original'] is None
    assert sam.enrich_description(FakeFetch(),record) is True
    assert '115 kV' in record['description_original']
    assert record['raw_payload']['sam_description_status']=='retrieved'
    assert 'api_key=' not in json.dumps(record)
    assert record['raw_status']=='Yes'
    assert record['deadline_text'] is None


def test_profile_collection_enriches_by_naics_and_keeps_original_notice(monkeypatch,tmp_path):
    monkeypatch.setenv('SAM_API_KEY','FAKE_API_KEY_NOT_REAL')
    seen=[]
    def handle(request):
        path=request.url.path
        seen.append((path,request.url.params.get('title'),request.url.params.get('ncode')))
        if path.endswith('/noticedesc'):
            assert request.url.params['noticeid']=='shared'
            return httpx.Response(200,headers={'content-type':'text/html'},
                text='<p>Construction of overhead 115 kV power transmission line and insulators.</p>')
        assert request.url.params['api_key']=='FAKE_API_KEY_NOT_REAL'
        if request.url.params.get('ncode')=='237130':
            row={'noticeId':'shared','title':'Rural grid enhancement','active':'Yes',
                'naicsCode':'237130','pointOfContact':[{'fullName':'Procurement Officer',
                  'email':'buyer@example.test'}],
                'description':'https://api.sam.gov/prod/opportunities/v1/noticedesc?noticeid=shared'}
            return httpx.Response(200,json={'totalRecords':1,'opportunitiesData':[row]})
        return httpx.Response(200,json={'totalRecords':0,'opportunitiesData':[]})
    with httpx.Client(transport=httpx.MockTransport(handle)) as client:
        run,report=execute('us_sam',{'start':'2026-11-10','end':'2026-12-10',
            'sam_profile':'focused','sam_description_limit':3,'page_size':100,
            'max_pages':1,'output':str(tmp_path),'request_interval':0},
            client=client,sleep=lambda _:None)
    assert len(run['tenders'])==1
    r=run['tenders'][0]
    assert r['source_tender_id']=='shared'
    assert '115 kV' in r['description_original']
    assert r['contact_hints'][0]['email']=='buyer@example.test'
    assert report['sam_search']['scopes_planned']==len(sam.profile_scopes('focused'))
    assert report['sam_search']['descriptions_retrieved']==1
    assert report['central_records']==1
    assert report['sqlite_integrity']=='ok'
    assert 'FAKE_API_KEY_NOT_REAL' not in (tmp_path/'us_sam'/'report.json').read_text()
    assert len(seen)==len(sam.profile_scopes('focused'))+1
    assert run['run_status']=='success'


def test_description_request_budget_does_not_spend_on_all_titles(monkeypatch,tmp_path):
    monkeypatch.setenv('SAM_API_KEY','FAKE_KEY')
    counts={'descriptions':0}
    def handle(request):
        if request.url.path.endswith('/noticedesc'):
            counts['descriptions']+=1
            return httpx.Response(200,text='Construction of a 115 kV power line')
        return httpx.Response(200,json={'totalRecords':2,'opportunitiesData':[
            {'noticeId':'a','title':'Overhead transmission line','active':'Yes',
             'description':'https://api.sam.gov/prod/opportunities/v1/noticedesc?noticeid=a'},
            {'noticeId':'b','title':'Insulator supply for 230 kV line','active':'Yes',
             'description':'https://api.sam.gov/prod/opportunities/v1/noticedesc?noticeid=b'}]})
    with httpx.Client(transport=httpx.MockTransport(handle)) as client:
        run,report=execute('us_sam',{'start':'2026-11-10','end':'2026-12-10',
           'query':'power','sam_description_limit':1,'max_pages':1,
           'output':str(tmp_path)},client=client,sleep=lambda _:None)
    assert counts['descriptions']==1
    assert len(run['tenders'])==2
    assert report['sam_search']['description_attempts']==1


def test_scoped_profile_rotates_and_marks_incomplete_coverage(monkeypatch,tmp_path):
    monkeypatch.setenv('SAM_API_KEY','TEST_KEY_NOT_REAL')
    requested=[]
    def handler(request):
        requested.append(dict(request.url.params))
        return httpx.Response(200,json={'opportunitiesData':[],'totalRecords':0})
    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        run,report=execute('us_sam',{
            'start':'2026-12-01','end':'2026-12-10',
            'sam_profile':'expanded','sam_scope_start':2,
            'sam_scope_count':2,'sam_description_limit':0,
            'max_pages':1,'output':str(tmp_path),'request_interval':0,
        },client=client,sleep=lambda _:None)
    assert len(requested)==2
    total = len(sam.profile_scopes('expanded'))
    assert report['sam_search']['profile_scope_total']==total
    assert report['sam_search']['profile_scope_start']==2
    assert report['sam_search']['profile_scopes_remaining']==total-4
    assert report['sam_search']['scopes_completed']==2
    assert not run['coverage']['verified_complete']
    assert run['run_status']=='unavailable'  # Empty sampled scopes cannot imply complete US coverage.
    assert report['sam_search']['selected_scopes_complete']
    assert report['sam_search']['profile_complete'] is False


def test_sam_429_never_retries_and_keeps_diagnostic(monkeypatch,tmp_path):
    monkeypatch.setenv('SAM_API_KEY','OFFLINE_KEY')
    attempts=[]
    def handler(req):
        attempts.append(str(req.url.path))
        return httpx.Response(429,json={'error':'rate limit exceeded'})
    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        run,report=execute('us_sam',{
            'start':'2026-12-01','end':'2026-12-10',
            'sam_profile':'expanded','sam_scope_start':0,'sam_scope_count':3,
            'max_pages':1,'output':str(tmp_path),'request_interval':0,
        },client=client,sleep=lambda _:None)
    assert len(attempts)==1
    assert run['run_status']=='unavailable'
    assert report['errors'][0]['error_code']=='http_429'
    assert run['coverage']['verified_complete'] is False
