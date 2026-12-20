"""Regression controls for identity-linked collector email images."""
import hashlib,json
from pathlib import Path
from agent.local_evidence import verified_local_documents
from agent.tools_impl import TenderTools
from tests.test_official_research import tender
from types import SimpleNamespace
import sqlite3

def test_verified_local_path_hash_and_url(tmp_path):
    f=tmp_path/'contact.png';f.write_bytes(b'\x89PNG\r\n\x1a\n' + b'example')
    url='https://procurement.mea.or.th/contact/image.png'
    record=tender(country='TH',source='th_mea',host='procurement.mea.or.th')
    record['documents']=[{'url':url,'title':'Official procurement contact email image','kind':'other'}]
    raw={'raw_payload':{'documents':[{'source_url':url,'local_path':str(f),'sha256':hashlib.sha256(f.read_bytes()).hexdigest(),'download_status':'downloaded'}]}}
    con=sqlite3.connect(':memory:');con.execute('CREATE TABLE leads(record_id TEXT, raw_json TEXT)');con.execute('INSERT INTO leads VALUES (?,?)',(record['record_id'],json.dumps(raw)))
    db=SimpleNamespace(db=con,get=lambda rid:record)
    assert verified_local_documents(db,record['record_id'],tmp_path)=={url:f}
    tools=TenderTools(record,document_files={url:f},document_root=tmp_path)
    result=tools.search_official_contact()
    assert result.facts['image_ids_for_vision'] and not result.facts['confirmed_email_present']
    assert tools._image_sources[result.facts['image_ids_for_vision'][0]]['source_url']==url
    tools.close()
    f.write_bytes(b'modified')
    assert verified_local_documents(db,record['record_id'],tmp_path)=={}
    con.close()
