from agent.document_schedule import extract_schedule

def test_ocr_submission_not_registration_or_publication():
    doc={'url':'https://example.org/notice.pdf','source_sha256':'a'*64,'pages_total':2,'pages':[{'page':1,'complete':True,'method':'ocr','text':'Pendaftaran: 27 Juni 2025. Batas akhir pemasukan dokumen penawaran: 8 Juli 2025, 14:00 WIB.'},{'page':2,'complete':True,'method':'ocr','text':'Pengumuman: 26 Juni 2025.'}]}
    schedule=extract_schedule([doc])
    assert schedule['candidate']['deadline_date_proposed']=='2025-07-08'
    assert schedule['candidate']['deadline_time_proposed']=='14:00'
    assert schedule['candidate']['timezone_proposed']=='Asia/Jakarta'
    assert schedule['candidate']['page']==1
    assert not schedule['current_status_verified']
    assert {x['date_type'] for x in schedule['observations']}=={'submission','registration','publication'}

def test_conflicting_deadlines_not_selected():
    doc={'url':'https://example.org/notice.pdf','source_sha256':'a'*64,'pages_total':1,'pages':[{'page':1,'complete':True,'method':'embedded_text','text':'Bid deadline: 20 December 2026 12:00 UTC. Bid deadline: 23 December 2026 12:00 UTC.'}]}
    result=extract_schedule([doc])
    assert result['conflicting'] and result['candidate'] is None

def test_undated_notice_does_not_invent_deadline():
    doc={'url':'https://example.org/notice.pdf','source_sha256':'a'*64,'pages_total':1,'pages':[{'page':1,'complete':True,'method':'ocr','text':'Batam, 26 Juni 2025.'}]}
    assert extract_schedule([doc])['candidate'] is None
