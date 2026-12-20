import sqlite3,json
import pytest
from agent.card_presentation import cache_rows,store,parse_presentation

def test_cache_revision_and_original_fields():
    db=sqlite3.connect(':memory:')
    db.execute('CREATE TABLE leads(record_id TEXT PRIMARY KEY,revision_hash TEXT)')
    db.execute("INSERT INTO leads VALUES('a','rev1')")
    row={'record_id':'a','record_type':'tender','title_original':'original','official_url':'https://example.org'}
    translated={'title_ru':'Перевод','summary_ru':'Резюме','description_ru':'Описание','relevance_ru':'Подходит'}
    store(db,row,'rev1',translated)
    cache_rows(db,[row])
    assert row['presentation_ru']==translated and row['title_original']=='original' and row['official_url']=='https://example.org'
    db.execute("UPDATE leads SET revision_hash='rev2'")
    row.pop('presentation_ru')
    cache_rows(db,[row])
    assert 'presentation_ru' not in row
    with pytest.raises(ValueError):store(db,row,'rev1',translated)

def test_reject_unstructured_or_non_russian_model_output():
    with pytest.raises(ValueError):parse_presentation('{"status":"active"}')
    with pytest.raises(ValueError):parse_presentation(json.dumps(dict(title_ru='wrong',description_ru='wrong',summary_ru='wrong',relevance_ru='wrong')))

def test_fenced_json_and_missing_description():
    data=dict(title_ru='Строительство линии',description_ru=None,summary_ru='Закупка линии',relevance_ru='Требуется проверка')
    assert parse_presentation('\x60\x60\x60json\n'+json.dumps(data)+'\n\x60\x60\x60')['description_ru']=='Не указано в доступных сведениях.'

def test_generation_requests_schema():
    from types import SimpleNamespace
    from agent.card_presentation import generate
    class Fake:
        def complete(self,model,messages,**kwargs):
            assert kwargs['response_schema']['required']==['title_ru','description_ru','summary_ru','relevance_ru']
            return SimpleNamespace(finish_reason='stop',message={'content':json.dumps(dict(title_ru='Линия',description_ru='Не указано',summary_ru='Закупка',relevance_ru='Неясно'))})
    assert generate(Fake(),'fake',{'title_original':'Linha'}, {},[])['title_ru']=='Линия'

def test_long_procurement_subject_is_not_rejected():
    title='Строительство и модернизация распределительных сетей. '*20
    assert len(title)>500
    result=parse_presentation(json.dumps(dict(title_ru=title,description_ru='Не указано',summary_ru='Закупка',relevance_ru='Требуется проверка')))
    assert result['title_ru']==title.strip()


def test_english_localization_cache_is_revision_bound_and_preserves_quotes():
    from types import SimpleNamespace
    from agent.card_presentation import localize_english
    base=dict(title_ru='Линия 220 кВ',description_ru='Закупка',summary_ru='Линия',relevance_ru='Проверка',
              technical_analysis={'analysis_version':3,'findings':[
                  {'value_ru':'220 кВ','quote':'Voltage 220 kV','page':1},
                  {'category':'contact','value_ru':'bids@example.org','quote':'Procurement contact: bids@example.org','page':3}]})
    class Fake:
        calls=0
        def complete(self,*args,**kwargs):
            self.calls+=1
            return SimpleNamespace(finish_reason='stop',message={'content':json.dumps(dict(title_en='220 kV line',description_en='Procurement',summary_en='Line',relevance_en='Review',technical_values=['220 kV','other@example.org']))})
    client=Fake()
    base['en']=localize_english(client,'fake',base)
    assert base['en']['technical_analysis']['findings'][0]['quote']=='Voltage 220 kV'
    assert base['en']['technical_analysis']['findings'][0]['value_en']=='220 kV'
    assert base['en']['technical_analysis']['findings'][1]['value_en']=='bids@example.org'
    assert localize_english(client,'fake',base)==base['en'] and client.calls==1
    base['technical_analysis']['findings'][0]['page']=5
    fresh=localize_english(client,'fake',base)
    assert client.calls==2 and fresh['technical_analysis']['findings'][0]['page']==5
    assert fresh['overview_hash']==base['en']['overview_hash']
