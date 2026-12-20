"""Offline regressions for safe PDF OCR, local previews and bounded translations.

No real API calls, no keys, no external documents or filesystem paths.
"""
import hashlib
import json
from pathlib import Path

import fitz
import pytest

from agent import document_workbench as w
from agent.document_workbench import (
    OpenAIPageTranslator, prepare_pdf, split_text, translate_bundle
)
from scripts.document_workbench import bundle_for


class FakeTranslator:
    model="fixture-model"
    def __init__(self):
        self.calls=[]
    def translate(self,text,target):
        self.calls.append((text,target))
        return "ПЕРЕВОД "+text,{"model":self.model,"estimated_usd":0.0}


def pdf_file(path,lines,*,blank_second=False):
    with fitz.open() as pdf:
        for i,line in enumerate(lines):
            p=pdf.new_page()
            if line:
                p.insert_text((50,70),line,fontsize=11)
        pdf.save(path)
    return path


def test_native_pdf_text_extraction_is_private_and_hash_bound(tmp_path):
    src=pdf_file(tmp_path/"input.pdf",["Line power tender 69 kV 12 steel towers"])
    original=src.read_bytes()
    result,bundle=prepare_pdf(src,tmp_path/"out")
    assert result["source_sha256"]==hashlib.sha256(original).hexdigest()
    assert result["extraction_complete"]
    assert result["pages"][0]["method"]=="embedded_text"
    assert "69 kV" in result["pages"][0]["text"]
    assert (bundle/"original.pdf").read_bytes()==original
    assert (bundle/"extracted.json").is_file()
    assert (bundle/"ocr_preview.html").is_file()
    assert "Original PDF" in (bundle/"ocr_preview.html").read_text()
    # A repeated preparation must not perform OCR or rewrite an original.
    again,_=prepare_pdf(src,tmp_path/"out")
    assert again==result
    assert src.read_bytes()==original


def test_missing_ocr_language_is_reported_even_when_tesseract_returns_fallback_text(monkeypatch):
    from types import SimpleNamespace

    monkeypatch.setattr(w.shutil,'which',lambda _: '/usr/bin/tesseract')
    monkeypatch.setattr(w.subprocess,'run',lambda *args,**kwargs: SimpleNamespace(
        returncode=0,stdout=b'Partial text from the English model',
        stderr=b"Failed loading language 'ind'"))
    assert w._ocr(SimpleNamespace(tobytes=lambda _:b'PNG'),'ind+eng',10)==(
        'Partial text from the English model','ocr_language_unavailable')


def test_ocr_fills_textless_page_without_modifying_pdf(monkeypatch,tmp_path):
    src=pdf_file(tmp_path/"scan.pdf",[""])
    calls=[]
    def fake_ocr(pix,langs,timeout):
        calls.append((langs,timeout,pix.width,pix.height))
        return "Official procurement 69 kV deadline 22 December 2026",None
    monkeypatch.setattr(w,"_ocr",fake_ocr)
    result,bundle=prepare_pdf(src,tmp_path/"private",ocr_langs="por+eng")
    assert result["extraction_complete"]
    assert result["pages"][0]["method"]=="ocr"
    assert result["pages"][0]["needs_review"]
    assert calls and calls[0][0]=="por+eng"
    assert bundle.joinpath("original.pdf").read_bytes()==src.read_bytes()


def test_ocr_reads_scanned_body_below_embedded_heading_in_pdf_and_zip(monkeypatch, tmp_path):
    from zipfile import ZipFile

    heading = 'Licitacion publica para la red electrica'
    body = 'Consultas: procurement@example.test. Potencia: 220 kV.'
    src = tmp_path / 'bases.pdf'
    with fitz.open() as raster:
        scanned = raster.new_page(width=450, height=650)
        scanned.insert_text((25, 100), body)
        image = scanned.get_pixmap()
        with fitz.open() as pdf:
            page = pdf.new_page(width=500, height=720)
            page.insert_text((25, 30), heading)
            page.insert_image(fitz.Rect(20, 50, 470, 700), pixmap=image)
            pdf.save(src)
    archive = tmp_path / 'bases.zip'
    with ZipFile(archive, 'w') as zipfile:
        zipfile.write(src, 'Bases integradas.pdf')

    monkeypatch.setattr(w, '_ocr', lambda *_: (f'{heading}\n{body}', None))
    for path in (src, archive):
        result, bundle = w.prepare_document(path, tmp_path / 'work', ocr_langs='spa+eng')
        page = result['pages'][0]
        assert result['extraction_complete'] and page['method'] == 'ocr'
        assert page['text'].count(heading) == 1 and body in page['text']
        assert translate_bundle(bundle, FakeTranslator())['status'] == 'completed_unverified'


