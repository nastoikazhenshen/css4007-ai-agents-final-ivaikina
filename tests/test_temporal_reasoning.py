from agent.temporal_reasoning import deterministic,summarize,validate_events,passages,original_documents

def doc(text):
    return {'url':'https://example.org/notice','source_sha256':'a'*64,'pages_total':1,'pages':[{'page':0,'complete':True,'method':'original_description','text':text}]}

def test_validity_not_submission():
    rows=deterministic([doc('Validez de la oferta: 90 días corridos.')])
    assert summarize(rows)['candidate'] is None
    assert any(x['date_type']=='validity' and x['calendar_days']==90 for x in rows)

def test_relative_calendar_days():
    text='Publication: 2 November 2026. Submit bids within 30 calendar days after publication.'
    result=summarize(deterministic([doc(text)]),today='2026-11-03')
    assert result['candidate']['deadline_date_proposed']=='2026-12-02'
    assert result['candidate']['calculated']

def test_physical_documents_not_bid():
    result=summarize(deterministic([doc('Recepción de documentos físicos: 30/12/2026 12:00. Apertura: 30/12/2026 12:00.')]),today='2026-12-16')
    assert result['candidate'] is None
    assert result['next_event']['deadline_date_proposed']=='2026-12-30'

def test_ai_cannot_turn_validity_into_submission():
    q='Validez de la oferta: 90 días corridos.'
    rows,rejected=validate_events({'events':[{'passage_id':'t1','quote':q,'kind':'submission','date':'2027-01-31','time':None,'calendar_days':90,'anchor_date':'2026-11-02'}]},passages([doc(q)]))
    assert not rows and rejected==1

def test_original_description_not_translation():
    docs=original_documents({'description':'original','official_url':'https://example.org/notice','presentation_ru':{'description_ru':'translation'}},{})
    assert docs[0]['pages'][0]['text']=='original'
