"""Public source details bound to a single procurement notice."""
import json
import re
from urllib.parse import urlencode, urlsplit

from collectors.common.world_bank import API
from collectors.peru.oece import attachments

from .official_research import EMAIL, ResearchBlocked, attachment_links, visible_text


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
