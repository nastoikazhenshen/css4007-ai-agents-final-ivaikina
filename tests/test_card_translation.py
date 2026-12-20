"""Regression coverage for description, evidence and language cache independence."""

import json

import pytest

from agent.card_translation import display_cache, fill_display_translations, translate_items
from agent.openrouter_client import Completion
from integration.sales_priority import scope_match


PERU_NOTICE = (
    'CREACION DEL SERVICIO DE SUMINISTRO ELECTRICO DOMICILIARIO EN ZONAS URBANAS EN '
    'ASENTAMIENTO HUMANO SAN PEDRO DE LA TORTUGA, DISTRITO DE VICE DE LA PROVINCIA DE '
    'SECHURA DEL DEPARTAMENTO DE PIURA¿, CON CUI N° 2707435; DENOMINADO: '
    '¿SISTEMA DE DISTRIBUCION PRIMARIA, SISTEMA DE DISTRIBUCION SECUNDARIA Y CREACION DEL SERVICIO'
)


def test_peruvian_notice_and_document_labels_have_bilingual_local_fallback():
    row={'title_original':PERU_NOTICE,'description':PERU_NOTICE}
    quotes=['• Tensión Nominal : 10 kV','• Conductor : Conductor AAAC de 50 mm².','• Frecuencia : 60Hz']
    presentation={'technical_analysis':{'findings':[{'category':'technical','quote':quote,'page':31} for quote in quotes]}}
    result=display_cache(row,presentation)
    assert scope_match(PERU_NOTICE)['level']=='adjacent'
    assert scope_match('Procurement information',PERU_NOTICE)['level']=='adjacent'
    assert result['notice']['en']['description'].endswith('The project includes primary and secondary distribution systems.')
    assert '2707435' in result['notice']['ru']['description']
    assert [result['snippets'][quote]['en'] for quote in quotes]==[
        'Nominal voltage: 10 kV','AAAC conductor, 50 mm²','Frequency: 60 Hz']
    assert [result['snippets'][quote]['ru'] for quote in quotes]==[
        'Номинальное напряжение: 10 кВ','Провод AAAC, 50 мм²','Частота: 60 Гц']
    assert all(f['quote']==quote and f['page']==31 for f,quote in zip(presentation['technical_analysis']['findings'],quotes))


def test_description_provider_failure_does_not_stop_translation_of_other_items():
    quote='Instalación de red primaria aérea.'
    row={'title_original':'Instalación de red primaria','description':'Descripción del proyecto'}
    presentation={'technical_analysis':{'findings':[{'category':'technical','quote':quote}]}}
    cache=display_cache(row,presentation)

    def translate(target,items):
        if target=='en' and 'quote_0' in items:
            return {'quote_0':'Installation of an overhead primary distribution network.'}
        return {}

    fill_display_translations(row,presentation,cache,translate)
    assert cache['snippets'][quote]['en'].startswith('Installation')
    assert cache['notice']['en']=={}
    changed=display_cache({**row,'description':'Nueva descripción'},{**presentation,'display_translations':cache})
    assert changed['notice_hash']!=cache['notice_hash']
    assert changed['snippets']==cache['snippets']


def test_batch_rejects_copied_spanish_and_changed_quantity_without_losing_other_values():
    class Provider:
        def complete(self,model,messages,**kwargs):
            return Completion(model,{'content':'{"title":"Creación de la red primaria", "quote_0":"Rated voltage 110 kV", "quote_1":"Installation of poles"}'},'stop',{},0,0,'offline')

    values=translate_items(Provider(),'offline','en',{'title':'Creación de la red primaria',
                            'quote_0':'Tensión nominal 10 kV','quote_1':'Instalación de postes'})
    assert values=={'quote_1':'Installation of poles'}


