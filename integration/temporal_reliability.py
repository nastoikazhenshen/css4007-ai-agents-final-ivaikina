"""LayerRAG-Bench-inspired deadline gate. Only trusted adapter captures enter here.

No LLM proposals are accepted as observations. Contract repair is separate from
freshness, authorization, completeness and identity. The generic live reader
cannot establish an exhaustive amendments index and therefore abstains.
"""
from datetime import datetime,timedelta,timezone
from zoneinfo import ZoneInfo,ZoneInfoNotFoundError
import hashlib,re
from urllib.parse import urlsplit
from agent.official_research import parse_dates_with_evidence

def normalize_snapshot(obj):
    """Only known envelope aliases; never synthesize a missing fact."""
    if not isinstance(obj,dict):return None,False
    if set(obj)=={'result'} and isinstance(obj['result'],dict):
        obj=obj['result'];repaired=True
    else:repaired=False
    if set(obj)=={'notice_id','url','amendment_index_complete','required_urls','documents'}:
        obj={**obj,'tender_id':obj['notice_id']};obj.pop('notice_id');repaired=True
    if set(obj)!={'tender_id','url','amendment_index_complete','required_urls','documents'}:return None,repaired
    if not isinstance(obj['tender_id'],str) or not isinstance(obj['url'],str) or type(obj['amendment_index_complete']) is not bool:return None,repaired
    if not isinstance(obj['required_urls'],list) or not all(isinstance(x,str) for x in obj['required_urls']):return None,repaired
    if not isinstance(obj['documents'],list) or len(obj['documents'])>20:return None,repaired
    return obj,repaired

def check_deadline(snapshot,*,tender_id,official_url,permitted,now=None):
    now=now or datetime.now(timezone.utc)
    if not now.tzinfo:raise ValueError('timezone required')
    if isinstance(snapshot,dict) and snapshot.get('kind') in ('pncp_native','pncp_consultation'):
        from integration.pncp_temporal import check
        return check(snapshot,tender_id=tender_id,official_url=official_url,permitted=permitted,now=now)
    data,repaired=normalize_snapshot(snapshot)
    result={'decision':'pending_verification','deadline':None,'proof':None,'reason':None,'schema_repaired':repaired,'checked_at':now.isoformat(),'never_auto_active':True}
    def pending(reason):
        return {**result,'reason':reason}
    if data is None:return pending('invalid_tool_contract')
    if data['tender_id']!=tender_id or data['url']!=official_url:return pending('wrong_tender_context')
    if not data['amendment_index_complete']:
        if not any(isinstance(d,dict) and d.get('url')==official_url and d.get('status')=='fetched' for d in data['documents']):return pending('required_source_unavailable')
        return pending('amendment_coverage_unproven')
    required=set(data['required_urls'])|{official_url}
    if len(required)>20:return pending('document_budget')
    if any(not permitted(url) for url in required):return pending('source_not_permitted')
    docs={};by_id={};candidates={};superseded=set()
    for d in data['documents']:
        if not isinstance(d,dict) or not {'document_id','url','checked_at','text','sha256','status','supersedes'}<=set(d) or set(d)-{'document_id','url','checked_at','text','sha256','status','supersedes','original_sha256'}:return pending('invalid_document_contract')
        if 'original_sha256' in d and not re.fullmatch(r'[0-9a-f]{64}',str(d['original_sha256'])):return pending('invalid_original_hash')
        url=d['url'];identifier=d['document_id'];body=d['text']
        if not isinstance(url,str) or not isinstance(identifier,str) or not identifier or url not in required or not permitted(url):return pending('unlinked_or_unauthorized_document')
        if url in docs or identifier in by_id:return pending('duplicate_document_identity')
        if d['status']!='fetched' or not isinstance(body,str) or not body.strip():return pending('required_source_unavailable')
        if len(body)>45000:return pending('document_text_incomplete')
        if not isinstance(d['sha256'],str) or hashlib.sha256(body.encode()).hexdigest()!=d['sha256']:return pending('document_integrity_mismatch')
        # Match the exact tender identifier, not a shared URL host or filename.
        if not tender_id or not re.search(r'(?<![\w-])'+re.escape(tender_id)+r'(?![\w-])',body):return pending('wrong_tender_document')
        try:
            checked=datetime.fromisoformat(d['checked_at'].replace('Z','+00:00'))
            if not checked.tzinfo or not timedelta(0)<=now-checked<=timedelta(hours=48):return pending('stale_evidence')
        except (ValueError,TypeError,AttributeError):return pending('invalid_checked_at')
        docs[url]=d;by_id[identifier]=d
        dates=parse_dates_with_evidence(body,url,max_candidates=30)
        if dates:
            values={(x['deadline_date_proposed'],x['deadline_time_proposed'],x['timezone_proposed']) for x in dates}
            if len(values)!=1:return pending('conflicting_dates_in_document')
            date,clock,zone=next(iter(values))
            try:instant=datetime.fromisoformat(date+'T'+clock).replace(tzinfo=ZoneInfo(zone))
            except (ValueError,TypeError,KeyError,ZoneInfoNotFoundError):return pending('deadline_tuple_incomplete')
            candidates[identifier]={'date':date,'time':clock,'timezone':zone,'instant':instant,'proof':{'source_url':url,'document_id':identifier,'excerpt':dates[0]['original_excerpt'],'location':dates[0]['locator'],'checked_at':d['checked_at'],'text_sha256':d['sha256'],'original_sha256':d.get('original_sha256')}}
        # An amendment with a missing or unreadable deadline is not equivalent
        # to a clarification that leaves the old deadline intact.
        if d['supersedes'] is None and re.search(r'(?i)extended\s+(?:bid|tender|proposal)\s+deadline|deadline\s+(?:is\s+)?(?:extended|changed|postponed)|pr[oó]rroga|prorroga[çc][ãa]o|ampliaci[oó]n\s+(?:del\s+)?plazo|perpanjangan|süre\s+uzat|ขยายเวลา|เปลี่ยนแปลงกำหนด',body):
            return pending('amendment_relation_or_deadline_unproven')
        if d['supersedes'] is not None:
            prev=d['supersedes']
            if not isinstance(prev,str) or prev==identifier or not re.search(r'(?i)\b(?:supersedes|replaces|sustituye|remplace)\s+(?:document\s+)?'+re.escape(prev)+r'(?![\w-])',body):
                return pending('amendment_relation_unproven')
            if identifier not in candidates or dates[0]['date_type']!='extended_submission':return pending('amendment_deadline_change_unproven')
            superseded.add(prev)
    if set(docs)!=required:return pending('required_source_missing')
    if not superseded<=set(candidates):return pending('superseded_document_missing')
    # Do not choose a later publication by timestamp. Only explicit supersession
    # removes an earlier deadline. Independent conflicting leaves abstain.
    leaves=set(candidates)-superseded
    if not leaves:return pending('no_current_submission_proof')
    values={(candidates[k]['date'],candidates[k]['time'],candidates[k]['timezone']) for k in leaves}
    if len(values)!=1:return pending('conflicting_current_amendments')
    if superseded:
        # Reject disconnected amendment cycles, including cycles with a clean leaf.
        for key in by_id:
            seen=set();cur=key
            while by_id[cur]['supersedes'] is not None:
                if cur in seen:return pending('amendment_cycle')
                seen.add(cur);cur=by_id[cur]['supersedes']
                if cur not in by_id:return pending('superseded_document_missing')
    chosen=candidates[sorted(leaves)[0]]
    return {**result,'deadline':{k:chosen[k] for k in ('date','time','timezone')},'proof':chosen['proof'],
            'reason':'current_submission_verified' if chosen['instant']>now else 'current_submission_elapsed',
            'decision':'eligible_for_business_validation' if chosen['instant']>now else 'history_candidate',
            'superseded_document_ids':sorted(superseded)}