def test_contact_is_recovered_from_an_independent_ocr_read(monkeypatch, tmp_path):
    source = pdf_file(tmp_path/'scan.pdf', [''])
    correct = 'Consultas: licitaciones@example.test'
    engines = []

    def recognize(_, langs, timeout):
        engines.append(langs)
        return (correct if langs == 'eng' else 'Consultas: licitacionesWexample.test'), None

    monkeypatch.setattr(w, '_ocr', recognize)
    extracted, _ = prepare_pdf(source, tmp_path/'work', ocr_langs='spa+eng')
    assert extracted['pages'][0]['text'] == correct
    assert engines == ['spa+eng', 'eng']


def test_ocr_missing_is_partial_and_never_promoted(monkeypatch,tmp_path):
    src=pdf_file(tmp_path/"empty.pdf",[""])
    monkeypatch.setattr(w.shutil,"which",lambda _:None)
    report,bundle=prepare_pdf(src,tmp_path/"private")
    assert not report["extraction_complete"]
    assert report["issues"][0]["reason"]=="tesseract_not_installed"
    fake=FakeTranslator()
    result=translate_bundle(bundle,fake)
    assert result["status"]=="partial_unverified"
    assert fake.calls==[]
    assert result["pages"][0]["status"]=="incomplete_extraction"


def test_truncated_extraction_translates_available_text_as_partial(tmp_path):
    src=pdf_file(tmp_path/"input.pdf",["\n".join("Long engineering tender description 69 kV "+("X"*20) for _ in range(8))])
    report,bundle=prepare_pdf(src,tmp_path/"out",max_page_chars=100)
    assert not report["extraction_complete"]
    assert report["issues"][0]["reason"]=="page_text_budget"
    model=FakeTranslator()
    res=translate_bundle(bundle,model)
    assert res["status"]=="partial_unverified"
    assert model.calls
    assert res["pages"][0]["status"]=="partial_extraction"


def test_page_budget_not_full_claim(tmp_path):
    src=pdf_file(tmp_path/"two.pdf",["Test procurement page one 69 kV overhead line",
                                      "Test procurement page two 150 kV overhead line"])
    report,bundle=prepare_pdf(src,tmp_path/"out",max_pages=1)
    assert report["pages_processed"]==1 and report["pages_total"]==2
    assert not report["extraction_complete"]
    assert report["issues"][0]["reason"]=="page_budget"
    result=translate_bundle(bundle,FakeTranslator())
    assert result["status"]=="partial_unverified"


def test_resume_reuses_paid_chunks_and_preserves_full_text(tmp_path):
    raw="Procurement 69 kV 12 towers contact bidder@example.com.\n"*42
    src=pdf_file(tmp_path/"multi.pdf",[raw])
    report,bundle=prepare_pdf(src,tmp_path/"out",max_page_chars=6000)
    translator=FakeTranslator()
    first=translate_bundle(bundle,translator,max_chunks=1,chunk_chars=500)
    assert first["status"]=="partial_unverified"
    assert first["api_calls_this_run"]==1
    second=translate_bundle(bundle,translator,max_chunks=50,chunk_chars=500)
    assert second["status"]=="completed_unverified"
    assert second["cached_chunks_used"]>=1
    calls=len(translator.calls)
    third=translate_bundle(bundle,translator,max_chunks=50,chunk_chars=500)
    assert third["api_calls_this_run"]==0
    assert len(translator.calls)==calls
    assert third["machine_translation_unverified"]
    assert third["source_of_official_facts"]=="original_only"
    assert third["pages"][0]["translation"].count("ПЕРЕВОД ")>1
    assert (bundle/"translated_ru.json").is_file()
    assert "original.pdf" in (bundle/"translated_ru.html").read_text()


