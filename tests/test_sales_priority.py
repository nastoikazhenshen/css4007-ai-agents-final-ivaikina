"""Commercial visibility regressions; controlled source-shaped examples."""
from datetime import datetime,timezone
from integration.sales_priority import scope_match,annotate_row,published_submission
from collectors.common.relevance import assess
import pytest


@pytest.mark.parametrize(('title', 'description', 'capture', 'commercial'), [
    ('Reconstruction of a 230 kV transmission line', None, 'relevant', 'adjacent'),
    ('Instalación de dispositivos antiaves en líneas de transmisión', None, 'relevant', 'adjacent'),
    ('ปรับปรุงระบบส่งไฟฟ้า 115 กิโลโวลต์ เพื่อจ่ายไฟฟ้าให้สองจังหวัด', None, 'relevant', 'adjacent'),
    ('เสริมความมั่นคงระบบไฟฟ้าในพื้นที่สองจังหวัด', None, 'needs_documents', 'adjacent'),
    ('Rehabilitation of the 115-kV North–South line', None, 'needs_documents', 'adjacent'),
    ('Grid reliability package', 'The works include reconstruction of a 115 kV transmission line.', 'relevant', 'adjacent'),
    ('Construction of an underground cable and a 115 kV overhead line', None, 'relevant', 'direct'),
    ('Supply of school stadium equipment', 'Part of the provincial transmission line upgrade.', 'excluded', 'out_of_scope'),
    ('Supply of LED lamps for transmission line reconstruction', None, 'excluded', 'out_of_scope'),
    ('Electrical installation for a supermarket', None, 'excluded', 'out_of_scope'),
    ('Construction of a subsea power transmission line', None, 'excluded', 'out_of_scope'),
])
def test_line_scope_prioritizes_recall_without_obvious_non_target_purchases(title, description, capture, commercial):
    assert assess(title, description)['verdict'] == capture
    assert scope_match(title, description)['level'] == commercial


@pytest.mark.parametrize(('title', 'description'), [
    ('400/154/33 kV Bayramiç Havza Substation',
     'Design, supply and construction of the Bayramiç Havza air-insulated substation (AIS).'),
    ('400/154/33 kV Bayramiç Havza Substation',
     'The contract covers the 400 / 154 / 33 kV Bayramiç Havza air-insulated substation (AIS). '
     'The contractor will design, build and commission equipment at the 400/154/33 kV Bayramiç Havza substation, '
     'including erection, construction and testing.'),
    ('400/154/33 kV Bayramiç Havza Trafo Merkezi (AIS) Anahtar Teslimi İhalesi', None),
    ('Construcción de subestación de 220 kV aislada en aire', None),
    ('Construção de subestação de 138 kV isolada a ar', None),
    ('Pembangunan gardu induk berisolasi udara 150 kV', None),
    ('ก่อสร้างสถานีไฟฟ้าฉนวนอากาศ 115 เควี', None),
    ('Upgrade of the 115 kV air‑insulated switchyard', None),
])
def test_large_ais_substation_works_are_relevant_grid_projects(title, description):
    scope = scope_match(title, description)
    assert (scope['level'], scope['category']) == ('adjacent', 'ais_substation')
    capture = assess(title, description)
    assert capture['verdict'] == 'needs_documents'
    assert not capture['confirmed_product_fit']


@pytest.mark.parametrize(('title', 'description', 'level'), [
    ('400/154/33 kV Bayramiç Havza Substation', None, 'review'),
    ('Construction of a 154 kV GIS substation', None, 'review'),
    ('Construction of an 11 kV air-insulated substation', None, 'review'),
    ('400/154/33 kV Bayramiç Havza Substation',
     'The 400/154/33 kV air-insulated substation is the delivery point. '
     'A separate contract covers construction of a 154 kV substation.', 'review'),
    ('Supply of a power transformer for the 154 kV AIS substation', None, 'out_of_scope'),
    ('Supply of fasteners for the 154 kV AIS substation',
     'The 154 kV AIS substation will be constructed in June.', 'review'),
    ('Supply of LED lamps for the 154 kV AIS substation',
     'The 154 kV AIS substation will be constructed in June.', 'out_of_scope'),
    ('Routine maintenance of a 220 kV air-insulated switchyard', None, 'out_of_scope'),
    ('School stadium electrical installation',
     'The regional program also includes construction of a 154 kV AIS substation.', 'out_of_scope'),
])
def test_ais_classifier_does_not_borrow_scope_from_the_parent_project(title, description, level):
    scope = scope_match(title, description)
    assert scope['level'] == level
    assert scope['category'] != 'ais_substation'


