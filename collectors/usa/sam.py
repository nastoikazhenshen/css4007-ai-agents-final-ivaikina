"""Read-only public SAM.gov v2 opportunities API.

Title searches and NAICS-code searches are independent *bounded scopes*.
No nationwide-completeness claim; no secret or authenticated URL in reports.
"""
from __future__ import annotations
import hashlib
import json
import os
from datetime import date
from urllib.parse import parse_qs, urlencode, urlsplit, urlunsplit

from collectors.common.pagination import Page
from collectors.common.records import notice, text
from collectors.common.runtime import SourceError, safe_url, utc

API = 'https://api.sam.gov/opportunities/v2/search'
DESC_PATH = '/prod/opportunities/v1/noticedesc'

# A search for "transmission" alone finds radio/IT transmission, not most line jobs.
# Do not use these strings as proof that an opportunity fits the industrial supplier scope.
FOCUSED_TITLES = (
    'transmission line', 'transmission', 'distribution', 'power line', 'overhead',
    'insulator', 'conductor', 'reconductoring', 'OPGW',
)
EXPANDED_TITLES = FOCUSED_TITLES + (
    'utility pole', 'electric utility', 'electric grid', 'electric line',
    'line construction', 'rural electrification', 'substation',
    'line hardware', 'power distribution', 'electrical network', 'bird diverter',
)
# 237130 = Power and Communication Line and Related Structures Construction.
# This code is broad; it includes telecom and must be semantically screened.
PROFILE_NAICS = {
    'focused': ('237130',),
    'expanded': ('237130', '221122'),  # Electric Power Distribution.
}

def profile_scopes(profile):
    if profile not in PROFILE_NAICS:
        raise ValueError('SAM profile must be focused or expanded')
    terms = FOCUSED_TITLES if profile == 'focused' else EXPANDED_TITLES
    # Start with industry-scoped queries so generic grid notices get a chance
    # at description enrichment before the global per-run request budget ends.
    ordered=('transmission line','power line','overhead','reconductoring','insulator','conductor','OPGW',
             'line construction','utility pole','electric line','line hardware',
             'transmission','distribution')
    title_priority={word:i for i,word in enumerate(ordered)}
    scopes=[{'kind':'title','title':title} for title in sorted(terms,
             key=lambda t:title_priority.get(t,len(title_priority)+terms.index(t)))]
    # Start with a primary line-construction NAICS scope; 221122 is much broader
    # and appears last in low-quota runs.
    return ([{'kind':'naics','ncode':'237130'}]+scopes+
            [{'kind':'naics','ncode':c} for c in PROFILE_NAICS[profile] if c!='237130'])

def listing(options,partition):
    key=os.environ.get('SAM_API_KEY')
    if not key:
        raise SourceError('SAM_API_KEY is required; no request made','auth_required')
    params={
        'api_key':key,
        'postedFrom':date.fromisoformat(options['start']).strftime('%m/%d/%Y'),
        'postedTo':date.fromisoformat(options['end']).strftime('%m/%d/%Y'),
        'limit':options.get('page_size',100),
        'offset':0,
    }
    if isinstance(partition,dict):
        criteria={k:v for k,v in partition.items() if k in {'title','ncode','ccode'}}
    else:
        query=str(options.get('query') or partition or '').strip()
        criteria={'title':query} if query else {}
    for field,value in criteria.items():
        if value:params[field]=str(value).strip()
    if options.get('sam_deadline_from'):
        params['rdlfrom']=date.fromisoformat(options['sam_deadline_from']).strftime('%m/%d/%Y')
    return API+'?'+urlencode(params)

def page(obj,url):
    if not isinstance(obj,dict):raise SourceError('Expected SAM JSON object','parse_error')
    rows=obj.get('opportunitiesData');total=obj.get('totalRecords')
    if not isinstance(rows,list) or type(total) is not int or total<0:
        raise SourceError('Invalid SAM envelope','parse_error')
    q={k:v[0] for k,v in parse_qs(urlsplit(url).query).items()}
    try:offset=int(q['offset']);size=int(q['limit'])
    except (KeyError,ValueError):raise SourceError('Invalid SAM page cursor','parse_error')
    if size<=0 or offset<0:raise SourceError('Invalid SAM pagination','parse_error')
    q['offset']=offset+1
    return Page(rows,API+'?'+urlencode(q) if offset*size+len(rows)<total else None,total)