def test_escaped_untrusted_source_content_in_local_html(monkeypatch,tmp_path):
    src=pdf_file(tmp_path/"safe.pdf",["Official tender 220 kV <script>alert(1)</script>"])
    report,bundle=prepare_pdf(src,tmp_path/"work")
    model=FakeTranslator()
    result=translate_bundle(bundle,model)
    html=(bundle/"translated_ru.html").read_text(encoding="utf-8")
    assert result["status"]=="completed_unverified"
    assert "<script>alert(1)</script>" not in html
    assert "&lt;script&gt;" in html
    assert "Not an official document" in html
    assert "<iframe" in html


def test_source_changed_uses_new_bundle_not_existing_translation(tmp_path):
    src=pdf_file(tmp_path/"same.pdf",["Project 69 kV 12 towers 2027"])
    old,bundle1=prepare_pdf(src,tmp_path/"work")
    translate_bundle(bundle1,FakeTranslator())
    src=pdf_file(tmp_path/"different.pdf",["Project 150 kV 40 towers 2027"])
    new,bundle2=prepare_pdf(src,tmp_path/"work")
    assert old["source_sha256"]!=new["source_sha256"]
    assert bundle1!=bundle2
    assert not (bundle2/"translated_ru.json").exists()


def test_paid_authorization_and_path_security(tmp_path):
    with pytest.raises(ValueError,match="explicit_paid_authorization_required"):
        OpenAIPageTranslator(tmp_path/"budget.sqlite3")
    assert not (tmp_path/"budget.sqlite3").exists()
    with pytest.raises(ValueError,match="document_must_be_sha256"):
        bundle_for(tmp_path,"../outside")
    with pytest.raises(ValueError,match="invalid_ocr_languages"):
        src=pdf_file(tmp_path/"valid.pdf",["Actual procurement bid 69 kV"])
        prepare_pdf(src,tmp_path/"out",ocr_langs="por;curl")
    with pytest.raises(ValueError,match="source_is_not_pdf"):
        doc=tmp_path/"fake.pdf";doc.write_text("not a PDF")
        prepare_pdf(doc,tmp_path/"out")
    with pytest.raises(ValueError,match="invalid_translation_options"):
        translate_bundle(tmp_path,FakeTranslator(),target="ex")


def test_chunking_never_discards_source_characters():
    s=("Linha de transmissão 69 kV. "*140)+"\nContact bidder@example.com"
    for chunk_size in (300,700,1800):
        chunks=split_text(s,chunk_size)
        assert "".join(chunks)==s
        assert all(0<len(c)<=chunk_size for c in chunks)


def test_existing_indonesia_pdf_fixture_is_unchanged_by_prepare(tmp_path):
    repo=Path(__file__).resolve().parents[1]
    fixture=repo/"collectors/indonesia/fixtures/documents/f08e3e8baec80457a8028b042bd7301b013e77d0303417d95697a9a75550ff12.pdf"
    if not fixture.is_file():
        pytest.skip("source fixture not available")
    digest=hashlib.sha256(fixture.read_bytes()).hexdigest()
    result,bundle=prepare_pdf(fixture,tmp_path/"work",max_pages=2)
    assert result["source_sha256"]==digest
    assert (bundle/"original.pdf").read_bytes()==fixture.read_bytes()
    assert result["pages_total"]>=1
    # OCR failure is explicitly represented; cannot claim completion silently.
    assert result["extraction_complete"] or result["issues"]


def test_provider_failure_persists_partial_preview_and_resumes_without_recharging(tmp_path):
    raw="Engineering procurement 69 kV 12 towers.\n"*40
    src=pdf_file(tmp_path/"partial.pdf",[raw])
    _,bundle=prepare_pdf(src,tmp_path/"work")
    class FailSecond(FakeTranslator):
        def translate(self,text,target):
            if len(self.calls)>=1:
                raise RuntimeError("simulated_API_outage_no_secrets")
            return super().translate(text,target)
    failing=FailSecond()
    first=translate_bundle(bundle,failing,chunk_chars=500,max_chunks=50)
    assert first["status"]=="partial_unverified"
    assert first["interrupted_by_error"]=="RuntimeError"
    assert first["pages"][0]["status"]=="partial_translation"
    assert (bundle/"translated_ru.html").is_file()
    recovered=FakeTranslator()
    final=translate_bundle(bundle,recovered,chunk_chars=500,max_chunks=50)
    assert final["status"]=="completed_unverified"
    assert final["cached_chunks_used"]>=1
    assert len(recovered.calls)>=1


