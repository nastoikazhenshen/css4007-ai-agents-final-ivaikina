"""Regression controls for quality improvements; frozen real-source replay is separate."""
from copy import deepcopy
from datetime import datetime,timezone
import hashlib
import fitz
import pytest
from collectors.common.relevance import assess
from collectors.common.review_priority import priority
from collectors.common.document_text import extract,text_sections
from collectors.common.config import load
from collectors.common.records import notice
from collectors.thailand.mea import submission_schedule
from integration.collector_to_tender import mea_submission_proof,to_tender
from agent.official_research import classify_dates_with_evidence
from agent.contact_roles import same_email,non_buyer_contact
from integration.evidence_enrichment import review_proposals
from agent.openrouter_client import OpenRouterClient,FREE_MODELS,ProviderError
from tests.test_verified_fact_review import make_run,URL,CONTACT_QUOTE,EMAIL,proposal_contact,proposal_deadline
from tests.test_unified_registry import NOW
from integration.unified_registry import UnifiedRegistry

def test_multilingual_hardware_and_gazette_priorities():
    for title in ('Fornecimento de grampos de suspensão 138 kV',
                  'Suministro de grapas de anclaje 220 kV',
                  '154 kV askı klemensi alımı',
                  'Pengadaan klem gantung 150 kV'):
        assert assess(title)['verdict']=='relevant',title
    assert assess('Grampas para muebles')['verdict']=='excluded'
    admin=priority({'source_id':'mx_sidof','title':'Tipo de cambio para solventar obligaciones','buyer':'BANCO DE MEXICO'})
    assert admin['priority']=='p4_nonprocurement_title'
    assert priority({'source_id':'mx_sidof','title':'Aviso REF:123'})['priority']=='p3_unresolved'
    assert priority({'source_id':'mx_sidof','title':'COMISION FEDERAL DE ELECTRICIDAD - REF:582461'})['priority']=='p2_specification_review'

def test_mixed_pdf_preserves_page_local_quotes(tmp_path):
    path=tmp_path/'mixed.pdf'
    with fitz.open() as doc:
        p=doc.new_page();p.insert_text((40,40),'Bid deadline 25 December 2026 at 12:00 UTC')
        doc.new_page()
        p=doc.new_page();p.insert_text((40,40),'Bidder contact email: supplier@example.org')
        doc.save(path)
    result=extract(path)
    assert len(result['parts'])==1 and not result['complete']
    sections=list(text_sections(result['parts'][0]))
    assert len(sections)==3 and sections[1]['needs_ocr'] and not sections[0]['needs_ocr']
    assert sections[0]['locator'].endswith('page 1') and 'supplier' not in sections[0]['text']
    assert sections[2]['locator'].endswith('page 3') and 'supplier@example.org' in sections[2]['text']
    assert all(x['sha256']==hashlib.sha256(path.read_bytes()).hexdigest() for x in sections)

def test_exact_contact_role_and_case():
    assert same_email('Name@EXAMPLE.ORG','Name@example.org')
    assert not same_email('Name@example.org','name@example.org')
    assert non_buyer_contact('Tender awarded. Supplier email: sales@example.org','sales@example.org')
    assert not non_buyer_contact('Supplier email: sales@example.org. Procurement contact: buyer@example.org','buyer@example.org')

def test_independent_verifier_rejects_supplier_and_changed_case(tmp_path):
    with UnifiedRegistry(tmp_path/'u.db') as db:
        db.ingest_run(make_run(with_contact=True),now=NOW);rid=db.inventory(now=NOW)[0]['record_id'];record=db.get(rid)
        prop=proposal_contact(email=EMAIL.upper(),excerpt=CONTACT_QUOTE)
        assert not review_proposals(record,prop,now=NOW)['accepted']
        q='Tender procurement record. Successful bidder email: sales@example.org'
        ev=[{'source_url':URL,'field_path':'contacts.email','excerpt':q,'checked_at':NOW.isoformat()}]
        assert not review_proposals(record,proposal_contact(email='sales@example.org',excerpt=q),tool_evidence=ev,now=NOW)['accepted']

