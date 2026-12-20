#!/usr/bin/env python3
"""Lossless CollectorRun + planned-project + AI Tools integration.

Examples from repo root:
  python scripts/tenderscout_sync.py ingest --db var/tenderscout/registry.sqlite \
    --run-dir var/collectors --run-dir collectors/indonesia/fixtures/collector_runs \
    --plan-dir var/plans --output var/tenderscout/reports
  python scripts/tenderscout_sync.py collect --countries BR PE TR ID \
    --db var/tenderscout/registry.sqlite --scope bounded --max-pages 2

A successful *bounded* scan never means national coverage. No source access bypass.
"""
from __future__ import annotations

import argparse
import os
import json
import subprocess
import sys
from collections import Counter
from datetime import date, timedelta, datetime, timezone
from pathlib import Path
from typing import Iterable

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from integration.unified_registry import UnifiedRegistry
from integration.source_health import report_digest,fresh_report,summarize as summarize_health,save_source_health

# Independent country connectors; do not replace their pagination, access or
# source-specific extraction semantics. BR and US include multiple sources.
COUNTRY_SOURCES={
    'ID':['indonesia'],
    'BR':['br_pncp','br_compras'],
    'PE':['pe_oece','pe_world_bank'],
    'TR':['tr_tredas'],
    'TH':['th_egp','th_mea'],
    'MX':['mx_sidof'],
    'AR':['ar_contratar','ar_energia_tenders'],
    'US':['us_sam','us_grda','us_nypa','us_okanogan'],
}
PLANNING={'US':'us_caiso_plan','TR':'tr_sbb_plan','AR':'ar_energia_plan'}
# Already implemented and permission-approved World Bank planning adapters.
# Explicit --include-plans opts into these distinct future-project feeds.
PLANNING_EXTRA={'BR':'br_wb_projects','TR':'tr_wb_projects','TH':'th_wb_projects',
                'MX':'mx_wb_projects','PE':'pe_wb_projects','AR':'ar_wb_projects'}


def find_runs(paths: Iterable[str|Path]):
    found={}
    for p in map(Path, paths):
        if p.is_file() and p.suffix=='.json':
            found[str(p.resolve())]=p
        elif p.is_dir():
            for f in p.rglob('*.json'):
                if (f.name=='collector_run.json' or (f.parent.name=='collector_runs'
                                                       and f.name!='collector_run.schema.json')):
                    found[str(f.resolve())]=f
    return list(found.values())


def find_plans(paths):
    found={}
    for p in map(Path,paths):
        if p.is_file() and p.suffix=='.json':found[str(p.resolve())]=p
        elif p.is_dir():
            for f in p.rglob('planned_projects.json'):found[str(f.resolve())]=f
    return list(found.values())


def ingest(args, *, existing=None):
    result={'collector_runs':[],'plans':[],'imported_reports':[],'errors':[]}
    owned=existing is None
    db=existing or UnifiedRegistry(args.db)
    try:
        # Previous audit CSVs are *source reports*, not current tender evidence.
        for file in args.prior_csv or []:
            try:result['imported_reports'].append({'path':str(file),
                'counts':db.import_summary_csv(file,kind='tender')})
            except Exception as exc:result['errors'].append(f'prior:{file}: {type(exc).__name__}: {str(exc)[:200]}')
        for file in args.prior_plan_csv or []:
            try:result['imported_reports'].append({'path':str(file),
                'counts':db.import_summary_csv(file,kind='planned_project')})
            except Exception as exc:result['errors'].append(f'prior_plan:{file}: {type(exc).__name__}: {str(exc)[:200]}')
        for file in find_runs((args.run or [])+(args.run_dir or [])):
            try:
                data=json.loads(file.read_text(encoding='utf-8'))
                if not isinstance(data,dict):raise ValueError('CollectorRun must be object')
                row=db.ingest_run(data)
                result['collector_runs'].append({'file':str(file),'result':row})
            except Exception as exc:
                result['errors'].append(f'collector:{file}: {type(exc).__name__}: {str(exc)[:250]}')
        for file in find_plans((args.plan_file or [])+(args.plan_dir or [])):
            try:result['plans'].append({'file':str(file),'result':db.ingest_plan_file(file)})
            except Exception as exc:result['errors'].append(f'plan:{file}: {type(exc).__name__}: {str(exc)[:250]}')
        egat_projects=getattr(args,'egat_projects',None)
        if egat_projects is not None:
            counts=Counter(db.ingest_plan(project) for project in egat_projects)
            result['plans'].append({'file':str(args.egat_plan_html),'result':dict(counts)})
        capture_root=getattr(args,'capture_root',None)
        result['enrichment']=enrich(db, limit=args.enrich_limit, network=args.allow_network,capture_root=capture_root)
        result['llm']=run_free_llm(db, model=args.free_model, limit=args.llm_limit, network=getattr(args,'allow_network',False), paid=getattr(args,'paid_luna',False), budget_path=getattr(args,'paid_budget_db',None),capture_root=capture_root)
        result['snapshot']=db.export(args.output)
        result['sqlite_integrity']=db.db.execute('PRAGMA integrity_check').fetchone()[0]
        result['candidate_inbox_count']=db.db.execute('SELECT COUNT(*) FROM candidate_inbox').fetchone()[0]
        result['source_run_count']=db.db.execute('SELECT COUNT(*) FROM source_runs').fetchone()[0]
        p=Path(args.output)/'ingestion.json'
        p.write_text(json.dumps(result,indent=2,ensure_ascii=False,default=str)+'\n',encoding='utf-8')
        return result
    finally:
        if owned:db.close()


