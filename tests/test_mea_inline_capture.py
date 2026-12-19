"""Regression tests for source-bound inline image and frozen source identity."""
import base64,hashlib,io,json,sqlite3
from types import SimpleNamespace
from PIL import Image
from lxml import html
from agent.local_evidence import verified_local_contact_images
from collectors.thailand.mea_contact import inline_contact_images
from scripts.production_tool_acceptance import discovery_identity

def test_only_email_row_inline_image_captured(tmp_path):
    b=io.BytesIO();Image.new('RGBA',(12,4),(0,0,0,0)).save(b,format='PNG')
    pixels=b.getvalue();enc=base64.b64encode(pixels).decode()
    source=f'<table class="detailTable"><tr><td>Price</td><td><img src="data:image/png;base64,{enc}"></td></tr><tr><td>ผู้ลงประกาศ : X Email : <img src="data:image/png;base64,{enc}"></td></tr></table>'.encode()
    url='https://procurement.mea.or.th/Procurement/Detail/abc'
    images=inline_contact_images(html.fromstring(source),url,source,tmp_path)
    assert len(images)==1 and images[0]['sha256']==hashlib.sha256(pixels).hexdigest()
    assert images[0]['notice_sha256']==hashlib.sha256(source).hexdigest()
    assert images[0]['source_url']==url and 'Email' in images[0]['contact_label']
    raw={'source_tender_id':'abc','raw_payload':{'detail_url':url,'verified_detail':{'source_id':'abc'},'contact_images':images}}
    con=sqlite3.connect(':memory:');con.execute('CREATE TABLE leads(record_id TEXT,raw_json TEXT)');con.execute('INSERT INTO leads VALUES (?,?)',('x',json.dumps(raw)))
    db=SimpleNamespace(db=con,get=lambda rid:{'source':{'source_id':'th_mea','tender_url':url}})
    assert len(verified_local_contact_images(db,'x',tmp_path))==1
    from pathlib import Path
    Path(images[0]['local_path']).write_bytes(b'tampered')
    assert not verified_local_contact_images(db,'x',tmp_path)
    con.close()

def test_encoded_argentina_url_same_identity():
    assert discovery_identity({'source_id':'ar_contratar','official_url':'https://contratar.gob.ar/?qs=x%7Cy%3D'})==discovery_identity({'source_id':'ar_contratar','official_url':'https://contratar.gob.ar/?qs=x|y='})
    assert discovery_identity({'source_id':'other','official_url':'https://example.com/?qs=x%7Cy'})!=discovery_identity({'source_id':'other','official_url':'https://example.com/?qs=x|y'})


def test_real_pln_service_wording_not_material_tender():
    from collectors.common.relevance import assess
    assert assess('Pekerjaan Jasa Petugas Ground Patrol SUTT 150 kV Tersebar')['verdict']=='excluded'
    assert assess('KHS PEMANGKASAN POHON ROW SUTT 150 KW & PEMBERSIHAN TAPAK TOWER')['verdict']=='excluded'
    assert assess('Ground Patrol SUTT 150 kV with replacement of suspension insulators')['verdict']=='needs_documents'
    assert assess('Rekonduktoring SUTT 150 KV Batu Besar – Nongsa')['verdict']=='relevant'


def test_raw_mea_connector_recall_not_generic_bolts():
    from collectors.common.relevance import assess
    assert assess('ซื้อSplit Bolt Connector (Cu) for 1/0-4 AWG (code 6145-072-42000) จำนวน 4,000 ตัว')['verdict']=='relevant'
    assert assess('Machine Bolt ขนาดเส้นผ่านศูนย์กลาง 5/8 นิ้ว ยาว 18 นิ้ว จำนวน 14,000 ชุด')['verdict']=='excluded'
    assert assess('Split Bolt Connector for furniture assembly')['verdict']=='excluded'
    assert assess('Underground cable and split bolt connector for copper conductors')['verdict']=='excluded'
