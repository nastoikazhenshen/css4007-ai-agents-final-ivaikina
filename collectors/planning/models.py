"""Local PlannedProject proposal ONLY. Not a central TenderRecord or CollectorRun."""
import hashlib,re
from urllib.parse import urlsplit
from collectors.common.records import text
from collectors.common.runtime import utc

def project(config,title,url,excerpt,*,key=None,buyer=None,locator=None,completion=None,status=None,description=None):
    assert title and url.startswith('https://')
    return dict(record_type='planned_project_proposal',interface_version='draft-0.1',project_key=key or hashlib.sha256((url+title).encode()).hexdigest()[:24],country_code=config['country_code'],source_id=config['source_id'],title_original=title,description_original=description,official_plan_url=url,company=buyer,contact_hints=[],planned_completion_text=completion,source_status_text=status,tender_url=None,bid_deadline_at_utc=None,not_an_open_tender=True,ohl_relevance='potential; source scope requires review',documents=[],evidence=[dict(source_url=url,locator=locator or 'official source',original_excerpt=excerpt,observed_at=utc())],fetched_at=utc())


def plan_description(plan):
    """Recover the recorded scope of plans collected before descriptions were stored."""
    description = plan.get('description_original') or plan.get('description')
    if isinstance(description, str) and description.strip():
        return text(description)
    source_record = plan.get('source_record') or {}
    if isinstance(source_record, dict):
        abstract = source_record.get('project_abstract')
        if isinstance(abstract, str) and abstract.strip():
            return text(abstract)
    for item in plan.get('evidence') or []:
        if item.get('source_url') != plan.get('official_plan_url'):
            continue
        excerpt = item.get('original_excerpt')
        if not isinstance(excerpt, str) or not excerpt.strip():
            continue
        if plan.get('source_id') == 'us_caiso_plan':
            match = re.search(r'\nDescription\s*\n(.*?)(?:\nType\s*\n|$)', excerpt, re.S)
            if match:
                excerpt = match[1]
        return ' '.join(excerpt.split())
    return None


def plan_documents(plan):
    """Project captures use source_url; normalize it to the shared document shape."""
    docs = {}
    for item in plan.get('documents') or []:
        if not isinstance(item, dict):
            continue
        url = item.get('url') or item.get('source_url')
        if isinstance(url, str) and url:
            docs[url] = {'url': url, 'title': item.get('title') or 'Official project document',
                         'kind': item.get('kind') or item.get('document_kind') or 'other'}
    url = plan.get('official_plan_url')
    if url and urlsplit(url).path.casefold().endswith('.pdf'):
        docs.setdefault(url, {'url': url, 'title': 'Official project plan', 'kind': 'other'})
    return list(docs.values())

def validate(value):
    required={'record_type','project_key','country_code','source_id','title_original','official_plan_url','not_an_open_tender','evidence'}
    if not required<=value.keys() or value['record_type']!='planned_project_proposal' or not value['not_an_open_tender'] or value.get('tender_url') or value.get('bid_deadline_at_utc'):raise ValueError('Invalid local future-project proposal')
