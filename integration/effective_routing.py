"""Safe current routing projection over immutable collected and reviewed facts."""
from copy import deepcopy
from datetime import datetime,timezone
from contracts.validation.validate_tender import semantic_errors,END_STATES
from integration.collector_to_tender import require_schema,deadline_expired
from agent.official_research import SourcePolicy
from collectors.common.relevance import explicit_exclusion, norm
from integration.sales_priority import scope_text
from integration.temporal_reliability import check_deadline

def current_projection(record,snapshot,*,now=None,raw=None):
    """Never use a model's claimed route. An old date is not a current closure.

    Snapshot must come from the dedicated Python capture store, not fact_reviews
    or arbitrary LLM tool proposals. Recheck its timestamp on each read.
    """
    now=now or datetime.now(timezone.utc)
    out=deepcopy(record);p=out['procurement'];a=out['assessment'];s=out['source']
    if a['decision']=='excluded' or p['status'] in END_STATES:
        return out,{'reason':'independent_business_or_terminal_status','deadline_current_verified':False,'proof':None}
    policy=SourcePolicy.load(s['source_id'])
    subject = scope_text(out['project'].get('title'), out['project'].get('description'))
    reason = explicit_exclusion(norm(subject))
    if reason and s['tender_url'] and s['tender_url'] != s['source_url'] and policy.permitted(s['tender_url']):
        a.update(decision='excluded', commercial_relevance='irrelevant', reason=reason)
        out['evidence'].append({'field_path':'assessment.commercial_relevance', 'source_url':s['tender_url'],
                                'location':'Original procurement subject', 'excerpt':subject,
                                'checked_at':s['retrieved_at']})
        return out, {'reason':'independent_business_or_terminal_status','deadline_current_verified':False,'proof':None}
    if snapshot is None:
        from integration.sales_priority import native_current_window
        check=native_current_window(record,raw,now) if raw else None
        if check is None:check={'decision':'pending_verification','reason':'current_amendment_review_missing','deadline':None,'proof':None}
    else:
        check=check_deadline(snapshot,tender_id=str(p.get('tender_number') or ''),official_url=s['tender_url'],permitted=policy.permitted,now=now)
    if check['reason']=='pncp_consultation_window_verified' and check['proof']['procurement_subject']!=out['project'].get('title'):
        check={'decision':'pending_verification','reason':'pncp_procurement_subject_changed','deadline':None,'proof':None}
    valid=check['decision'] in ('eligible_for_business_validation','history_candidate') and bool(check.get('deadline') and check.get('proof'))
    previous={k:p.get(k) for k in ('deadline_date','deadline_time','deadline_timezone')}
    if valid:
        v=check['deadline'];proof=check['proof']
        p.update(deadline_date=v['date'],deadline_time=v['time'],deadline_timezone=v['timezone'])
        out['evidence']=[e for e in out['evidence'] if e.get('field_path')!='procurement.deadline_date']
        out['evidence'].append({'field_path':'procurement.deadline_date','source_url':proof['source_url'],
                                'location':proof['location'] or proof['document_id'],'excerpt':proof['excerpt'],'checked_at':proof['checked_at']})
        a['missing_fields']=[x for x in a['missing_fields'] if x!='procurement.deadline_date']
        if check['decision']=='history_candidate':
            a['decision']='history';a['reason']='Current authoritative submission deadline has elapsed.'
        else:
            # A verified current deadline may promote a previously Pending record.
            # Never infer an open lifecycle from a generic date alone.
            from integration.sales_priority import approved_capture,scope_match
            live_subject_matches=check['reason']=='pncp_consultation_window_verified' and s['source_url']!=s['tender_url']
            if live_subject_matches or (raw and approved_capture(record,raw,now)):
                scope=scope_match(out['project'].get('title'),out['project'].get('description'))
                if scope['level']=='direct' and a.get('commercial_relevance')!='irrelevant':
                    a.update(commercial_relevance='relevant',project_categories=[scope['category']])
                    for field in ('project.title','assessment.commercial_relevance','assessment.project_categories'):
                        out['evidence'].append({'field_path':field,'source_url':s['tender_url'],
                            'location':'Validated source notice procurement subject','excerpt':scope['subject'],
                            'checked_at':proof['checked_at'] if live_subject_matches else raw['fetched_at']})
                    if s['source_url']!=s['tender_url']:s['official_url_verified']=True
            # A fresh PNCP native record with published status and an opened
            # submission window is current official platform schedule evidence.
            if check['reason'] in ('source_native_current_window','pncp_consultation_window_verified') and proof.get('status_excerpt'):
                s['official_url_verified']=True
                p.update(status='open',status_checked_at=proof['checked_at'])
                out['evidence'].append({'field_path':'procurement.status','source_url':proof['source_url'],
                    'location':'Official source API status and current submission window','excerpt':proof['status_excerpt'],
                    'checked_at':proof['checked_at']})
            if proof.get('status_code')==1 and proof.get('status_excerpt') and check.get('reason')=='pncp_current_published_schedule_verified':
                try:
                    from zoneinfo import ZoneInfo
                    opened=datetime.fromisoformat(proof['opening_date_original']).replace(tzinfo=ZoneInfo('America/Sao_Paulo'))
                    if opened<=now and s['tender_url']!=s['source_url']:
                        s['official_url_verified']=True
                        p.update(status='open',status_checked_at=proof['checked_at'])
                        out['evidence'].append({'field_path':'procurement.status','source_url':proof['source_url'],
                            'location':'PNCP current published schedule / status 1','excerpt':proof['status_excerpt'],
                            'checked_at':proof['checked_at']})
                except (KeyError,ValueError,TypeError):pass
            a['decision']='active';a['reason']='Official current deadline and commercial eligibility confirmed; contact optional.'
            problems=semantic_errors(out,{s['source_id']:list(policy.approved_hosts)},now=now)
            if problems:
                a['decision']='pending_verification';a['reason']='Current deadline verified; business eligibility requires review.'
    elif a['decision'] in ('history','active') or deadline_expired(out,now=now):
        a['decision']='pending_verification';a['reason']='Current deadline or amendments unverified: '+check['reason']
    require_schema(out,'tender.v1_1.schema.json')
    problems=semantic_errors(out,{s['source_id']:list(policy.approved_hosts)},now=now)
    if problems:
        # Fail closed even if an unexpected edge in the temporal parser occurs.
        out=deepcopy(record);out['assessment']['decision']='pending_verification'
        out['assessment']['reason']='Temporal projection failed central validation; original fields retained.'
        require_schema(out,'tender.v1_1.schema.json')
        if semantic_errors(out,None,now=now):raise ValueError('invalid original business record')
        valid=False;check={'reason':'central_temporal_projection_rejected','proof':None,'deadline':None}
    return out,{'reason':check['reason'],'deadline_current_verified':valid,'proof':check.get('proof') if valid else None,
                'prior_deadline':previous,'current_deadline':check.get('deadline') if valid else None}