def test_verified_local_tender_binding_is_deduped_and_not_official_amendment_proof(tmp_path):
    from agent.document_workbench import store_tender_binding,read_json
    src=pdf_file(tmp_path/"linked.pdf",["Example transmission line tender 69 kV"])
    _,bundle=prepare_pdf(src,tmp_path/"work")
    record="tender_"+"a"*24
    url="https://pncp.gov.br/api/consulta/v1/orgaos/123/compras/2026/1"
    a=store_tender_binding(bundle,record,url)
    b=store_tender_binding(bundle,record,url)
    result=read_json(bundle/"source_refs.json")
    assert a==b
    assert len(result["links"])==1
    assert not result["links"][0]["current_amendments_verified"]
    assert not result["links"][0]["translation_is_evidence"]
    with pytest.raises(ValueError):
        store_tender_binding(bundle,"../../../etc/passwd",url)
    with pytest.raises(ValueError):
        store_tender_binding(bundle,record,"http://example.com/unsafe")


def test_long_pdf_translation_resumes_existing_pages_across_providers(tmp_path):
    src=pdf_file(tmp_path/"multi-page.pdf",[
        "La entidad publicara las especificaciones tecnicas para la linea electrica de alta tension.",
        "Las ofertas se presentan en el portal de adquisiciones antes del cierre del procedimiento.",
    ])
    extracted,bundle=prepare_pdf(src,tmp_path/"work",max_pages=1)
    first=FakeTranslator()
    first.model='free-example'
    assert translate_bundle(bundle,first)['status']=='partial_unverified'
    assert len(first.calls)==1
    extended=w.extend_pdf_for_translation(bundle,extracted)
    assert extended['extraction_complete'] and extended['pages_processed']==2
    preview=w.stored_translation(bundle,'ru',extended)
    assert [p['status'] for p in preview['pages']]==['translated','not_translated']
    second=FakeTranslator()
    second.model='paid-example'
    result=translate_bundle(bundle,second)
    assert result['status']=='completed_unverified'
    assert result['cached_chunks_used']==1 and len(second.calls)==1
    saved=w.read_json(bundle/'translations'/'ru'/'paid-example'/'00001_0000.json')
    assert saved['provider']['model']=='free-example'
    assert second.calls[0][0]==extended['pages'][1]['text']


def test_verbatim_spanish_is_not_saved_as_english(tmp_path):
    text="La entidad contratante publica el procedimiento de contratación pública con las condiciones y los documentos requeridos."
    src=pdf_file(tmp_path/"spanish.pdf",[text])
    _,bundle=prepare_pdf(src,tmp_path/"work")

    class CopiesText(FakeTranslator):
        def translate(self,text,target):
            return text,{}

    result=translate_bundle(bundle,CopiesText(),target='en')
    assert result['interrupted_by_error']=='wrong_translation_language'
    assert result['pages'][0]['translation'] is None


def test_ocr_local_preview_escapes_untrusted_pdf_text(tmp_path):
    src=pdf_file(tmp_path/"attack.pdf",["Procurement for 69 kV lines <script>alert(7)</script>"])
    _,bundle=prepare_pdf(src,tmp_path/"work")
    document=(bundle/"ocr_preview.html").read_text(encoding="utf-8")
    assert "<script>alert(7)</script>" not in document
    assert "&lt;script&gt;" in document
    assert "original.pdf" in document

def test_progress_distinguishes_real_ocr_from_embedded_and_cached(tmp_path,monkeypatch):
    src=pdf_file(tmp_path/"mixed.pdf",["Line power tender 69 kV 12 steel towers",""])
    events=[]
    monkeypatch.setattr(w,"_ocr",lambda *args:("Official scanned procurement 69 kV",None))
    result,_=prepare_pdf(src,tmp_path/"out",progress=lambda *event:events.append(event))
    assert result["extraction_complete"]
    assert events==[("extracting",1,2),("extracting",2,2),("ocr",2,2)]
    events.clear()
    prepare_pdf(src,tmp_path/"out",progress=lambda *event:events.append(event))
    assert events==[("cached",2,2)]