NOW=datetime(2026,12,12,21,30,tzinfo=timezone.utc)
def test_real_report_subject_examples():
    assert scope_match("Rekonduktoring SUTT 150 KV Batu Besar – Nongsa")['level']=='direct'
    assert scope_match("Pengadaan dan Pemasangan Isolator Antifog 120 kN dan 210 kN")['level']=='direct'
    assert scope_match("ประกวดราคาซื้อINSULATOR,SUSPENSION,52-1")['category']=='insulators'
    assert scope_match("ประกวดราคาซื้ออุปกรณ์สายยึดโยง กลุ่ม1")['category']=='line_fittings'
    assert scope_match("61--CONDITIONER,POWER LINE")['level']=='out_of_scope'
    assert scope_match("ON THE CANALS 2027 INCLUSIVE RECREATIONAL EXPERIENCES")['level']=='out_of_scope'
    assert scope_match("ADQUISICION DE SISTEMAS FOTOVOLTAICOS")['level']=='out_of_scope'
    assert scope_match("CONSTRUÇÃO E INSTALAÇÃO DE REDES DE DISTRIBUIÇÃO DE ENERGIA ELÉTRICA")['level']=='adjacent'
    d="CFE-0001-CAAAT-0201-2026 Dispositivos Antiaves para Líneas de Transmisión Fecha de publicación en Micrositio"
    s=scope_match("COMISION FEDERAL DE ELECTRICIDAD - REF:582461",d)
    assert s['level']=='adjacent' and s['subject']=='Dispositivos Antiaves para Líneas de Transmisión'
    assert scope_match("Saratoga-Vasona 230 kV Line Reconductoring",planned=True)['level']=='direct'
def test_unknown_deadline_and_plan_never_become_active():
    row=annotate_row({'record_type':'tender','title_original':'Rekonduktoring SUTT 150 KV','central_decision':'pending_verification'},now=NOW)
    assert row['sales_status']=='deadline_review' and row['contact_optional']
    p=annotate_row({'record_type':'planned_project','title_original':'Línea 500 kV Lavalle – Chumbicha'},now=NOW)
    assert p['sales_status']=='planned_relevant'
def test_published_mexican_date_not_confused_with_current_status_or_multiple_contests():
    label='Límite para presentación de ofertas: 23/12/2026, 12:30'
    raw={'source_tender_id':'5803985','deadline_text':'2026-12-23T12:30:00',
         'description_original':label,'raw_payload':{'verified_detail':{'codNota':5803985},
         'discovered_contest_ids':['CFE-0001-CAAAT-0201-2026'],'deadline_label_original':label,
         'detail_checked_at':NOW.isoformat()}}
    assert published_submission(raw,'mx_sidof',NOW)
    raw['raw_payload']['discovered_contest_ids'].append('CFE-0001-CAAAT-0202-2026')
    assert not published_submission(raw,'mx_sidof',NOW)
def test_no_source_no_promotion_even_with_future_date():
    r=annotate_row({'record_type':'tender','title_original':'Construction of overhead transmission line',
                    'central_decision':'pending_verification','deadline_display_date':'2027-01-01'},now=NOW)
    assert r['sales_status']=='deadline_review'