def capture_text(fetched):
    """No silent truncation, including when the notice itself is a PDF."""
    import json
    blob=fetched['content'];mime=fetched['content_type']
    try:
        if blob.startswith(b'%PDF'):
            import fitz
            with fitz.open(stream=blob,filetype='pdf') as pdf:
                if len(pdf)>20:return '',False
                parts=[page.get_text() for page in pdf]
                if not parts or any(len(part.strip())<20 for part in parts):return '',False
                text='\n'.join(parts)
        elif mime=='text/html':
            from lxml import html
            tree=html.fromstring(blob)
            for node in tree.xpath('//script|//style|//noscript|//svg'):node.drop_tree()
            text=' '.join(tree.text_content().split())
        elif mime=='application/json':
            text=json.dumps(json.loads(blob),ensure_ascii=False)
        elif mime=='text/plain':text=blob.decode('utf-8',errors='strict')
        else:return '',False
    except Exception:
        return '',False
    return text[:45000],bool(text.strip()) and len(text)<=45000


def capture_from_tools(tools,tender_id):
    """Actual existing reader; no model claims and no generic completeness assertion."""
    url=tools._direct_url()
    if tools.tender.get('source',{}).get('source_id') in ('br_pncp','br_compras') and tools.reader:
        from integration.pncp_temporal import capture
        return capture(tender_id,url,tools.policy)
    obj,error=tools._fetch(url)
    if not obj and error in ('network_unavailable','http_500','http_502','http_503','http_504'):
        obj,error=tools._fetch(url)  # one bounded retry; reader budget still applies
    if not obj:
        return {'tender_id':tender_id,'url':url,'amendment_index_complete':False,'required_urls':[url] if url else [],'documents':[]},error
    body,complete=capture_text(obj)
    doc={'document_id':'direct-notice','url':url,'checked_at':obj['checked_at'],'text':body[:45000],'sha256':hashlib.sha256(body[:45000].encode()).hexdigest(),'original_sha256':hashlib.sha256(obj['content']).hexdigest(),'status':'fetched' if complete else 'partial','supersedes':None}
    # HTML link discovery is only a hint. It is not proof of completeness.
    linked,_=tools._discover_notice_media(obj['content'],url) if obj['content_type']=='text/html' else ([],[])
    tools._linked_docs=list(dict.fromkeys(tools._linked_docs+linked))
    # Inspect at most three officially linked documents with the existing
    # read-only reader. No guessed manifest, no stale local file as a live check.
    # Retain observations even when the authoritative amendment index is unknown.
    required=list(dict.fromkeys([url,*linked]));documents=[doc]
    for i,link in enumerate(linked[:3]):
        if link==url:continue
        fetched,why=tools._fetch(link,allow_extra=True)
        if not fetched:
            documents.append({'document_id':f'linked-{i+1}','url':link,'checked_at':None,'text':'',
                              'sha256':None,'status':why or 'unavailable','supersedes':None})
            continue
        text,complete=capture_text(fetched)
        documents.append({'document_id':f'linked-{i+1}','url':link,'checked_at':fetched['checked_at'],
                          'text':text[:45000],'sha256':hashlib.sha256(text[:45000].encode()).hexdigest(),
                          'original_sha256':hashlib.sha256(fetched['content']).hexdigest(),
                          'status':'fetched' if complete else 'partial','supersedes':None})
    return {'tender_id':tender_id,'url':url,'amendment_index_complete':False,'required_urls':required,'documents':documents},None
