"""Evidence-gated incorporation of AI-proposed tender facts.

The LLM is an untrusted *suggestion* engine. Only Python-read, exact-source
snapshots can support a new fact. Active/closed/planned/status decisions cannot
be supplied by the LLM. Original CollectorRun / TenderRecord stay immutable.
"""
from __future__ import annotations

import copy
import re
import unicodedata
from datetime import datetime, timedelta, timezone
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from contracts.validation.validate_tender import semantic_errors
from integration.collector_to_tender import require_schema

EMAIL = re.compile(r'(?i)\b[A-Z0-9._%+\-]+@[A-Z0-9.\-]+\.[A-Z]{2,}\b')
BID_LABEL = re.compile(
    r'(?i)submission\s+(?:of\s+)?(?:bids?|tenders?|proposals?)|bid\s+deadline|'
    r'deadline\s+for\s+(?:bid|tender|proposal)|pemasukan\s+penawaran|'
    r'batas\s+akhir\s+(?:pemasukan\s+)?penawaran|'
    r'encerramento\s+(?:de\s+)?proposta|recebimento\s+(?:de\s+)?propostas|'
    r'presentaci[oó]n\s+(?:de\s+)?ofertas|recepci[oó]n\s+de\s+documentos|'
    r'teklif\s+(?:verme\s+)?son\s+tarihi|\bยื่นข้อเสนอ\b|\bยื่นซอง\b')
CONTACT_LABEL = re.compile(
    r'(?i)procurement|tender|bidding|purchasing|pengadaan|penawaran|'
    r'licitaci[oó]n|contrataci[oó]n|compras|aquisi[cç][aã]o|ihale|sat[ıi]n\s+alma|'
    r'จัดซื้อ|จัดจ้าง')
TZ_ALIASES = {'WIB': 'Asia/Jakarta', 'WITA': 'Asia/Makassar',
              'WIT': 'Asia/Jayapura', 'UTC': 'UTC', 'GMT': 'UTC',
              'BRT': 'America/Sao_Paulo', 'ICT': 'Asia/Bangkok'}
MONTHS = {
    'january': 1, 'jan': 1, 'february': 2, 'feb': 2, 'march': 3, 'mar': 3,
    'april': 4, 'apr': 4, 'may': 5, 'june': 6, 'jun': 6, 'july': 7, 'jul': 7,
    'august': 8, 'aug': 8, 'september': 9, 'sep': 9, 'october': 10, 'oct': 10,
    'november': 11, 'nov': 11, 'december': 12, 'dec': 12,
    'januari': 1, 'februari': 2, 'maret': 3, 'mei': 5, 'juni': 6,
    'juli': 7, 'agustus': 8, 'oktober': 10, 'desember': 12,
}


def normalize(value: str) -> str:
    return ' '.join(unicodedata.normalize('NFKC', str(value)).casefold().split())


def _url(value: str | None) -> bool:
    if not isinstance(value, str):
        return False
    try:
        p = urlsplit(value)
        return p.scheme == 'https' and bool(p.hostname) and not p.username and not p.password and p.port in (None, 443)
    except ValueError:
        return False


def _linked_urls(tender):
    s=tender.get('source') or {}
    docs=tender.get('documents') or []
    return {v for v in [s.get('source_url'),s.get('tender_url'),
              *(d.get('url') for d in docs if isinstance(d,dict)),
              *(e.get('source_url') for e in tender.get('evidence',[]) if isinstance(e,dict))] if _url(v)}