def enrich(db: UnifiedRegistry, *, limit=0, network=False,capture_root=None):
    """Use the *real* 7 tools, but store proposals separately from source truth.

    With network disabled tools use downloaded originals/evidence only. Model
    inference is an optional separate explicit step with a :free model.
    """
    results=[]
    if limit<=0:return results
    from agent.tools_impl import TenderTools
    from agent.local_evidence import verified_local_documents,verified_local_contact_images
    desired=[r for r in db.inventory() if r['record_type']=='tender'
             and r['pipeline_bucket'] in {'future_bid_evidenced','future_bid_source_verified','future_bid_unverified',
                                'today_time_unverified','deadline_unknown','past_deadline_review'}]
    desired.sort(key=lambda x:(x.get('contact_needed',True) is False,
                               x['pipeline_bucket']!='future_bid_evidenced', x['record_id']))
    for row in desired[:limit]:
        record=db.get_enriched(row['record_id'])
        if not record:continue
        local=verified_local_documents(db,row['record_id'],capture_root)
        tools=TenderTools(record,enable_network=network,document_files=local,document_root=capture_root,contact_images=verified_local_contact_images(db,row['record_id'],capture_root))
        try:
            for name in ('inspect_tender','search_official_contact',
                         'verify_status_and_deadline','assess_commercial_relevance'):
                try:
                    resp=getattr(tools,name)()
                    db.store_research(row['record_id'],name,resp.status,resp.facts,resp.evidence)
                    results.append({'record_id':row['record_id'],'tool':name,
                                    'status':resp.status,'evidence_count':len(resp.evidence)})
                    if name=='verify_status_and_deadline' and network:
                        review=db.review_current_deadline(row['record_id'],tools)
                        results.append({'record_id':row['record_id'],'tool':'deadline_reliability','status':review['decision'],'reason':review['reason']})
                except Exception as exc:
                    results.append({'record_id':row['record_id'],'tool':name,
                                    'status':'error','error':type(exc).__name__})
        finally:tools.close()
    # Independent exact-image review is separate from model extraction and does
    # not depend on provider availability. Only reviewed hash-bound MEA images.
    # Independent contact labels must be explicitly supplied locally; no private labels are distributed.
    label_path=ROOT/'var'/'classroom'/'independent_contact_review.json'
    if capture_root and label_path.is_file():
        from integration.reviewed_contact_image import evaluate
        label=json.loads(label_path.read_text())
        for row in db.inventory():
            if row.get('direct_tender_url')!=label['notice_url']:continue
            try:result=evaluate(db,row['record_id'],capture_root,label)
            except (OSError,ValueError,TypeError,KeyError) as exc:result={'status':'pending','accepted':False,'reason':type(exc).__name__}
            results.append({'record_id':row['record_id'],'tool':'independent_contact_image_review',**result})
    return results



