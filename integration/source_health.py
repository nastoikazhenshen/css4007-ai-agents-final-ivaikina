"""Separate process health, fresh evidence and source coverage; fail closed."""
from datetime import datetime,timezone
from pathlib import Path
import hashlib,json
from collections import Counter

def report_digest(path):
    try:return hashlib.sha256(Path(path).read_bytes()).hexdigest()
    except OSError:return None

def fresh_report(path,previous_digest,started_at):
    path=Path(path);digest=report_digest(path)
    if not digest or digest==previous_digest:return None,'no_new_report'
    try:
        data=json.loads(path.read_text(encoding='utf-8'))
        started=datetime.fromisoformat(data['started_at'].replace('Z','+00:00'))
        finished=datetime.fromisoformat(data['finished_at'].replace('Z','+00:00'))
        if started<started_at or finished<started:return None,'stale_or_invalid_report_clock'
        return data,None
    except (OSError,ValueError,KeyError,TypeError,AttributeError):return None,'invalid_report'

def classify(entry):
    if entry.get('status')=='skipped':return 'skipped'
    if entry.get('status')=='timeout':return 'timeout'
    if entry.get('status')!='completed':return 'process_error'
    if not entry.get('fresh_report',False):return 'unverified_report'
    state=entry.get('run_status')
    if entry.get('record_type')=='planned_project':
        return {'success':'planned_project_source_not_tender_coverage',
                'empty_scope':'planned_scope_no_matching_projects', 'partial':'partial',
                'blocked_or_failed':'unavailable'}.get(state, 'unverified_report')
    if state in ('blocked','unavailable','failed'):return state
    if state=='partial' or not entry.get('coverage_complete'):return 'partial'
    if state=='success':return 'declared_scope_complete'
    if state=='empty_unverified':return 'empty_declared_scope_unverified'
    return 'unverified_report'

def summarize(entries):
    rows=[]
    for entry in entries:
        row={**entry,'health':classify(entry)}
        row['national_coverage_confirmed']=False
        row['zero_is_market_absence']=False
        rows.append(row)
    countries={}
    for country in sorted({r['country'] for r in rows}):
        current=[r for r in rows if r['country']==country and r.get('record_type')!='planned_project']
        countries[country]={'source_count':len(current),'states':dict(Counter(r['health'] for r in current)),
            'fresh_records_seen':sum((r.get('metrics') or {}).get('records_seen',0) for r in current if r.get('fresh_report')),
            'all_declared_scopes_complete':bool(current) and all(r['health']=='declared_scope_complete' for r in current),
            'national_coverage_confirmed':False}
    return {'sources':rows,'countries':countries,'states':dict(Counter(r['health'] for r in rows)),
            'national_coverage_confirmed':False,'historical_records_not_deleted':True}


def read_source_health(path):
    try:
        report = json.loads(Path(path).read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return []
    rows = report.get('sources') if isinstance(report, dict) else None
    return [row for row in rows if isinstance(row, dict) and row.get('source_id')] if isinstance(rows, list) else []


def save_source_health(output, report):
    """Persist the latest attempt per source across separate country runs."""
    from integration.collection_policy import write_json

    directory = Path(output)
    current_path = directory / 'source_health.json'
    latest_path = directory / 'latest_source_health.json'
    latest = {row['source_id']: row for row in read_source_health(latest_path) or read_source_health(current_path)}
    latest.update({row['source_id']: row for row in report['sources']})
    write_json(current_path, report)
    write_json(latest_path, {'sources': list(latest.values())})
