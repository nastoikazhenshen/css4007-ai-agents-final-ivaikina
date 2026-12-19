"""Synthetic documents; no live sources, macros or model calls."""
import hashlib,zipfile,io
from pathlib import Path
import pytest
from agent.document_workbench import prepare_document,bundle_original,translate_bundle,store_tender_binding
from collectors.common.document_formats import document_kind,extract_other

def test_docx_extract_and_original_binding(tmp_path):
    source=tmp_path/'fixture.docx'
    with zipfile.ZipFile(source,'w') as z:
        z.writestr('word/document.xml','<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body><w:p><w:r><w:t>Transmission line 220 kV</w:t></w:r></w:p></w:body></w:document>')
    result,bundle=prepare_document(source,tmp_path/'bundles')
    assert result['source_format']=='docx' and result['extraction_complete']
    assert '220 kV' in result['pages'][0]['text'] and 'DOCX' in result['pages'][0]['locator']
    assert bundle_original(bundle).read_bytes()==source.read_bytes()
    store_tender_binding(bundle,'tender_'+'a'*24,'https://example.org/fixture.docx')
    assert (bundle/'source_refs.json').is_file()
    class Translator:
        model='test-model'
        def translate(self,text,target):return 'Translation '+text,{}
    out=translate_bundle(bundle,Translator(),target='en')
    assert out['pages'][0]['locator']==result['pages'][0]['locator']

def test_xlsx_cells_extracted_without_formula_execution(tmp_path):
    from openpyxl import Workbook
    source=tmp_path/'sheet.xlsx';book=Workbook()
    book.active['A1']='220 kV';book.active['A2']='=1+1';book.save(source);book.close()
    result,_=prepare_document(source,tmp_path/'bundles')
    assert '220 kV' in result['pages'][0]['text']
    assert 'not evaluated' in result['pages'][0]['text']

def test_html_does_not_execute_or_render_original(tmp_path):
    path=tmp_path/'notice.html'
    path.write_text('<html><body><p>Original 220 kV line</p><script>fake malicious text</script></body></html>')
    result,bundle=prepare_document(path,tmp_path/'bundles')
    assert 'Original 220 kV line' in result['pages'][0]['text']
    assert 'malicious' not in result['pages'][0]['text']
    assert bundle_original(bundle).suffix=='.html'

def test_legacy_doc_failure_is_explicit_when_converter_missing(tmp_path,monkeypatch):
    path=tmp_path/'legacy.doc';path.write_bytes(b'\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1'+b'fake')
    monkeypatch.setattr('collectors.common.document_formats.shutil.which',lambda name:None)
    out,_=prepare_document(path,tmp_path/'bundles')
    assert not out['extraction_complete']
    assert any(i['reason']=='antiword_not_installed' for i in out['issues'])

def test_unsupported_file_is_rejected(tmp_path):
    path=tmp_path/'fixture.exe';path.write_bytes(b'MZfake')
    with pytest.raises(ValueError,match='unsupported_document_format'):
        prepare_document(path,tmp_path/'bundles')

def test_nonpdf_original_hash_tampering_rejected(tmp_path):
    path=tmp_path/'notice.html';path.write_text('<html><p>Original notice</p></html>')
    _,bundle=prepare_document(path,tmp_path/'bundles')
    bundle_original(bundle).write_text('tampered')
    with pytest.raises(ValueError,match='source_hash_mismatch'):
        bundle_original(bundle)

def test_image_ocr_uses_local_path_only(tmp_path,monkeypatch):
    from PIL import Image
    path=tmp_path/'notice.png';Image.new('RGB',(20,20),'white').save(path)
    monkeypatch.setattr('agent.document_workbench._ocr',lambda *a:('Original 220 kV',None))
    out,_=prepare_document(path,tmp_path/'bundles')
    assert out['source_format']=='png' and out['pages'][0]['method']=='ocr'
    assert out['pages'][0]['text']=='Original 220 kV' and out['pages'][0]['needs_review']
