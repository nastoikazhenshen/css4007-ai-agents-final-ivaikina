"""A changing public live index must retain subsequent notices without claiming full coverage."""
import httpx
from collectors.opportunities import execute
from collectors.common.config import load
from collectors.common.pagination import Pager, Page
from collectors.common.runtime import CollectorState, Fetcher


def purchase(number):
    return dict(numeroControlePNCP=f'12345678000190-1-{number:06d}/2026',
                anoCompra=2026,sequencialCompra=number,
                orgaoEntidade=dict(cnpj='12345678000190',razaoSocial='Synthetic grid buyer'),
                objetoCompra='Construction of an overhead power transmission line',
                situacaoCompraId=1,situacaoCompraNome='Divulgada no PNCP',
                dataAberturaProposta='2020-01-01T00:00:00Z',
                dataEncerramentoProposta='2099-12-01T12:00:00Z',valorTotalHomologado=None)


def options(tmp_path,**changes):
    value=dict(start='2026-01-01',end='2099-12-31',modalities=[4],output=str(tmp_path),
               item_limit=0,document_limit=0,document_list_limit=0,request_interval=0)
    value.update(changes)
    return value


def changing_feed(request):
    if '/contratacoes/' in request.url.path:
        page=int(request.url.params['pagina'])
        numbers={1:[1,2],2:[2,3],3:[4,5]}[page]
        return httpx.Response(200,json=dict(data=[purchase(n) for n in numbers],
            totalRegistros=4 if page==1 else 5,totalPaginas=3,numeroPagina=page))
    return httpx.Response(200,json=purchase(int(request.url.path.rsplit('/',1)[1])))


def test_changing_count_and_overlap_retain_all_subsequent_cards_and_replay(tmp_path):
    client=httpx.Client(transport=httpx.MockTransport(changing_feed))
    run,report=execute('br_pncp',options(tmp_path),client=client)
    assert len(run['tenders'])==report['central_records']==5
    assert report['scopes'][0]['pages']==3
    assert report['scopes'][0]['source_totals_seen']==[4,5]
    assert report['scopes'][0]['overlap_rows']==1
    assert run['run_status']=='partial' and not run['coverage']['verified_complete']
    assert any('completeness is unproven' in e['message'] for e in run['errors'])
    assert all(r['title_original'] and r['tender_url'] and not r['contact_hints'] for r in run['tenders'])
    _,repeat=execute('br_pncp',options(tmp_path),client=client)
    assert repeat['changes']==dict(new=0,changed=0,unchanged=5)
    assert repeat['sqlite_integrity']=='ok'
    client.close()


def test_page_budget_resumes_through_count_change_without_losing_saved_rows(tmp_path):
    client=httpx.Client(transport=httpx.MockTransport(changing_feed))
    first,_=execute('br_pncp',options(tmp_path,max_pages=1),client=client)
    assert len(first['tenders'])==2 and first['coverage']['next_cursor']
    resumed,report=execute('br_pncp',options(tmp_path,resume=True),client=client)
    assert len(resumed['tenders'])==5 and report['scopes'][0]['pages']==2
    assert report['scopes'][0]['source_totals_seen']==[4,5]
    assert not resumed['coverage']['verified_complete']
    assert report['changes']['new']==3
    client.close()


def test_dynamic_pncp_still_stops_a_repeated_page(tmp_path):
    calls=[]
    def repeat(request):
        if '/contratacoes/' not in request.url.path:
            return httpx.Response(200,json=purchase(int(request.url.path.rsplit('/',1)[1])))
        n=int(request.url.params['pagina']);calls.append(n)
        return httpx.Response(200,json=dict(data=[purchase(1),purchase(2)],
            totalRegistros=2+n,totalPaginas=1000,numeroPagina=n))
    client=httpx.Client(transport=httpx.MockTransport(repeat))
    run,report=execute('br_pncp',options(tmp_path),client=client)
    assert calls==[1,2]
    assert len(run['tenders'])==2 and not run['coverage']['verified_complete']
    assert any('Repeated page' in e['message'] for e in run['errors'])
    client.close()


def test_default_pager_remains_strict_for_other_sources(tmp_path):
    state=CollectorState(tmp_path);calls=[]
    def respond(request):
        n=int(request.url.params['page']);calls.append(n)
        return httpx.Response(200,json=dict(rows=[dict(id=n)],total=n,next='https://pncp.gov.br/example?page='+str(n+1)))
    client=httpx.Client(transport=httpx.MockTransport(respond))
    fetch=Fetcher(load('br_pncp'),state,client,sleep=lambda _:None)
    pager=Pager(fetch,'strict','https://pncp.gov.br/example?page=1',
                lambda data,url:Page(data['rows'],data['next'],data['total']),lambda r:str(r['id'])).collect()
    assert calls==[1,2] and len(pager.rows)==1 and not pager.complete
    assert 'restart required' in str(pager.error)
    client.close();state.close()
