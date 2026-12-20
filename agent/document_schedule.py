"""Extract dates from original text/OCR, without claiming current open status."""
import re

from agent.official_research import classify_dates_with_evidence


SEACE_CALENDAR = re.compile(
    r'\b(?:seg[uú]n|de acuerdo con)\s+el\s+cronograma\s+de\s+la\s+ficha\s+de\s+selecci[oó]n'
    r'[^.]{0,140}\bSEACE\b[^.]{0,45}\.?', re.I)


def seace_calendar_reference(documents):
    """Recognize a reference to SEACE's separate calendar, without creating a date."""
    for doc in documents:
        for page in doc.get('pages', []):
            text = ' '.join((page.get('text') or '').split())
            if match := SEACE_CALENDAR.search(text):
                return {'source_url': doc['url'], 'page': page['page'], 'original_excerpt': match[0]}
    return None


def quoted_schedule_documents(findings, documents, root):
    """Recheck retrieved date quotations against the page bound to this tender."""
    from agent.document_intelligence import with_embedded_tail

    by_digest = {doc['source_sha256']:doc for doc in documents}
    extended = {}
    for finding in findings:
        if finding.get('category') != 'schedule' or not finding.get('quote_matched'):
            continue
        digest = finding.get('sha256')
        doc = by_digest.get(digest)
        manual = bool(finding.get('manual_upload'))
        if not doc or manual != bool(doc.get('manual_upload')) or finding.get('url') != (None if manual else doc['url']):
            continue
        quote = ' '.join((finding.get('quote') or '').split())
        number = finding.get('page')
        if not quote or not isinstance(number, int) or number < 1:
            continue
        if number > len(doc['pages']):
            if digest not in extended:
                extended[digest] = with_embedded_tail(doc, root)
            doc = extended[digest]
        page = next((p for p in doc['pages'] if p.get('page') == number), None)
        if page and quote in ' '.join((page.get('text') or '').split()):
            yield {**doc, 'pages': [{**page, 'text': quote}]}


def extract_schedule(documents):
    rows=[];seen=set();readable=0;total=0
    for doc in documents:
        total+=doc.get('pages_total') or 0
        for page in doc.get('pages',[]):
            if not page.get('text'):continue
            readable+=1
            for d in classify_dates_with_evidence(page['text'],doc['url'],max_candidates=100):
                if d['date_type'] not in ('submission','extended_submission','registration','publication','opening','completion','clarifications','award','submission_start'):continue
                key=(doc['source_sha256'],page['page'],d['date_type'],d['deadline_date_proposed'],d['deadline_time_proposed'],d['original_excerpt'])
                if key in seen:continue
                seen.add(key)
                rows.append({**d,'page':page['page'],'sha256':doc['source_sha256'],'method':page.get('method'),'current_status_verified':False})
    bids=[d for d in rows if d['date_type'] in ('submission','extended_submission')]
    values={(d['deadline_date_proposed'],d['deadline_time_proposed'],d['timezone_proposed']) for d in bids}
    return {'observations':(bids+[d for d in rows if d['date_type'] not in ('submission','extended_submission')])[:100],
            'candidate':bids[0] if len(values)==1 else None,'conflicting':len(values)>1,
            'pages_readable':readable,'pages_total':total,'current_status_verified':False}