def run_free_llm(db: UnifiedRegistry, *, model=None, limit=0, network=False, paid=False, budget_path=None,capture_root=None):
    # This is strictly opt-in. No paid-model or automatic fallback policy.
    if paid:raise ValueError('Paid tests are isolated in scripts.luna_live_acceptance; no automatic fallback')
    if not model or limit<=0:return {'status':'not_requested','attempted':0}
    from agent.openrouter_client import FREE_MODELS, OpenRouterClient
    from agent.orchestrator import BoundedOrchestrator, AgentLimits
    from agent.local_evidence import verified_local_documents,verified_local_contact_images
    if model not in FREE_MODELS:raise ValueError('Only explicitly allowed :free models')
    client=OpenRouterClient(timeout=30)
    agent=BoundedOrchestrator(client,limits=AgentLimits(
        max_actions=8,max_tokens=32000,max_seconds=180,max_documents=3,
        max_cost_usd=0.0,max_completions=9))
    wanted=[r for r in db.inventory() if r.get('record_type')=='tender'
            and r.get('commercial_scope')!='out_of_scope' and r.get('central_decision')!='excluded'
            and r.get('pipeline_bucket') in {'future_bid_evidenced','future_bid_source_verified','future_bid_unverified',
                                             'today_time_unverified','deadline_unknown','past_deadline_review'}]
    from collectors.common.relevance import assess
    wanted.sort(key=lambda r:({'relevant':0,'needs_documents':1,'excluded':2}.get(assess(r.get('title_original'),r.get('description'))['verdict'],2),
                               not r.get('contact_needed',True), not r.get('docs_count'),
                               r['pipeline_bucket'] not in {'future_bid_evidenced','future_bid_source_verified','future_bid_unverified'},r['record_id']))
    # Interleave countries after screening the research queue. Raw candidates stay in the registry.
    groups={c:[x for x in wanted if x['country']==c] for c in sorted({x['country'] for x in wanted})}
    wanted=[group[i] for i in range(max((len(v) for v in groups.values()),default=0)) for group in groups.values() if i<len(group)]
    reports=[]
    for row in wanted[:limit]:
        tender=db.get_enriched(row['record_id'])
        if not tender:continue
        try:
            local=verified_local_documents(db,row['record_id'],capture_root)
            result=agent.run(tender,model,enable_network=network,documents=local,root=capture_root,contact_images=verified_local_contact_images(db,row['record_id'],capture_root))
            free_report=result
            review=db.review_ai_facts(row['record_id'],result.get('facts_model_proposed'),
                    tool_evidence=result.get('research_evidence') or [],
                    model=result.get('requested_model',model))
            db.store_research(row['record_id'],'llm_orchestrator',result['status'],
                   {'proposed_facts':result.get('facts_model_proposed'),
                    'central_decision_unchanged':result.get('validated_central_decision'),
                    'token_usage':result.get('usage'),
                    'cost_reported_usd':result.get('cost_reported_usd'),
                    'native_tool_call_count':sum(x.get('native_tool_call_count',0)
                                                 for x in result.get('calls',[])),
                    'model_claims_not_auto_accepted':True,'translations_unverified':result.get('translations_unverified',{}),'translation_passages':result.get('translation_passages',{}),'ocr_observations_unverified':result.get('ocr_observations_unverified',[])},
                    result.get('research_evidence') or [])
            reports.append({'record_id':row['record_id'],'status':result['status'],
                            'native_tool_calls':sum(x.get('native_tool_call_count',0)
                                                 for x in result.get('calls',[])),
                            'central_route_unchanged':result.get('canonical_record_modified') is False,
                            'free_report':free_report,'selected_report':result,
                            'tools':result.get('tools',[]),'usage':result.get('usage'),
                            'cost_reported_usd':result.get('cost_reported_usd'),
                            'cost_data_complete':result.get('cost_data_complete'),'error':result.get('error'),
                            'verified_ai_facts_applied':review['accepted'],
                            'ai_fact_rejection_reasons':review['rejected']})
        except Exception as exc:
            reports.append({'record_id':row['record_id'],
                            'status':'error','error_type':type(exc).__name__})
    return {'status':'executed','model':model,'attempted':len(reports),'reports':reports,'openai_ledger':[]}