def test_conflicting_fresh_submission_deadlines_abstain(tmp_path):
    with UnifiedRegistry(tmp_path/'u.db') as db:
        db.ingest_run(make_run(missing_deadline=True),now=NOW);rid=db.inventory(now=NOW)[0]['record_id']
        q='Batas akhir pemasukan penawaran tanggal 15 Desember 2026 pukul 13:30 WIB'
        ev=[{'source_url':URL,'field_path':'procurement.deadline_date','excerpt':q,'checked_at':NOW.isoformat()}]
        result=review_proposals(db.get(rid),proposal_deadline(),tool_evidence=ev,now=NOW)
        assert not result['accepted']
        assert any(x['reason']=='conflicting_current_submission_dates_require_amendment_review' for x in result['rejected'])

def test_additional_date_roles_never_submission():
    cases=[('Fecha y hora fin recepción de documentos en soporte físico 14/12/2026 11:00','physical_documents'),
           ('Sesión de Aclaraciones 19/11/2026 10:30','clarifications'),
           ('Fallo 14/01/2027 17:00','award'),
           ('Audiencia pública 16/12/2026 10:00','hearing')]
    for q,kind in cases:
        assert classify_dates_with_evidence(q,'https://example.org')[0]['date_type']==kind

def test_mea_deadline_exact_source_identity_and_original_field():
    identifier='e6312b52-9432-4d11-9ac4-56ca5c3047cc'
    url='https://procurement.mea.or.th/Procurement/Detail/'+identifier
    title='งานก่อสร้างสายส่งอากาศ 115 kV'
    q='25 ธ.ค. 69 เวลา 09:00 - 12:00 น.'
    stamp=submission_schedule(q)
    assert stamp=='2026-12-25T12:00:00+07:00'
    assert submission_schedule('25 ธ.ค. 69 09:00 26 ธ.ค. 69 12:00') is None
    r=notice(load('th_mea'),id=identifier,title=title,buyer='MEA',url=url,raw={},now='2026-12-06T00:00:00+00:00',deadline=stamp)
    r['raw_payload'].update(detail_url=url,detail_checked_at=r['fetched_at'],verified_detail={'source_id':identifier,'title':title,'submission_deadline':stamp,'deadline_basis':'MEA กำหนดเสนอราคา published closing time','fields':{'ชื่อโครงการที่จัดซื้อจัดจ้าง':title,'กำหนดเสนอราคา':q}})
    assert mea_submission_proof({'source_id':'th_mea'},r)[:3]==('2026-12-25','12:00','Asia/Bangkok')
    tender=to_tender({'source_id':'th_mea'},r,now=datetime(2026,12,6,tzinfo=timezone.utc))
    assert tender['procurement']['deadline_date']=='2026-12-25'
    assert tender['assessment']['decision']=='pending_verification'
    forged=deepcopy(r);forged['raw_payload']['verified_detail']['source_id']='wrong'
    assert mea_submission_proof({'source_id':'th_mea'},forged) is None
    forged=deepcopy(r);forged['raw_payload']['verified_detail']['fields']['กำหนดเสนอราคา']=''
    assert mea_submission_proof({'source_id':'th_mea'},forged) is None

def test_rate_limited_model_paused_no_extra_paid_or_free_requests(monkeypatch):
    model=FREE_MODELS[0];client=OpenRouterClient(api_key='mock')
    client._catalog=[{'id':model,'pricing':{'prompt':'0','completion':'0'},'supported_parameters':[]}]
    called=[]
    def request(*args,**kwargs):
        called.append(1);raise ProviderError('OpenRouter HTTP 429')
    monkeypatch.setattr(client,'_request',request)
    for _ in range(2):
        with pytest.raises(ProviderError,match='429'):client.complete(model,[{'role':'user','content':'test'}])
    assert len(called)==1

def test_regional_pncp_pagination_preserves_scope():
    from collectors.brazil import pncp
    from urllib.parse import parse_qs,urlsplit
    url=pncp.listing({'open_proposals':True,'end':'2026-12-31','page_size':10,'pncp_uf':'SP'},4)
    q=parse_qs(urlsplit(url).query);assert q['uf']==['SP'] and q['tamanhoPagina']==['10']
    page=pncp.page({'data':[],'totalRegistros':12,'totalPaginas':2,'numeroPagina':1},url)
    assert parse_qs(urlsplit(page.next_url).query)['uf']==['SP']