def _date_in_quote(iso_date: str, quote: str) -> bool:
    try:
        yyyy, mm, dd=map(int, iso_date.split('-'))
    except (TypeError, AttributeError, ValueError):
        return False
    if not 2020 <= yyyy <= 2100 or not 1<=mm<=12 or not 1<=dd<=31:
        return False
    candidates=[rf'(?<!\d){yyyy}[-/.]{mm:02d}[-/.]{dd:02d}(?!\d)',
                rf'(?<!\d){dd:02d}[-/.]{mm:02d}[-/.]{yyyy}(?!\d)',
                rf'(?<!\d){dd}[-/.]{mm}[-/.]{yyyy}(?!\d)']
    if any(re.search(pattern,quote) for pattern in candidates):
        return True
    for name, num in MONTHS.items():
        if num==mm and re.search(rf'(?i)(?<!\d)0?{dd}\s+{re.escape(name)}\s+{yyyy}(?!\d)',quote):
            return True
    return False


def _clock_in_quote(clock: str, quote: str) -> bool:
    if not isinstance(clock,str) or not re.fullmatch(r'\d{2}:\d{2}',clock):
        return False
    hh,mm=map(int,clock.split(':'))
    return bool(re.search(rf'(?<!\d)0?{hh}:{mm:02d}(?!\d)',quote))


def _time_zone_in_quote(zone: str, quote: str) -> bool:
    try: ZoneInfo(zone)
    except (ZoneInfoNotFoundError, TypeError, ValueError): return False
    if normalize(zone) in normalize(quote):return True
    return any(actual==zone and re.search(rf'\b{re.escape(alias)}\b',quote,re.I)
               for alias,actual in TZ_ALIASES.items())


def _trusted_pairs(record, tool_evidence):
    """Quotes are pulled only from existing canonical or *actual Python tool* evidence.

    A model's self-reported evidence is intentionally never added to this set.
    """
    allowed=_linked_urls(record)
    result=[]
    for src in list(record.get('evidence') or []) + list(tool_evidence or []):
        if not isinstance(src,dict):continue
        url=src.get('source_url')
        excerpt=src.get('excerpt') or src.get('original_excerpt')
        # Research observations lacking document identity stay hypotheses.
        if src.get('source_binding') in ('unverified','wrong_record'):continue
        # Explicit source context must match, even on a shared platform URL.
        if src.get('record_id') is not None and src['record_id']!=record.get('record_id'):continue
        if src.get('tender_id') is not None and src['tender_id']!=record.get('procurement',{}).get('tender_number'):continue
        if url not in allowed or not isinstance(excerpt,str) or len(excerpt.strip())<12:
            continue
        result.append((url,excerpt,src.get('field_path'),src.get('location') or src.get('locator'),src.get('checked_at') or src.get('observed_at')))
    return result


def _match_claim(claim, evidence):
    if not isinstance(claim,dict):return None
    url=claim.get('source_url');quote=claim.get('excerpt') or claim.get('original_excerpt')
    if not _url(url) or not isinstance(quote,str) or len(quote.strip())<12:return None
    # Whitespace may differ, but spelling and characters remain literal.
    needle=r'\s+'.join(re.escape(x) for x in quote.split())
    matches=[]
    for src_url, body, field, location, checked in evidence:
        hit=re.search(needle,body) if src_url==url else None
        if hit:
            matches.append({'source_url':url,'excerpt':hit.group(),'field_path':field,'location':location,'source_checked_at':checked,'source_context':body[max(0,hit.start()-150):min(len(body),hit.end()+150)]})
    requested=claim.get('field_path') or claim.get('field')
    # Prefer matching field-scoped proof and freshest snapshot, not arbitrary order.
    return max(matches,key=lambda p:(p['field_path']==requested,str(p.get('source_checked_at') or ''))) if matches else None
    return None


def _recent_source_proof(observed, now):
    if not isinstance(observed,str):return False
    try:d=datetime.fromisoformat(observed.replace('Z','+00:00'))
    except ValueError:return False
    return bool(d.tzinfo and timedelta(0)<=now-d<=timedelta(hours=48))