@pytest.mark.parametrize('country,quote',[
    ('ID','Pemasangan isolator untuk jaringan listrik dengan tegangan 115 kV.'),
    ('TH','ติดตั้งฉนวนสำหรับสายส่งไฟฟ้าขนาด 115 กิโลโวลต์'),
    ('TR','115 kV havai elektrik hattı için izolatör montajı.'),
    ('US','Installation of insulators for a 115 kV overhead transmission line.'),
    ('MX','Instalación de aisladores para una línea aérea de transmisión de 115 kV.'),
    ('BR','Instalação de isoladores para uma linha aérea de transmissão de 115 kV.'),
    ('AR','Montaje de aisladores en una línea aérea de transmisión de 115 kV.'),
    ('PE','Instalación de aisladores en una línea de transmisión aérea de 115 kV.'),
])
def test_excerpt_translation_uses_selected_language_for_any_source_country(country,quote):
    english='Installation of insulators for a 115 kV overhead transmission line.'
    russian='Монтаж изоляторов для воздушной линии электропередачи напряжением 115 кВ.'

    class Provider:
        def complete(self,model,messages,**kwargs):
            source=json.loads(messages[1]['content'])
            assert source=={'quote_0':quote}
            translated=russian if 'Russian' in messages[0]['content'] else english
            return Completion(model,{'content':json.dumps({'quote_0':translated})},'stop',{},0,0,'offline')

    row={'country':country}
    presentation={'technical_analysis':{'findings':[{'quote':quote,'category':'technical','page':18}]}}
    cache=display_cache(row,presentation)
    fill_display_translations(row,presentation,cache,lambda target,source:translate_items(Provider(),'offline',target,source))
    assert cache['snippets'][quote]=={'en':english,'ru':russian}
    assert presentation['technical_analysis']['findings'][0]['quote']==quote


def test_previous_unvalidated_snippet_cache_is_refreshed():
    quote='mantenimiento de subestaciones de potencia'
    presentation={'technical_analysis':{'findings':[{'category':'technical','quote':quote}]},
                  'display_translations':{'snippets':{quote:{'en':'Mantenimiento de subestaciones de potencia.'}}}}
    assert display_cache({},presentation)['snippets'][quote]=={
        'en':'Maintenance of power substations','ru':'Техническое обслуживание силовых подстанций'}


def test_uploaded_peru_spec_saves_display_translations_without_provider(tmp_path,monkeypatch):
    import json
    from pathlib import Path
    from types import SimpleNamespace

    import fitz
    from fastapi.testclient import TestClient

    from agent.manual_documents import stage_upload
    from integration.unified_registry import UnifiedRegistry
    from scripts.local_operator import prepare_upload
    from webapp import api

    monkeypatch.delenv('OPENROUTER_API_KEY',raising=False)
    monkeypatch.delenv('OPENAI_API_KEY',raising=False)
    db,workbench=tmp_path/'registry.sqlite3',tmp_path/'documents'
    monkeypatch.setattr(api,'DB_PATH',db)
    monkeypatch.setattr(api,'WORKBENCH',workbench)
    fixture=Path(__file__).resolve().parents[1]/'collectors/fixtures/runs/pe_oece.json'
    run=json.loads(fixture.read_text())
    run['tenders']=[{**run['tenders'][0],'title_original':PERU_NOTICE,'description_original':PERU_NOTICE}]
    with UnifiedRegistry(db) as registry:
        assert registry.ingest_run(run)['valid']==1
        record=registry.inventory()[0]
    quotes=['Tensión Nominal : 10 kV','Conductor : Conductor AAAC de 50 mm².','Frecuencia : 60Hz']
    with fitz.open() as file:
        page=file.new_page()
        for index,text in enumerate(quotes,1):
            page.insert_text((40,40+24*index),text)
        original=file.tobytes()
    rid=record['record_id']
    digest=stage_upload(workbench,rid,'specification.pdf',original)
    args=SimpleNamespace(record_id=rid,digest=digest,db=db,documents=workbench,out=tmp_path/'progress.json')
    prepare_upload(args,{'records':[]})
    result=TestClient(api.app).get(f'/api/v1/tenders/{rid}').json()['row']
    assert result['commercial_scope']=='adjacent'
    assert result['deadline_current_verified']==record['deadline_current_verified']
    saved=result['presentation_ru']
    assert '2707435' in saved['display_translations']['notice']['en']['description']
    assert {finding['quote'] for finding in saved['technical_analysis']['findings']}==set(quotes)
    assert all(saved['display_translations']['snippets'][quote].keys()=={'en','ru'} for quote in quotes)