def collect(args):
    """Run original country-specific collectors, then retain *all* prior runs.

    An unsuccessful or empty source does not remove older rows. Date range and
    page budgets are reported; full scope must not be inferred from one run.
    """
    output=Path(args.capture_root)
    output.mkdir(parents=True,exist_ok=True)
    today=date.today()
    limits=[];health_entries=[]
    from integration.collection_policy import automatic_profile, reserve_sam_batch, finish_sam_batch, write_json
    automatic=getattr(args,'automatic',False)
    if automatic:
        profile = automatic_profile(getattr(args, 'automatic_country', None),
                                    getattr(args, 'automatic_lookback_days', None))
        for field, value in profile.items():
            setattr(args, field, list(value) if field == 'countries' else value)
        args.scope='bounded'
        args.supplemental_sources=True
    supplemental={'BR':'br_world_bank','AR':'ar_world_bank','MX':'mx_world_bank','TR':'tr_world_bank','TH':'th_world_bank'}
    total_tasks=sum(len(COUNTRY_SOURCES[c])+(int(c in supplemental) if getattr(args,'supplemental_sources',False) else 0)
                    +(int(c in PLANNING)+int(c in PLANNING_EXTRA) if args.include_plans else 0) for c in args.countries)
    def progress(source=None,country=None,stage='collecting'):
        path=getattr(args,'progress_file',None)
        if path:write_json(path,{'stage':stage,'collection_progress':{'source':source,'country':country,
            'finished':len(limits),'total':total_tasks,'recent':[{k:v for k,v in item.items() if k in ('source_id','country','status','metrics','run_status')} for item in limits[-5:]]}})
    start=(today-timedelta(days=args.lookback_days)).isoformat()
    end=today.isoformat()
    scope_pages=(None if args.scope=='full' else args.max_pages)
    for country in args.countries:
        sources=list(COUNTRY_SOURCES[country])
        supplemental={'BR':'br_world_bank','AR':'ar_world_bank','MX':'mx_world_bank','TR':'tr_world_bank','TH':'th_world_bank'}
        if getattr(args,'supplemental_sources',False) and country in supplemental:sources.append(supplemental[country])
        for source in sources:
            progress(source,country)
            sam_batch=None
            if automatic and source=='us_sam':
                sam_batch=reserve_sam_batch(output,key_available=bool(os.environ.get('SAM_API_KEY') or os.environ.get('SAM_GOV_API_KEY')))
                if not sam_batch['allowed']:
                    skipped={'source_id':source,'country':country,'status':'skipped','fresh_report':False,
                             'checked_at':datetime.now(timezone.utc).isoformat(),'report_error':sam_batch['reason']}
                    limits.append(skipped);health_entries.append(skipped);continue
                args.sam_scope_start=sam_batch['start'];args.sam_scope_count=sam_batch['count']
            if source=='indonesia':
                target=output/'ID'/'indonesia'
                target.mkdir(parents=True,exist_ok=True)
                cmd=[sys.executable,'collectors/indonesia/indonesia.py',
                     '--output',str(target),'--state-dir',str(output/'ID'/'indonesia_state'),
                     '--bank-pages',str(min(15,scope_pages or 15))]
                if automatic:
                    cmd+=['--document-limit',str(args.document_limit)]
                else:
                    cmd.append('--ocr')
            else:
                # PNCP open-proposal endpoint uses a FUTURE submission window.
                # Publication-window sources use the historical end=today.
                # Using end=today for PNCP silently hides tenders whose bid
                # submission deadlines are in the future.
                source_start=start
                source_end=(today+timedelta(days=args.pncp_forward_days)).isoformat() if source=='br_pncp' else end
                if source=='mx_sidof':
                    from collectors.mexico.sidof import publication_day
                    edition_day=publication_day()
                    source_start=(edition_day-timedelta(days=args.lookback_days)).isoformat()
                    source_end=edition_day.isoformat()
                if source=='th_egp':
                    from collectors.thailand.egp import publication_day
                    publication_date=publication_day()
                    source_start=(publication_date-timedelta(days=args.lookback_days)).isoformat()
                    source_end=publication_date.isoformat()
                cmd=[sys.executable,'-m','collectors.run','--source',source,
                     '--start',source_start,'--end',source_end,'--output',str(output/country),
                     '--document-limit',str(args.document_limit),
                     '--request-interval','1']
                if scope_pages and source!='us_sam':
                    regional=getattr(args,'priority_max_pages',None) if source in {'br_pncp','pe_oece','ar_contratar','ar_energia_tenders'} else None
                    pages=regional or scope_pages
                    if automatic and source=='th_egp':
                        pages=40
                    if automatic and source=='us_grda':
                        pages=min(pages,3)
                    cmd+=['--max-pages',str(pages)]
                if source=='br_pncp':
                    cmd+=['--modalities','4','6','5','7','8','--source-time-budget',str(max(5,args.timeout_seconds-45)),
                          '--item-limit',str(min(args.item_limit,3)),'--item-max-pages','1','--document-list-limit','3','--resume']
                if source=='br_compras':
                    cmd+=['--modalities','3','5','--source-time-budget',str(max(5,args.timeout_seconds-30)),
                          '--item-limit',str(min(args.item_limit,4)), '--item-max-pages','1',
                          '--document-list-limit','3','--resume']
                if source=='mx_sidof':
                    cmd+=['--source-time-budget',str(max(5,args.timeout_seconds-30))]
                if source in {'th_egp','th_mea'}:
                    cmd+=['--source-time-budget',str(max(5,args.timeout_seconds-30))]
                if source.endswith('_world_bank'):
                    cmd+=['--world-bank-current','--page-size','100','--resume','--source-time-budget',str(max(5,args.timeout_seconds-30))]
                if source=='us_sam':
                    # Low daily quotas apply to some personal SAM keys. A full
                    # backend run is NOT an exhaustive SAM.gov backfill.
                    # Rotate remaining scopes on later authorized manual batches.
                    cmd+=['--sam-profile','expanded','--sam-scope-start',str(args.sam_scope_start),
                          '--sam-scope-count',str(args.sam_scope_count),'--sam-description-limit','1',
                          '--sam-description-per-scope','1','--max-pages',str(getattr(args,'sam_max_pages',None) or min(scope_pages or 1,5)),
                          '--page-size','1000','--source-time-budget',str(max(5,args.timeout_seconds-30)),
                          '--resume']
                if source=='pe_oece':
                    cmd+=['--oece-pagination','cursor','--page-size','50','--source-time-budget',str(max(5,args.timeout_seconds-30))]
            run_path=output/country/source/'collector_run.json'
            previous_digest=report_digest(run_path)
            id_reports={name:output/'ID'/'indonesia'/'collector_runs'/(name+'.json') for name in ('pln_batam','world_bank','pln_vms','pln_eproc','spse_esdm','spse_jabarprov')} if source=='indonesia' else {}
            id_digests={name:report_digest(path) for name,path in id_reports.items()}
            launched=datetime.now(timezone.utc)
            try:
                proc=subprocess.run(cmd,cwd=ROOT,timeout=args.timeout_seconds,
                                    capture_output=True,text=True)
                entry={'source_id':source,'country':country,
                       'status':'completed' if proc.returncode==0 else 'collector_error',
                       'returncode':proc.returncode,'checked_at':datetime.now(timezone.utc).isoformat(),
                       'message':(proc.stderr or '')[-300:]}
                data,reason=fresh_report(run_path,previous_digest,launched)
                entry['fresh_report']=data is not None
                if data and data.get('source_id')==source and data.get('country_code')==country:
                    entry.update(run_id=data.get('run_id'),run_status=data.get('run_status'),coverage_complete=data.get('coverage',{}).get('verified_complete'),metrics=data.get('metrics'),source_errors=data.get('errors',[]))
                else:
                    entry['fresh_report']=False
                    entry['report_error']=reason or 'source_identity_mismatch'
                    if source=='indonesia':entry['report_error']='aggregate_connector_reports_require_separate_health_review'
                limits.append(entry)
                if sam_batch and entry['fresh_report'] and proc.returncode==0:
                    try:finish_sam_batch(output,sam_batch,json.loads((run_path.parent/'report.json').read_text()))
                    except (OSError,ValueError):pass
            except subprocess.TimeoutExpired:
                entry={'source_id':source,'country':country,'status':'timeout','checked_at':datetime.now(timezone.utc).isoformat(),'fresh_report':False}
                limits.append(entry)
            if id_reports:
                for name,path in id_reports.items():
                    data,why=fresh_report(path,id_digests[name],launched)
                    if data and (data.get('source_id')!=name or data.get('country_code')!='ID'):
                        data,why=None,'source_identity_mismatch'
                    detail=data or {}
                    health_entries.append({
                        'source_id':name,'country':'ID','status':'completed' if data else entry['status'],
                        'fresh_report':data is not None,'report_error':why,'run_status':detail.get('run_status'),
                        'coverage_complete':detail.get('coverage',{}).get('verified_complete'),
                        'metrics':detail.get('metrics'),'run_id':detail.get('run_id'),'source_errors':detail.get('errors',[]),
                    })
            else:
                health_entries.append(entry)
        if args.include_plans:
            # Independent future-project feeds; never merge their output into
            # tender Active status. Disabled/restricted sources still fail closed.
            plans=([PLANNING[country]] if country in PLANNING else [])
            if country in PLANNING_EXTRA:plans.append(PLANNING_EXTRA[country])
            for plan in plans:
                progress(plan,country)
                cmd=[sys.executable,'-m','collectors.planning.run','--source',plan,
                     '--output',str(output/'plans')]
                if scope_pages:cmd+=['--max-pages',str(scope_pages)]
                plan_report = output/'plans'/plan/'report.json'
                previous_digest = report_digest(plan_report)
                launched = datetime.now(timezone.utc)
                try:
                    res=subprocess.run(cmd,cwd=ROOT,timeout=args.timeout_seconds,
                                       capture_output=True,text=True)
                    item={'source_id':plan,'country':country,'record_type':'planned_project',
                          'checked_at':datetime.now(timezone.utc).isoformat(),
                          'status':'completed' if res.returncode==0 else 'planner_error'}
                    data, reason = fresh_report(plan_report, previous_digest, launched)
                    if data and data.get('source_id') == plan:
                        item.update(fresh_report=True, run_status=data.get('run_status'),
                                    checked_at=data.get('checked_at'),
                                    metrics={k: data.get(k, 0) for k in ('records_seen','future_project_candidates')},
                                    source_errors=data.get('errors', []))
                    else:
                        item.update(fresh_report=False, report_error=reason or 'source_identity_mismatch')
                    limits.append(item);health_entries.append(item)
                except subprocess.TimeoutExpired:
                    item={'source_id':plan,'country':country,'record_type':'planned_project','status':'timeout',
                          'checked_at':datetime.now(timezone.utc).isoformat()}
                    limits.append(item);health_entries.append(item)
    progress(stage='ingesting')
    # Use the same SQLite path every time; never reset on failed fetches.
    args.run_dir=list(args.run_dir or [])+[output]
    if args.include_plans:args.plan_dir=list(args.plan_dir or [])+[output/'plans']
    result=ingest(args)
    result['live_sources']=limits
    result['source_health']=summarize_health(health_entries)
    Path(args.output).mkdir(parents=True,exist_ok=True)
    save_source_health(args.output, result['source_health'])
    (Path(args.output)/'live_sources.json').write_text(json.dumps(limits,indent=2)+'\n')
    progress(stage='finished')
    return result