def _exact_submission(value,clock,zone,proof):
    # Independently reparse the cited original text. A date from one event and
    # clock/timezone from another event may never be combined.
    from agent.official_research import parse_dates_with_evidence
    if not all(isinstance(v,str) and v for v in (value,clock,zone)):
        return False
    return any((x['deadline_date_proposed'],x['deadline_time_proposed'],x['timezone_proposed'])==(value,clock,zone)
               for x in parse_dates_with_evidence(proof['excerpt'],proof['source_url'],max_candidates=30))


def _deadline_conflict(known, direct_url, now):
    from agent.official_research import parse_dates_with_evidence
    values=set()
    for url,text,field,location,checked in known:
        if (field!='procurement.deadline_date' and url!=direct_url) or not _recent_source_proof(checked,now):continue
        for row in parse_dates_with_evidence(text,url,max_candidates=30):
            values.add((row['deadline_date_proposed'],row['deadline_time_proposed'],row.get('timezone_proposed')))
    dates={d for d,_,_ in values}
    clocks={t for _,t,_ in values if t is not None}
    zones={z for _,_,z in values if z is not None}
    return len(dates)>1 or len(clocks)>1 or len(zones)>1


def review_proposals(original: dict, proposed: dict | None, *, tool_evidence=None, now=None):
    """Return zero or more safe field patches and an explicit rejection log.

    Only verified email + future submission deadline can be attached. No status,
    title, source URL, country, commercial classification or Active changes.
    """
    now=now or datetime.now(timezone.utc)
    if now.tzinfo is None:raise ValueError('now requires a timezone')
    result={'accepted':[], 'rejected':[], 'model_proposal_present':isinstance(proposed,dict),
            'never_auto_active':True}
    if not isinstance(proposed,dict):
        result['rejected'].append({'field':'all','reason':'missing_or_invalid_model_json'})
        return result
    # An explicit field-scoped citation must be supplied for each claim.
    claims=proposed.get('evidence') or []
    if not isinstance(claims,list):claims=[]
    known=_trusted_pairs(original,tool_evidence)
    def proof(field):
        for c in claims:
            if not isinstance(c,dict):continue
            path=c.get('field_path') or c.get('field')
            if path != field:continue
            matched=_match_claim(c,known)
            if matched:return matched
        return None
    from agent.contact_roles import same_email,non_buyer_contact
    email=proposed.get('contact_email')
    if email:
        p=proof('contacts.email')
        existing_verified=[c['email'] for c in original.get('contacts',[]) if c.get('email') and c.get('verified')]
        if not isinstance(email,str) or not EMAIL.fullmatch(email):
            result['rejected'].append({'field':'contacts.email','reason':'invalid_email'})
        elif any(same_email(email,x) for x in existing_verified):
            result['rejected'].append({'field':'contacts.email','reason':'already_verified'})
        elif not p:
            result['rejected'].append({'field':'contacts.email','reason':'citation_not_matched_to_original_or_tool'})
        elif not any(same_email(email,m.group(0)) for m in EMAIL.finditer(p['excerpt'])):
            result['rejected'].append({'field':'contacts.email','reason':'address_not_in_cited_excerpt'})
        elif non_buyer_contact(p.get('source_context') or p['excerpt'],email):
            result['rejected'].append({'field':'contacts.email','reason':'bidder_or_supplier_contact_not_buyer'})
        elif not CONTACT_LABEL.search(p['excerpt']) or not (
                p['field_path']=='contacts.email' or p['source_url']==original.get('source',{}).get('tender_url')):
            result['rejected'].append({'field':'contacts.email','reason':'procurement_role_unproven'})
        else:
            name=proposed.get('contact_name')
            name=name if isinstance(name,str) and 2<=len(name)<=120 and normalize(name) in normalize(p['excerpt']) else None
            contact={'name':name,'role':'Tender procurement contact (source-backed)',
                     'email':email,'phone':None,'official_channel_url':None,
                     'kind':'tender_specific' if p['source_url']==original.get('source',{}).get('tender_url')
                            else 'procurement_department',
                     'verified':True,'evidence_url':p['source_url'],
                     'evidence_location':p.get('location') or 'exact original source excerpt'}
            result['accepted'].append({'field':'contacts.email','value':contact,'proof':p})
    value=proposed.get('deadline')
    if value:
        p=proof('procurement.deadline_date')
        clock=proposed.get('deadline_time')
        zone=proposed.get('timezone')
        if original.get('procurement',{}).get('deadline_date'):
            result['rejected'].append({'field':'procurement.deadline_date','reason':'original_value_cannot_be_overwritten'})
        elif not p:
            result['rejected'].append({'field':'procurement.deadline_date','reason':'citation_not_matched_to_original_or_tool'})
        elif not _exact_submission(value,clock,zone,p):
            result['rejected'].append({'field':'procurement.deadline_date','reason':'submission_vs_registration_unproven' if BID_LABEL.search(p['excerpt']) is None else 'date_time_or_timezone_not_verbatim'})
        elif _deadline_conflict(known,original.get('source',{}).get('tender_url'),now):
            result['rejected'].append({'field':'procurement.deadline_date','reason':'conflicting_current_submission_dates_require_amendment_review'})
        elif not _recent_source_proof(p.get('source_checked_at'),now):
            result['rejected'].append({'field':'procurement.deadline_date','reason':'source_evidence_stale_or_undated'})
        else:
            try:
                d=datetime.fromisoformat(value+'T'+clock+':00').replace(tzinfo=ZoneInfo(zone))
            except (ValueError,TypeError,ZoneInfoNotFoundError):
                d=None
            if d is None or d.astimezone(timezone.utc)<=now:
                result['rejected'].append({'field':'procurement.deadline_date','reason':'expired_or_invalid_deadline'})
            else:
                result['accepted'].append({'field':'procurement.deadline_date',
                                          'value':{'date':value,'time':clock,'timezone':zone},'proof':p})
    for accepted in result['accepted']:
        accepted['accepted_at']=now.isoformat()
    return result