def parse(config,row,observed):
    identifier=str(row['noticeId'])
    ui=row.get('uiLink')
    url=(ui if isinstance(ui,str) and ui.startswith('https://sam.gov/opp/')
         else 'https://sam.gov/opp/'+identifier+'/view')
    people=row.get('pointOfContact') or []
    contacts=[dict(name=c.get('fullName') or c.get('fullname'),
                   email=c.get('email'),phone=c.get('phone'),
                   department=c.get('title')) for c in people if isinstance(c,dict)]
    links=row.get('resourceLinks')
    docs=[dict(title='SAM public resource link',url=u,kind='other',access='unknown')
          for u in (links if isinstance(links,list) else [])
          if isinstance(u,str) and u.startswith('https://')]
    record=notice(config,id=identifier,title=row.get('title'),
        buyer=row.get('fullParentPathName') or row.get('department'),
        url=url,raw=row,description=None,published=row.get('postedDate'),
        status=str(row.get('active')),deadline=row.get('responseDeadLine') or row.get('reponseDeadLine'),
        contacts=contacts,documents=docs,now=observed,locator='SAM noticeId='+identifier)
    record['raw_payload']['sam_classification']={
        'naics':row.get('naicsCode'), 'psc':row.get('classificationCode'),
        'notice_type':row.get('type'), 'set_aside':row.get('typeOfSetAside'),
        'active_flag':row.get('active'),
    }
    return record

def description_link(row):
    """Verify a description URL belongs to this exact notice and public GSA API."""
    url=row.get('description')
    if not isinstance(url,str):return None
    parsed=urlsplit(url)
    if parsed.scheme!='https' or parsed.hostname!='api.sam.gov' or parsed.username or parsed.password or parsed.port not in (None,443):
        return None
    if parsed.path.rstrip('/').casefold()!=DESC_PATH:
        return None
    q=parse_qs(parsed.query)
    if q.get('noticeid')!=[str(row.get('noticeId'))]:
        return None
    # Ignore any source-provided api_key; always use only the runtime secret.
    return urlunsplit((parsed.scheme,parsed.netloc,parsed.path,urlencode({'noticeid':str(row['noticeId'])}),''))

def enrich_description(fetch,record):
    """Fetch only a verified SAM description, preserving original bytes/evidence.

    A partial or missing description never changes source status to Active.
    """
    row=(record.get('raw_payload') or {}).get('source_record') or {}
    link=description_link(row)
    if not link:
        record['raw_payload']['sam_description_status']='not_official_or_absent'
        return False
    key=os.environ.get('SAM_API_KEY')
    if not key:raise SourceError('SAM_API_KEY required for SAM description','auth_required')
    signed=link+'&'+urlencode({'api_key':key})
    response=fetch.get(signed)
    body=response.content
    if not body or len(body)>2_000_000:
        record['raw_payload']['sam_description_status']='empty_or_over_budget'
        return False
    mime=response.headers.get('content-type','').lower()
    if 'json' in mime:
        try:
            obj=response.json()
            if isinstance(obj,dict):
                value=obj.get('description') or obj.get('content') or obj.get('text')
                body_text=value if isinstance(value,str) else json.dumps(obj,ensure_ascii=False)
            else:body_text=response.text
        except ValueError:body_text=response.text
    else:body_text=response.text
    extracted=text(body_text)
    if not extracted:
        record['raw_payload']['sam_description_status']='no_text'
        return False
    record['description_original']=extracted[:160_000]
    record['raw_payload']['sam_description_status']='retrieved'
    record['raw_payload']['sam_description_evidence']={
        'source_url':safe_url(link),'sha256':hashlib.sha256(body).hexdigest(),
        'notice_id':record['source_tender_id'],'checked_at':utc(),
        'truncated':len(extracted)>160_000,
    }
    return True