def main():
    p=argparse.ArgumentParser(description=__doc__)
    sub=p.add_subparsers(dest='command',required=True)
    for name in ('ingest','collect'):
        a=sub.add_parser(name)
        a.add_argument('--db',default='var/tenderscout/unified_registry.sqlite3')
        a.add_argument('--output',default='var/tenderscout/reports')
        a.add_argument('--capture-root',default='var/tenderscout/captures',help='Private downloaded originals for evidence tools')
        a.add_argument('--backup-dir',default=__import__('os').environ.get('TENDERSCOUT_BACKUP_DIR'),
                       help='Private persistent backup directory; enable for local/server runs only')
        a.add_argument('--run',action='append',default=[])
        a.add_argument('--run-dir',action='append',default=[])
        a.add_argument('--plan-file',action='append',default=[])
        a.add_argument('--plan-dir',action='append',default=[])
        a.add_argument('--prior-csv',action='append',default=[])
        a.add_argument('--prior-plan-csv',action='append',default=[])
        a.add_argument('--enrich-limit',type=int,default=0)
        a.add_argument('--allow-network',action='store_true',
                       help='Only source-approved URLs, robots respected; off by default')
        a.add_argument('--free-model',default=None,
                       help='Optional explicit :free OpenRouter model; no paid fallback')
        a.add_argument('--paid-luna',action='store_true',help='Disabled in normal pipeline; use isolated manual Luna acceptance')
        a.add_argument('--paid-budget-db',default='var/tenderscout/paid_budget.sqlite3')
        a.add_argument('--llm-limit',type=int,default=0,
                       help='At most N agent candidates; opt-in and free-only')
        if name=='ingest':
            a.add_argument('--egat-plan-html',type=Path,
                           help='Import a saved HTML copy of the official EGAT transmission plan')
        if name=='collect':
            a.add_argument('--countries',nargs='+',choices=sorted(COUNTRY_SOURCES),default=list(COUNTRY_SOURCES))
            a.add_argument('--automatic',action='store_true',help='Backend-managed bounded discovery profile')
            a.add_argument('--automatic-country',choices=sorted(COUNTRY_SOURCES),
                           help='Limit the automatic profile to one country')
            a.add_argument('--automatic-lookback-days', type=int,
                           help='Publication lookback for a single-country automatic run')
            a.add_argument('--progress-file',type=Path)
            a.add_argument('--scope',choices=['bounded','full'],default='bounded')
            a.add_argument('--max-pages',type=int,default=2)
            a.add_argument('--priority-max-pages',type=int,default=None,help='Optional bounded depth for PNCP, OECE and Argentina')
            a.add_argument('--lookback-days',type=int,default=365)
            a.add_argument('--sam-scope-start',type=int,default=0,help='SAM expanded profile first scope (rotate manual batches)')
            a.add_argument('--sam-scope-count',type=int,default=3,help='SAM profile scopes per quota-bounded manual batch')
            a.add_argument('--pncp-forward-days',type=int,default=90,
                           help='Future bid-submission search horizon for PNCP open-proposals endpoint')
            a.add_argument('--document-limit',type=int,default=2)
            a.add_argument('--item-limit',type=int,default=10)
            a.add_argument('--timeout-seconds',type=int,default=480)
            a.add_argument('--include-plans',action='store_true')
            a.add_argument('--supplemental-sources',action='store_true',help='Also collect approved World Bank country feeds; not national coverage')
    args=p.parse_args()
    if args.paid_luna:p.error('Use the manual luna-live-acceptance workflow; automatic paid fallback is disabled')
    if args.enrich_limit<0 or args.llm_limit<0:p.error('enrich-limit/llm-limit cannot be negative')
    if args.free_model and not args.free_model.endswith(':free'):
        p.error('Only explicitly allowed free-model IDs')
    if args.command=='collect':
        if args.automatic_country and not args.automatic:
            p.error('--automatic-country requires --automatic')
        if args.automatic_lookback_days is not None and (
                not args.automatic_country or not 1 <= args.automatic_lookback_days <= 60):
            p.error('--automatic-lookback-days requires --automatic-country and a value from 1 to 60')
        if args.priority_max_pages is not None and not 1<=args.priority_max_pages<=20:p.error('priority-max-pages must be 1..20')
        if not 0<=args.sam_scope_start<=100 or not 1<=args.sam_scope_count<=5:p.error('Invalid SAM scope start/count')
        if args.lookback_days<1 or args.max_pages<1 or args.timeout_seconds<30 or not 1<=args.pncp_forward_days<=365:
            p.error('lookback days/max-pages positive; timeout>=30')
        result=collect(args)
    else:
        if args.egat_plan_html is not None:
            from collectors.common.config import load
            from collectors.thailand.egat import parse
            config=load('th_egat_plan')
            official_url=config['endpoints'][0]['url']
            try:
                args.egat_projects=parse(config,args.egat_plan_html.read_bytes(),official_url)
            except (OSError, ValueError) as exc:
                p.error(str(exc))
        result=ingest(args)
    print(json.dumps({'db':args.db,'summary':result['snapshot'],
                      'source_runs':result['source_run_count'],
                      'inbox_rows':result['candidate_inbox_count'],
                      'ingestion_errors':len(result['errors']),
                      'live_sources':result.get('live_sources',[])},ensure_ascii=False))
    if args.backup_dir:
        from scripts.durable_backup import make_backup
        from datetime import datetime,timezone
        import os
        capture=Path(getattr(args,'capture_root','var/tenderscout/captures'))
        archive=Path(args.backup_dir)/(
            datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S.%fZ')+'-'+str(os.getpid())+
            '.tenderscout-backup.zip')
        backup=make_backup(args.db,capture,archive)
        summary={'archive':str(archive),'file_count':backup['file_count'],
                 'total_uncompressed_bytes':backup['total_uncompressed_bytes'],
                 'verified':True,'private':True}
        Path(args.output).mkdir(parents=True,exist_ok=True)
        (Path(args.output)/'backup_receipt.json').write_text(
            json.dumps(summary,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
        print(json.dumps({'backup':summary},ensure_ascii=False))
    if result['snapshot']['total'] < result['candidate_inbox_count'] or result['sqlite_integrity']!='ok':
        raise SystemExit(2)


if __name__=='__main__':main()
