"""Eight-country bounded collection and false-absence regressions (offline)."""
from datetime import date
from types import SimpleNamespace
from urllib.parse import parse_qs, urlsplit
import httpx
from collectors.usa import sam
from collectors.run import execute
from collectors.common.config import load
from scripts import agent_tools_live_country as live


def test_sam_multi_title_scopes_preserve_both_notices(monkeypatch, tmp_path):
    monkeypatch.setenv("SAM_API_KEY", "only-unit-test-secret")
    calls=[]
    def respond(request):
        term=request.url.params.get("title")
        calls.append(term)
        assert term in {"transmission", "insulator"}
        row={"noticeId":"id-"+term,"title":"Construction of 115 kV overhead electric line "+term,
             "active":"Yes","uiLink":None,"description":"https://api.sam.gov/prod/opportunities/v1/noticedesc"}
        return httpx.Response(200,json={"opportunitiesData":[row],"totalRecords":1})
    client=httpx.Client(transport=httpx.MockTransport(respond))
    run,report=execute("us_sam",{"start":"2026-12-01","end":"2026-12-10",
        "sam_terms":["transmission","insulator"],"page_size":50,"max_pages":1,
        "output":str(tmp_path),"request_interval":0},client=client,sleep=lambda _:None)
    assert sorted(calls)==["insulator","transmission"]
    assert len(run["tenders"])==2
    assert report["central_records"]==2
    assert all(x["description_original"] is None for x in run["tenders"])
    assert run["coverage"]["verified_complete"] is True  # Only 2 explicit TITLE query partitions.


def test_sam_same_notice_from_two_titles_deduplicates(monkeypatch, tmp_path):
    monkeypatch.setenv("SAM_API_KEY", "offline-test")
    def respond(request):
        row={"noticeId":"shared","title":"Power transmission and distribution lines",
             "active":"Yes"}
        return httpx.Response(200,json={"opportunitiesData":[row],"totalRecords":1})
    client=httpx.Client(transport=httpx.MockTransport(respond))
    run,_=execute("us_sam",{"start":"2026-12-01","end":"2026-12-10",
         "sam_terms":["transmission","distribution"],"max_pages":1,
         "output":str(tmp_path)},client=client,sleep=lambda _:None)
    assert len(run["tenders"])==1


def test_live_country_probe_brazil_forward_proposal_and_multimodality(monkeypatch,tmp_path):
    captured=[]
    def fake(cmd,**kwargs):
        captured.append(cmd)
        return SimpleNamespace(returncode=0,stdout="",stderr="")
    monkeypatch.setattr(live.subprocess,"run",fake)
    r=live.run("BR",tmp_path,max_runtime=1,enrich_limit=0)
    cmd=captured[0]
    assert cmd[cmd.index("--source")+1]=="br_pncp"
    assert cmd[cmd.index("--modalities")+1:cmd.index("--page-size")]==["4","6","8"]
    assert date.fromisoformat(cmd[cmd.index("--end")+1])>date.today()
    assert r["source_candidates"]==0 and r["collector_run_status"]=="not_run"


def test_live_country_argentina_uses_national_works_portal_not_one_seed(monkeypatch,tmp_path):
    captured=[]
    def fake(cmd,**kwargs):
        captured.append(cmd)
        return SimpleNamespace(returncode=0,stdout="",stderr="")
    monkeypatch.setattr(live.subprocess,"run",fake)
    r=live.run("AR",tmp_path,max_runtime=1,enrich_limit=0)
    assert captured[0][captured[0].index("--source")+1]=="ar_contratar"
    assert r["source"]=="ar_contratar"


def test_live_country_turkey_inspects_bounded_original_documents(monkeypatch,tmp_path):
    captured=[]
    def fake(cmd,**kwargs):
        captured.append(cmd)
        return SimpleNamespace(returncode=0,stdout="",stderr="")
    monkeypatch.setattr(live.subprocess,"run",fake)
    live.run("TR",tmp_path,max_runtime=1,enrich_limit=0)
    assert captured[0][captured[0].index("--document-limit")+1]=="2"


def test_peru_and_thailand_alternatives_remain_separate_and_unverified():
    from scripts.tenderscout_sync import COUNTRY_SOURCES
    assert "pe_world_bank" in COUNTRY_SOURCES["PE"]
    assert "th_mea" in COUNTRY_SOURCES["TH"]
    from collectors.common.world_bank import COUNTRIES
    assert COUNTRIES["PE"]=="Peru" and COUNTRIES["TH"]=="Thailand"


def test_mexico_multiple_contest_ids_never_invent_single_submission_date():
    from collectors.mexico.sidof import apply_detail,parse
    raw={"codNota":"1234567","fecha":"10-12-2026","titulo":"Licitaciones de CFE","codOrgaDos":"CFE"}
    r=parse(load("mx_sidof"),raw,"2026-12-10T00:00:00+00:00")
    content="<div>Concursos CFE-TEST-1234567890 y CFE-TEST-0987654321. Límite para presentación de ofertas: 30/12/2026, 13:00</div>"
    out=apply_detail(r,{"codNota":"1234567","cadenaContenido":content},
             "https://sidof.segob.gob.mx/dof/sidof/notas/nota/1234567",
             "2026-12-10T00:00:00+00:00")
    assert len(out["raw_payload"]["discovered_contest_ids"])==2
    assert out["deadline_text"] is None

def test_document_tool_and_ocr_calls_do_not_assert_verified_facts():
    from scripts.agent_tools_live_country import inspect_bounded_documents
    from types import SimpleNamespace
    called=[]
    def invoke(name,*args):
        called.append((name,args))
        if name=='inspect_document':
            return SimpleNamespace(status='partial',facts={
                'image_ids_for_vision':['page-1'],
                'issues':[{'reason':'ocr_required'}],
                'deadline_candidates':[{'unverified':True}],
                'contact_leads':[]})
        if name=='translate_and_extract':
            return SimpleNamespace(status='partial',facts={
                'translation_status':'original_text_supplied_to_model_translation_required'})
        assert name=='extract_image_text'
        return SimpleNamespace(status='success',facts={
            'ocr_status':'local_text_extracted_unverified'}),None
    report=inspect_bounded_documents({'documents':[
        {'url':'https://example.org/notice.pdf?token=private-value'},
        {'url':'https://example.org/second.pdf'}]},invoke,limit=1)
    assert len(report)==1
    assert [k for k,_ in called]==['inspect_document','translate_and_extract','extract_image_text']
    assert report[0]['translate_tool_status']=='partial'
    assert report[0]['facts_verified'] is False
    assert report[0]['rendered_pages_checked']==1
    assert 'private-value' not in report[0]['document_url']
    assert report[0]['ocr_checks'][0]['independently_verified'] is False


def test_document_enrichment_prefers_original_scanned_notice_at_equal_scope():
    from scripts.agent_tools_live_country import select_for_enrichment
    title='Reconstruction of overhead 110 kV electric transmission line'
    without={'record_id':'a','project':{'title':title},'documents':[],
             'procurement':{},'contacts':[]}
    with_doc={'record_id':'b','project':{'title':title},'documents':[
             {'url':'https://example.org/notice.pdf'}], 'procurement':{},'contacts':[]}
    assert select_for_enrichment([without,with_doc],1)==[with_doc]
