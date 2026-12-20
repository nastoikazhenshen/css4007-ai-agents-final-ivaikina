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
