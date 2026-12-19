"""Six document-language routes and fail-closed translation QA without token cost.

Synthetic translations here never serve as real evidence for any tender.
"""
from __future__ import annotations
import hashlib
import json

import pytest
from agent.document_workbench import VERSION, translate_bundle

TEXTS = {
    "por": "Construção da linha aérea 220 kV. Enviar para obras@example.org.",
    "spa": "Construcción de línea eléctrica 220 kV. Correo obras@example.org.",
    "tur": "220 kV enerji iletim hattı inşaatı. E-posta obras@example.org.",
    "tha": "ก่อสร้างสายส่งไฟฟ้า 220 kV ติดต่อ obras@example.org.",
    "ind": "Pembangunan saluran udara 220 kV. Email obras@example.org.",
    "eng": "Construction of overhead line 220 kV. Email obras@example.org.",
}

class LocalTranslator:
    model = "test-model"
    def __init__(self, preserve=True):
        self.preserve = preserve
    def translate(self, text, target):
        assert target == "ru"
        return ("Перевод: " + text if self.preserve else "Текст без технических данных"), {"mock": True}

def bundle_for(tmp_path, language):
    source = b"%PDF-1.7\nlanguage smoke only\n"
    digest = hashlib.sha256(source).hexdigest()
    bundle = tmp_path / digest
    bundle.mkdir()
    (bundle / "original.pdf").write_bytes(source)
    (bundle / "extracted.json").write_text(json.dumps({
        "version": VERSION, "source_sha256": digest, "source_format": "pdf",
        "extraction_complete": True, "pages_total": 1, "ocr_langs": language + "+eng",
        "pages": [{"page": 1, "text": TEXTS[language], "method": "embedded_text",
                   "complete": True, "needs_review": False}], "issues": []
    }, ensure_ascii=False), encoding="utf-8")
    return bundle

@pytest.mark.parametrize("language", sorted(TEXTS))
def test_translation_cache_for_document_languages(tmp_path, language):
    bundle = bundle_for(tmp_path, language)
    result = translate_bundle(bundle, LocalTranslator(), target="ru", max_chunks=2)
    assert result["status"] == "completed_unverified"
    assert result["source_of_official_facts"] == "original_only"
    assert result["machine_translation_unverified"] is True
    assert result["quality_warnings"] == []
    assert "220 kV" in result["pages"][0]["translation"]
    again = translate_bundle(bundle, LocalTranslator(), target="ru", max_chunks=2)
    assert again["api_calls_this_run"] == 0
    assert again["cached_chunks_used"] == 1

def test_missing_voltage_and_email_trigger_warning(tmp_path):
    bundle = bundle_for(tmp_path, "por")
    result = translate_bundle(bundle, LocalTranslator(preserve=False), target="ru", max_chunks=2)
    reasons = {w["reason"] for w in result["quality_warnings"]}
    assert {"numbers_need_review", "emails_need_review"} <= reasons
    assert result["machine_translation_unverified"] is True


def test_english_and_russian_have_independent_resumable_cache(tmp_path):
    bundle=bundle_for(tmp_path,'por')
    class Bilingual:
        model='test-bilingual'
        def translate(self,text,target):
            return (('Translation ' if target=='en' else 'Перевод ')+text,{'mock':True})
    tr=Bilingual()
    for target in ('en','ru'):
        result=translate_bundle(bundle,tr,target=target,max_chunks=2)
        assert result['api_calls_this_run']==1
        assert translate_bundle(bundle,tr,target=target,max_chunks=2)['api_calls_this_run']==0
    assert (bundle/'translated_en.json').is_file() and (bundle/'translated_ru.json').is_file()


def test_confident_english_page_reuses_original_without_model(tmp_path):
    bundle=bundle_for(tmp_path,'eng')
    value=json.loads((bundle/'extracted.json').read_text())
    text='The transmission line construction project requires detailed technical specifications. The procurement authority invites eligible suppliers to submit their tender documents before the stated submission deadline. All original evidence must remain unchanged.'
    value['pages'][0]['text']=text
    (bundle/'extracted.json').write_text(json.dumps(value))
    class NoCall:
        model='test-identity'
        def translate(self,*args):
            raise AssertionError('same language should not call provider')
    result=translate_bundle(bundle,NoCall(),target='en')
    assert result['api_calls_this_run']==0
    assert result['pages'][0]['translation']==text
