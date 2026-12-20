"""Read-only final gate: unified collector inbox, approved evidence, and lead views.

Never claim that a source is nationally complete or a model proposal is Active.
Output contains metadata and counts only, not API keys or PDF bytes.
"""
from __future__ import annotations
import argparse
import json
import sqlite3
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

from contracts.validation.validate_tender import semantic_errors
from integration.collector_to_tender import require_schema
from integration.unified_registry import UnifiedRegistry
from integration.official_uri import encoded_official_uri


def assess(db_path, *, now=None, repair_known_uri=False):
    now=now or datetime.now(timezone.utc)
    report={'checked_at':now.isoformat(),'status':'pass','issues':[]}
    with UnifiedRegistry(db_path) as db:
        if repair_known_uri:
            report['uri_migration']=db.repair_legacy_official_uri_encoding(now=now)
            if report['uri_migration']['failed']:
                report['issues'].append('legacy_uri_migration_failed')
        report['sqlite_integrity']=db.db.execute('PRAGMA integrity_check').fetchone()[0]
        rows=db.inventory(now=now)
        report['total_leads']=len(rows)
        report['buckets']=dict(Counter(row['pipeline_bucket'] for row in rows))
        report['source_runs']=db.db.execute('SELECT COUNT(*) FROM source_runs').fetchone()[0]
        report['canonical_tenders']=db.db.execute('SELECT COUNT(*) FROM candidate_inbox').fetchone()[0]
        report['planned_projects']=sum(r['pipeline_bucket']=='planned_project' for r in rows)
        report['report_only_plans']=sum(r['pipeline_bucket']=='planned_project_unverified' for r in rows)
        report['source_countries']=sorted(set(x[0] for x in db.db.execute(
            'SELECT country FROM source_runs WHERE country IS NOT NULL')))
        report['future_bid_records_without_email']=sum(
            r['pipeline_bucket'].startswith('future_bid_') and r['contact_needed'] for r in rows)
        report['candidate_records_without_email']=sum(
            r.get('record_type')=='tender' and r['contact_needed'] for r in rows)
        report['direct_official_urls']=sum(bool(r.get('direct_tender_url')) for r in rows)
        report['verified_contact_count']=sum(bool(r.get('contact_verified')) for r in rows)
        report['fact_reviews']=db.db.execute('SELECT COUNT(*) FROM fact_reviews').fetchone()[0]
        report['fact_reviews_with_effective_fields']=db.db.execute(
            'SELECT COUNT(*) FROM fact_reviews WHERE effective_json IS NOT NULL').fetchone()[0]
        report['fact_reviews_requiring_human_review']=report['fact_reviews']-report['fact_reviews_with_effective_fields']
        report['quarantine']=sum(r['pipeline_bucket']=='quarantine_requires_review' for r in rows)
        if report['sqlite_integrity']!='ok':report['issues'].append('sqlite_integrity_failed')
        canon_ids={}
        for rid,raw_text,stored_text in db.db.execute('SELECT record_id,raw_json,tender_json FROM candidate_inbox'):
            original=db.get(rid)
            effective=db.get_enriched(rid)
            if not original or not effective:
                report['issues'].append('missing_source_or_enriched_record:'+rid);continue
            source_raw=json.loads(raw_text)
            saved=json.loads(stored_text)
            if source_raw.get('title_original')!=original['project']['title']:
                report['issues'].append('original_title_lost:'+rid)
            if original['source']['tender_url']!=encoded_official_uri(source_raw.get('tender_url')):
                report['issues'].append('original_url_lost:'+rid)
            if original['project']['country_code']!=source_raw.get('country_code'):
                report['issues'].append('original_country_lost:'+rid)
            require_schema(original,'tender.v1_1.schema.json')
            require_schema(effective,'tender.v1_1.schema.json')
            errors=semantic_errors(effective,None,now=now)
            if errors:report['issues'].append('central_business_invalid:'+rid)
            if original['assessment']['decision']!=effective['assessment']['decision']:
                report['issues'].append('llm_changed_central_routing:'+rid)
            if original['procurement']['status']!=effective['procurement']['status']:
                report['issues'].append('llm_changed_procurement_status:'+rid)
            if rid in canon_ids:report['issues'].append('duplicate_canonical_id:'+rid)
            canon_ids[rid]=True
            routed,temporal=db.effective_view(rid,now=now)
            trusted_status=(temporal.get('deadline_current_verified') and temporal.get('reason') in ('source_native_current_window','pncp_current_published_schedule_verified') and (temporal.get('proof') or {}).get('status_excerpt') and routed['procurement']['status']=='open')
            if (routed['procurement']['status']!=effective['procurement']['status'] and not trusted_status) or routed['contacts']!=effective['contacts']:
                report['issues'].append('temporal_projection_changed_status_or_contacts:'+rid)
            if routed['assessment']['decision']=='history' and routed['procurement']['status'] not in {'awarded','closed','cancelled'} and not temporal['deadline_current_verified']:
                report['issues'].append('unverified_expiry_routed_history:'+rid)
            if routed['assessment']['decision']=='active' and not temporal['deadline_current_verified']:
                report['issues'].append('unverified_temporal_active:'+rid)
            if effective!=saved:
                report['issues'].append('saved_effective_does_not_match_canonical_review:'+rid)
        if report['canonical_tenders']!=len(canon_ids):report['issues'].append('candidate_count_inconsistent')
        if any(r['pipeline_bucket']=='planned_project' and r.get('central_decision')=='active'
               for r in rows):report['issues'].append('planned_project_promoted_active')
        if any(r['pipeline_bucket']=='history' and r.get('bid_deadline') and
               r.get('central_decision')=='active' for r in rows):
            report['issues'].append('historical_record_promoted_active')
        report['status']='pass' if not report['issues'] else 'fail'
    return report


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--db',required=True)
    p.add_argument('--output',required=True)
    p.add_argument('--min-canonical',type=int,default=0)
    p.add_argument('--repair-known-uri',action='store_true',help='Audited pipe-encoding repair on saved official URL only')
    args=p.parse_args()
    try:report=assess(args.db,repair_known_uri=args.repair_known_uri)
    except Exception as exc:
        report={'status':'fail','issues':[f'{type(exc).__name__}: {str(exc)[:300]}']}
    if report.get('canonical_tenders',0)<args.min_canonical:
        report.setdefault('issues',[]).append('canonical_tenders_below_expected_minimum')
        report['status']='fail'
    Path(args.output).parent.mkdir(parents=True,exist_ok=True)
    Path(args.output).write_text(json.dumps(report,indent=2,ensure_ascii=False)+'\n',encoding='utf-8')
    print(json.dumps(report,ensure_ascii=False))
    return 0 if report['status']=='pass' else 1


if __name__=='__main__':raise SystemExit(main())