def apply_review(original: dict, reviewed: dict, *, now=None) -> dict:
    """Attach only accepted evidence, then invoke the existing central validator.

    Original decision and status remain untouched, including when all evidence
    is enough for a future deadline: `Active` requires separate official status.
    """
    from agent.contact_roles import same_email
    updated=copy.deepcopy(original)
    if updated.get('record_type')=='planned_project_proposal':
        raise ValueError('plans cannot be promoted into TenderRecord')
    for item in reviewed.get('accepted',[]):
        field=item.get('field');p=item['proof']
        if field=='contacts.email':
            email=item['value']['email']
            existing=next((c for c in updated['contacts'] if c.get('email') and same_email(c['email'],email)),None)
            if existing is not None and not existing.get('verified'):
                existing.update(copy.deepcopy(item['value']))
            elif existing is None:
                updated['contacts'].append(copy.deepcopy(item['value']))
            missing=updated['assessment']['missing_fields']
            if 'contacts.email' in missing:missing.remove('contacts.email')
        elif field=='procurement.deadline_date':
            if updated['procurement']['deadline_date'] is None:
                val=item['value'];updated['procurement'].update(
                    deadline_date=val['date'],deadline_time=val['time'],deadline_timezone=val['timezone'])
                missing=updated['assessment']['missing_fields']
                if 'procurement.deadline_date' in missing:missing.remove('procurement.deadline_date')
        else:continue
        updated['evidence'].append({'field_path':field,'source_url':p['source_url'],
                 'location':p.get('location') or 'AI proposed; checked against Python source snapshot',
                 'excerpt':p['excerpt'],'checked_at':item.get('accepted_at') or (now or datetime.now(timezone.utc)).isoformat()})
    updated['procurement']['status']=original['procurement']['status']
    updated['assessment']['decision']=original['assessment']['decision']
    require_schema(updated,'tender.v1_1.schema.json')
    problems=semantic_errors(updated,None,now=now)
    if problems:raise ValueError('central semantic validation: '+ '; '.join(problems[:6]))
    return updated
