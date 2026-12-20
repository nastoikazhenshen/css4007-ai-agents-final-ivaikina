"""Public source details bound to a single procurement notice."""
import json
import re
from urllib.parse import urlencode, urlsplit

from collectors.brazil.pncp import document_entries
from collectors.common.runtime import SourceError
from collectors.common.world_bank import API
from collectors.peru.oece import attachments
from collectors.usa.nypa import public_documents as nypa_public_documents

from .official_research import EMAIL, ResearchBlocked, attachment_links, visible_text

BRAZIL_ATTACHMENT_VERSION = 1
DOCUMENT_DISCOVERY_VERSION = 3


def saved_notice_details(research, source_revision):
    return next((item['facts'] for item in reversed(research)
                 if item.get('tool') == 'official_notice_details'
                 and (item.get('facts') or {}).get('source_revision') == source_revision), {})


def nypa_notice(reader, endpoint, title):
    result=reader.get(endpoint)
    try:
        detail=json.loads(result['content'])
    except (TypeError, ValueError):
        raise ResearchBlocked('invalid_nypa_response') from None
    if not title or not isinstance(detail,dict) or detail.get('rfqName')!=title:
        raise ResearchBlocked('nypa_notice_identity_unconfirmed')
    result['notice_details']={
        'url':endpoint,'text':detail.get('abstract'),'buyer':'New York Power Authority',
        'documents': nypa_public_documents(detail,reader.policy),
    }
    return result


def brazil_attachments(reader, source_url, tender_number):
    """Open the official PNCP attachment index for the same verified purchase ID."""
    from integration.pncp_temporal import BASE, identity

    url = source_url or ''
    if match := re.fullmatch(r'https://pncp\.gov\.br/app/editais/(\d{14})/(\d{4})/(\d+)', url):
        url = BASE + f'{match[1]}/compras/{match[2]}/{match[3]}'
    if not (key := identity(tender_number, url)):
        raise ResearchBlocked('pncp_identity_unverified')
    endpoint = key[3] + '/arquivos'
    try:
        items = document_entries(json.loads(reader.get(endpoint)['content']), endpoint)
    except (TypeError, ValueError, SourceError):
        raise ResearchBlocked('pncp_attachment_index_invalid') from None
    return [item for item in items if reader.policy.permitted(item['url'])]


def world_bank_url(source_id, url, tender_number):
    if source_id != 'world_bank' and not source_id.endswith('_world_bank'):
        return None
    address = urlsplit(url or '')
    if address.hostname != 'projects.worldbank.org':
        return None
    match = re.fullmatch(r'/[a-z-]+/projects-operations/procurement-detail/(OP\d{6,12})/?', address.path, re.I)
    if not match or tender_number and str(tender_number).upper() != match[1].upper():
        return None
    return API + '?' + urlencode({'format': 'json', 'id': match[1].upper(), 'rows': 2}), match[1].upper()


def world_bank_notice(reader, lookup, public_url):
    url, identifier = lookup
    result = reader.get(url)
    try:
        rows = json.loads(result['content']).get('procnotices') or []
        matches = [row for row in rows if isinstance(row, dict) and row.get('id') == identifier]
    except (AttributeError, TypeError, ValueError):
        raise ResearchBlocked('invalid_world_bank_response') from None
    if len(matches) != 1:
        raise ResearchBlocked('world_bank_notice_identity_unconfirmed')
    row = matches[0]
    body = str(row.get('notice_text') or '')
    body_html = b'<meta charset="UTF-8">' + body.encode()
    text = visible_text(body_html, 'text/html') if body else ''
    docs = attachment_links(body.encode(), public_url, reader.policy) if body else []
    contacts = []
    email = str(row.get('contact_email') or '').strip()
    name, phone = row.get('contact_name'), row.get('contact_phone')
    if EMAIL.fullmatch(email) or name or phone:
        email = email if EMAIL.fullmatch(email) else None
        contacts.append({'name': name, 'phone': phone, 'email': email, 'role': row.get('contact_title'),
                         'evidence_url': url, 'evidence_location': 'World Bank · Contact information',
                         'original_excerpt': ' · '.join(str(value) for value in (name, email, phone) if value),
                         'verified': True, 'procurement_role_verified': True, 'sha256': result['sha256']})
    result['notice_details'] = {'url': url, 'identifier': identifier, 'text': text,
                                'buyer': row.get('contact_organization'), 'contacts': contacts,
                                'documents': [{'url': doc, 'title': 'Official attachment', 'kind': 'other'} for doc in docs]}
    return result


def oece_attachments(fetched, tender_number, policy):
    """Accept only OCDS attachments belonging to the exact observed OCID."""
    try:
        record = json.loads(fetched['content'])
    except (TypeError, ValueError):
        return []
    if not isinstance(record, dict) or not tender_number:
        return []
    if isinstance(record.get('records'), list):
        matches = [r for r in record['records'] if isinstance(r, dict) and r.get('ocid') == tender_number]
        record = matches[0] if len(matches) == 1 else {}
    if record.get('ocid') != tender_number:
        return []
    return [item for item in attachments(record, fetched['url']) if policy.permitted(item['url'])]
