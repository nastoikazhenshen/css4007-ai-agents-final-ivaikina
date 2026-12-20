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

def test_thai_ocr_range_selects_the_end_with_original_evidence():
    text = 'กำหนดยื่นข้อเสนอ ตั้งแต่ ๑๕ ธ.ค. ๖๙ ถึง ๑๘ ธ.ค. ๖๙ ๑๖:๓๐ ICT\nเปิดซอง ๑๙ ธ.ค. ๖๙ ๑๐:๐๐'
    schedule = summarize(deterministic([doc(text)]))
    assert schedule['candidate']['deadline_date_proposed'] == '2026-12-18'
    assert schedule['candidate']['deadline_time_proposed'] == '16:30'
    assert '๑๘ ธ.ค. ๖๙' in schedule['candidate']['original_excerpt']
    assert any(row['date_type'] == 'opening' for row in schedule['observations'])


def test_brazilian_bid_range_never_uses_opening_date():
    text = 'Recebimento das propostas de 10/12/2026 até 21 de dezembro de 2026 às 17h30 BRT. Abertura: 22/12/2026.'
    candidate = summarize(deterministic([doc(text)]))['candidate']
    assert candidate['deadline_date_proposed'] == '2026-12-21'
    assert candidate['deadline_time_proposed'] == '17:30'


def test_relative_deadline_requires_unique_dated_publication():
    text = 'Published: 2 November 2026. Submit bids within 90 days after announcement.\nBid validity: 30 calendar days.'
    assert summarize(deterministic([doc(text)]))['candidate']['deadline_date_proposed'] == '2027-01-31'
    assert summarize(deterministic([doc('Submit bids within 90 days after announcement.')]))['candidate'] is None

def test_yearless_ocr_deadline_needs_a_dated_publication_from_the_same_document():
    deadline = 'Приём заявок до 29 июня.'
    first = doc('Дата публикации: 13 июня 2026.')
    first['pages'].append({'page':2,'complete':True,'method':'ocr','text':deadline})
    candidate = summarize(deterministic([first]))['candidate']
    assert candidate['deadline_date_proposed'] == '2026-06-29'
    assert candidate['original_excerpt'] == 'Приём заявок до 29 июня'
    assert candidate['year_inferred']
    assert summarize(deterministic([doc(deadline)]))['candidate'] is None


def test_sidof_combined_submission_event_keeps_separate_economic_opening():
    text = ('Presentación de Ofertas y Apertura de Ofertas Técnicas: 27 de enero de 2027 10:00 horas. '
            'Apertura de Ofertas Económicas: 11 de febrero de 2027 13:00 horas.')
    result = summarize(deterministic([doc(text)]))
    assert result['candidate']['deadline_date_proposed'] == '2027-01-27'
    assert result['candidate']['deadline_time_proposed'] == '10:00'
    assert any(row['date_type'] == 'opening' and row['deadline_date_proposed'] == '2027-02-11'
               for row in result['observations'])


def test_thai_submission_is_distinct_from_notice_date_even_on_partial_page():
    text = ("ผู้ยื่นข้อเสนอต้องเสนอราคาทางระบบจัดซื้อจัดจ้างภาครัฐด้วยอิเล็กทรอนิกส์ในวันที่\n"
            "๘ มกราคม ๒๕๗๐ ระหว่างเวลา ๐๙.๐๐ น. ถึง ๑๒.๐๐ น. ซึ่งสามารถจัดเตรียมเอกสารข้อเสนอได้ตั้งแต่วันที่"
            "ประกาศจนถึงวันเสนอราคา\n"
            "๓. ผู้สนใจสามารถดูรายละเอียดและดาวน์โหลดเอกสารประกวดราคาอิเล็กทรอนิกส์ เลขที่\n"
            "จร.๕6/๒๕๖๗ ลงวันที่ ๓ ธันวาคม ๒๕๖๙")
    original = doc(text)
    original["pages"][0]["complete"] = False
    result = summarize(deterministic([original]))
    assert not result["conflicting"]
    assert result["candidate"]["deadline_date_proposed"] == "2027-01-08"
    assert result["candidate"]["deadline_time_proposed"] == "12:00"
    assert not result["candidate"]["current_status_verified"]
    assert any(e["date_type"] == "publication" and e["deadline_date_proposed"] == "2026-12-03"
               for e in result["observations"])
