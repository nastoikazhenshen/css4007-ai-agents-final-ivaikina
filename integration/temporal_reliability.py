"""LayerRAG-Bench-inspired deadline gate. Only trusted adapter captures enter here.

No LLM proposals are accepted as observations. Contract repair is separate from
freshness, authorization, completeness and identity. The generic live reader
cannot establish an exhaustive amendments index and therefore abstains.
"""
from datetime import datetime,timedelta,timezone
from zoneinfo import ZoneInfo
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
    data,repaired=normalize_snapshot(snapshot)
    result={'decision':'pending_verification','deadline':None,'proof':None,'reason':None,'schema_repaired':repaired,'checked_at':now.isoformat(),'never_auto_active':True}
    def pending(reason):
        return {**result,'reason':reason}
    if data is None:return pending('invalid_tool_contract')
    if data['tender_id']!=tender_id or data['url']!=official_url:return pending('wrong_tender_context')
    if not data['amendment_index_complete']:return pending('amendment_coverage_unproven')
    required=set(data['required_urls'])|{official_url}
    if len(required)>20:return pending('document_budget')
    if any(not permitted(url) for url in required):return pending('source_not_permitted')
    docs={};by_id={};candidates={};superseded=set()
    for d in data['documents']:
        if not isinstance(d,dict) or set(d)!={'document_id','url','checked_at','text','sha256','status','supersedes'}:return pending('invalid_document_contract')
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
            except (ValueError,TypeError,KeyError):return pending('deadline_tuple_incomplete')
            candidates[identifier]={'date':date,'time':clock,'timezone':zone,'instant':instant,'proof':{'source_url':url,'document_id':identifier,'excerpt':dates[0]['original_excerpt'],'location':dates[0]['locator'],'checked_at':d['checked_at'],'text_sha256':d['sha256']}}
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