def test_native_pncp_current_contactless_window_promotes_and_expiry_is_checked():
    from integration.sales_priority import native_current_window
    from integration.effective_routing import current_projection
    from tests.test_commercial_fundamentals import dayone
    from copy import deepcopy
    title='Construção de linha aérea de transmissão 230 kV'
    identifier='01974088000105-1-148/2026'
    url='https://pncp.gov.br/api/consulta/v1/orgaos/01974088000105/compras/2026/148'
    record=dayone()
    record['source'].update(source_id='br_pncp',source_url='https://pncp.gov.br/api/consulta/v1/contratacoes/publicacao',tender_url=url,official_url_verified=False,retrieved_at=NOW.isoformat())
    record['project'].update(country_code='BR',country_name_ru='Бразилия',title=title,description=None,buyer_name=None,scale='unknown')
    record['procurement'].update(tender_number=identifier,deadline_date=None,deadline_time=None,deadline_timezone=None,status='unknown',status_checked_at=NOW.isoformat())
    record['assessment'].update(decision='pending_verification',commercial_relevance='potential',project_categories=[],missing_fields=['contacts.email','procurement.deadline_date','procurement.status','project.scale'])
    record['contacts']=[];record['evidence']=[]
    source={'numeroControlePNCP':identifier,'objetoCompra':title,'situacaoCompraId':1,
            'tipoInstrumentoConvocatorioId':1,'dataAberturaProposta':'2026-12-11T09:00:00',
            'dataEncerramentoProposta':'2026-12-22T10:00:00'}
    raw={'source_tender_id':identifier,'tender_url':url,'title_original':title,'description_original':None,
         'deadline_text':source['dataEncerramentoProposta'],'fetched_at':NOW.isoformat(),'raw_payload':{'source_record':source}}
    assert native_current_window(record,raw,NOW)['reason']=='source_native_current_window'
    routed,meta=current_projection(record,None,now=NOW,raw=raw)
    assert routed['assessment']['decision']=='active' and not routed['contacts']
    assert meta['proof']['scope'].startswith('Current source-native')
    assert record['assessment']['decision']=='pending_verification'
    blocked,meta=current_projection(record,{'bad':'snapshot'},now=NOW,raw=raw)
    assert blocked['assessment']['decision']!='active'
    blocked,meta=current_projection(record,None,now=datetime(2026,12,23,tzinfo=timezone.utc),raw=raw)
    assert blocked['assessment']['decision']!='active'
    # When the integration endpoint fails, the current consultation payload
    # can independently establish a window for exactly the same procurement.
    import hashlib
    import json
    from integration.pncp_temporal import capture
    from agent.official_research import ResearchBlocked, SourcePolicy

    source.update(anoCompra=2026,sequencialCompra=148,orgaoEntidade={'cnpj':'01974088000105'},
                  existeResultado=False,dataAtualizacaoGlobal='2026-12-12T09:00:00')
    integration_url=url.replace('/api/consulta/','/api/pncp/')

    class Reader:
        def get(self, endpoint):
            if endpoint==integration_url:
                raise ResearchBlocked('http_503')
            assert endpoint==url
            return {'content':json.dumps(source).encode()}

    snapshot,error=capture(identifier,url,SourcePolicy.load('br_pncp'),reader=Reader())
    assert not error and snapshot['kind']=='pncp_consultation'
    snapshot['observations'][1]['checked_at']=NOW.isoformat()
    for status, subject, decision in (
        (1,title,'active'),
        (2,title,'pending_verification'),
        (1,'Construction of an unrelated office','pending_verification'),
    ):
        body=json.dumps({**source,'situacaoCompraId':status,'objetoCompra':subject})
        snapshot['observations'][1].update(body=body,sha256=hashlib.sha256(body.encode()).hexdigest())
        projected,meta=current_projection(record,snapshot,now=NOW)
        assert projected['assessment']['decision']==decision,meta
        assert not projected['contacts']
    compras={**record,'source':{**record['source'],'source_id':'br_compras'}}
    detail={**raw,'raw_payload':{'verified_detail':source,'detail_url':url,'detail_checked_at':NOW.isoformat()}}
    projected,meta=current_projection(compras,None,now=NOW,raw=detail)
    assert projected['assessment']['decision']=='active',meta
    assert native_current_window(compras,raw,NOW) is None
    source['situacaoCompraId']=2
    assert native_current_window(record,raw,NOW) is None

def test_native_sam_rejects_sources_sought_small_business_or_unknown_zone():
    from integration.sales_priority import native_current_window
    identifier='a'*32;url='https://sam.gov/opp/'+identifier+'/view'
    title='Construction of overhead transmission lines'
    src={'noticeId':identifier,'title':title,'active':'Yes','type':'Solicitation',
         'responseDeadLine':'2026-12-23T15:00:00Z'}
    record={'source':{'source_id':'us_sam','tender_url':url,'source_url':'https://api.sam.gov/opportunities/v2/search'},
            'project':{'title':title,'description':None,'country_code':'US'},'procurement':{'status':'unknown'}}
    raw={'source_tender_id':identifier,'title_original':title,'description_original':None,'tender_url':url,
         'deadline_text':src['responseDeadLine'],'fetched_at':NOW.isoformat(),'raw_payload':{'source_record':src}}
    assert native_current_window(record,raw,NOW)
    src['type']='Sources Sought';assert native_current_window(record,raw,NOW) is None
    src['type']='Solicitation';src['typeOfSetAside']='SBA';assert native_current_window(record,raw,NOW) is None
    src.pop('typeOfSetAside');src['responseDeadLine']=raw['deadline_text']='2026-12-23T15:00:00'
    assert native_current_window(record,raw,NOW) is None
