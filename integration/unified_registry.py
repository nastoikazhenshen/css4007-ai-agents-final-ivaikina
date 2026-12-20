"""Persistent, evidence-aware registry bridging collectors, AI tools and planned projects.

This is an additive SQLite pilot. It never replaces the canonical CollectorRun,
TenderRecord, central business validator or country-specific collectors.
"""
from __future__ import annotations

import csv
import hashlib
import json
import sqlite3
from collections import Counter
from datetime import date, datetime, time, timezone, timedelta
from pathlib import Path
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from integration.collector_to_tender import require_schema, to_tender
from integration.collector_validation import validate_run
from integration.deadline_display import deadline_display_fields
from integration.official_uri import brazil_public_tender_page
from contracts.validation.validate_tender import semantic_errors


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _json(data):
    return json.dumps(data, ensure_ascii=False, sort_keys=True, separators=(',', ':'), default=str)


def _sha(data):
    return hashlib.sha256(_json(data).encode('utf-8')).hexdigest()


def _str(value):
    return str(value).strip() if value is not None else ''


def _bool(value):
    return str(value).strip().lower() in {'1', 'true', 'yes'}


def _public_url(url):
    # Export is a presentation boundary. Keep originals in raw/observations;
    # redact known token query keys and refuse unsafe schemes in public CSV.
    if not isinstance(url,str) or not url.startswith('https://'):
        return None
    parts=urlsplit(url)
    if not parts.hostname or parts.username or parts.password:
        return None
    try:
        from collectors.common.runtime import safe_url
        return safe_url(url)
    except ImportError:
        return url


def _day(value):
    try:
        return date.fromisoformat(value) if value else None
    except (ValueError, TypeError):
        return None


def _evidence(record):
    return any(x.get('field_path') == 'procurement.deadline_date'
               and x.get('source_url', '').startswith('https://')
               and _str(x.get('excerpt')) for x in record.get('evidence', []))


def _source_deadline_evidence(raw, *, now):
    """Conservative source-native deadline hint when legacy TenderRecord has no date.

    Country connectors retain `deadline_text` and may independently prove a
    bid-submission window. This adds a discoverable *lead*, never Active.
    Source submission proof must be recent, identity-bound in the connector,
    and the earliest plausible UTC cutoff must still be in the future.
    """
    if not isinstance(raw,dict):return None
    text=raw.get('deadline_text')
    if not isinstance(text,str) or not text.strip():return None
    try:
        value=datetime.fromisoformat(text.strip().replace('Z','+00:00'))
    except ValueError:
        return None
    if value.tzinfo is not None:
        earliest=latest=value.astimezone(timezone.utc)
    else:
        earliest=(value-timedelta(hours=14)).replace(tzinfo=timezone.utc)
        latest=(value+timedelta(hours=12)).replace(tzinfo=timezone.utc)
    verification=(raw.get('raw_payload') or {}).get('verification') or {}
    fresh=False
    if verification.get('submission_window_verified_open') is True and verification.get('proof_url'):
        try:
            observed=datetime.fromisoformat(str(verification['checked_at']).replace('Z','+00:00'))
            fresh=bool(observed.tzinfo and timedelta(0)<=now-observed<=timedelta(hours=48))
        except (KeyError,TypeError,ValueError):pass
    if latest<=now:return {'bucket':'past_deadline_review','raw':text,'source_proven':fresh}
    if earliest>now:
        return {'bucket':'future_bid_source_verified' if fresh else 'future_bid_unverified',
                'raw':text,'source_proven':fresh}
    return {'bucket':'today_time_unverified','raw':text,'source_proven':False}


def deadline_bucket(record, *, now: datetime | None = None, raw: dict | None = None):
    """Display eligibility, *not* central tender status.

    A provided date isn't necessarily a proven bid submission deadline.
    Full date+time+IANA timezone permits precise expiry determination.
    Date-only today stays ambiguous. An unproven past date is never Active.
    """
    now = now or utcnow()
    if now.tzinfo is None:
        raise ValueError('now must be timezone-aware')
    if record.get('record_type') == 'planned_project_proposal':
        return 'planned_project'
    a, p = record.get('assessment', {}), record.get('procurement', {})
    if a.get('decision') == 'excluded':
        return 'excluded'
    if a.get('decision') == 'history' or p.get('status') in {'awarded', 'closed', 'cancelled'}:
        return 'history'
    bid = _day(p.get('deadline_date'))
    if bid is None:
        hint=_source_deadline_evidence(raw,now=now)
        return hint['bucket'] if hint else 'deadline_unknown'
    proof = _evidence(record)
    zone_name, clock = p.get('deadline_timezone'), p.get('deadline_time')
    if zone_name and clock:
        try:
            zone = ZoneInfo(zone_name)
            hh, mm = [int(n) for n in clock.split(':')]
            deadline = datetime.combine(bid, time(hh, mm), zone)
            if deadline <= now.astimezone(zone):
                return 'past_deadline_review'  # unless central History already established
            return 'future_bid_evidenced' if proof else 'future_bid_unverified'
        except (ValueError, ZoneInfoNotFoundError, TypeError):
            pass
    # With missing timezone, a local date is not an exact instant. Even if
    # tomorrow, it belongs in pending validation until official corroboration.
    # For dates definitely before UTC today, it cannot be a future bid.
    if bid < now.date():
        return 'past_deadline_review'
    if bid == now.date():
        return 'today_time_unverified'
    return 'future_bid_unverified'


class UnifiedRegistry:
    """Durable candidate inventory; no destructive synchronization on empty runs."""

    def __init__(self, path: str | Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(self.path)
        self.db.execute('PRAGMA journal_mode=WAL')
        self.db.execute('PRAGMA busy_timeout=5000')
        self.db.executescript('''
        CREATE TABLE IF NOT EXISTS source_runs (
          run_id TEXT PRIMARY KEY, source_id TEXT, country TEXT,
          status TEXT, seen_at TEXT, payload_json TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS leads (
          record_id TEXT PRIMARY KEY, kind TEXT NOT NULL, source_id TEXT,
          country TEXT, revision_hash TEXT, first_seen TEXT,
          last_seen TEXT, raw_json TEXT, canonical_json TEXT,
          source_tier INTEGER NOT NULL DEFAULT 0,
          validation_error TEXT
        );
        CREATE TABLE IF NOT EXISTS candidate_inbox (
          record_id TEXT PRIMARY KEY, source_id TEXT NOT NULL,
          state TEXT NOT NULL, raw_json TEXT NOT NULL,
          tender_json TEXT NOT NULL, updated_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS observations (
          record_id TEXT NOT NULL, revision_hash TEXT NOT NULL,
          observed_at TEXT NOT NULL, raw_json TEXT NOT NULL,
          canonical_json TEXT, validation_error TEXT,
          PRIMARY KEY (record_id, revision_hash)
        );
        CREATE TABLE IF NOT EXISTS fact_reviews (
          record_id TEXT NOT NULL, review_hash TEXT NOT NULL,
          source_revision TEXT NOT NULL, reviewed_at TEXT NOT NULL,
          model_name TEXT, proposal_json TEXT NOT NULL,
          evidence_json TEXT NOT NULL, review_json TEXT NOT NULL,
          effective_json TEXT, PRIMARY KEY(record_id, review_hash)
        );
        CREATE TABLE IF NOT EXISTS temporal_reviews (
          record_id TEXT NOT NULL, source_revision TEXT NOT NULL,
          reviewed_at TEXT NOT NULL, snapshot_json TEXT NOT NULL, outcome_json TEXT NOT NULL,
          PRIMARY KEY(record_id,source_revision,reviewed_at)
        );
        CREATE TABLE IF NOT EXISTS research (
          record_id TEXT NOT NULL, evidence_hash TEXT NOT NULL,
          researched_at TEXT NOT NULL, tool_name TEXT NOT NULL,
          status TEXT, proposal_json TEXT NOT NULL,
          PRIMARY KEY (record_id, evidence_hash)
        );
        ''')
        self.db.commit()

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()

    def close(self):
        self.db.close()

    def _store(self, record_id, kind, source_id, country, original, canonical,
               observed_at, *, error=None, tier=2):
        """Keep every revision; report-only imports never overwrite a raw source.

        Raw notice and normalized record are immutable per content revision. If
        a later observation is empty or less informative we retain all earlier
        evidence; the newest full capture is canonical but no source data lost.
        """
        digest = _sha({'kind': kind, 'original': original, 'normalized': canonical})
        prior = self.db.execute('SELECT revision_hash, source_tier, last_seen, kind, raw_json, canonical_json FROM leads WHERE record_id=?',
                                (record_id,)).fetchone()
        # The old classifier embeds a clock-dependent route in canonical JSON.
        # An exact raw replay crossing its deadline is not a new source revision.
        # Preserve the previous evidence revision if ONLY the derived route changes.
        if prior and kind==prior[3]=='tender' and canonical and prior[4]==_json(original) and prior[5]:
            before=json.loads(prior[5]);after=json.loads(_json(canonical))
            def facts_only(obj):
                obj=json.loads(_json(obj));obj['assessment'].pop('decision',None);obj['assessment'].pop('reason',None);return obj
            if facts_only(before)==facts_only(after):
                canonical=before;digest=prior[0]
        self.db.execute('''INSERT OR IGNORE INTO observations
          (record_id,revision_hash,observed_at,raw_json,canonical_json,validation_error)
          VALUES (?,?,?,?,?,?)''', (record_id, digest, observed_at, _json(original),
                                 _json(canonical) if canonical is not None else None, error))
        inserted = not bool(prior)
        replace = bool(prior and (tier > prior[1] or (tier == prior[1] and observed_at >= (prior[2] or ''))))
        if prior and prior[3]=='tender' and kind=='quarantine':
            # A temporary parse error never overwrites the previously
            # schema-valid card; new broken raw remains in observations.
            replace=False
        updated = bool(replace and prior[0] != digest)
        if inserted:
            self.db.execute('''INSERT INTO leads
                (record_id,kind,source_id,country,revision_hash,first_seen,last_seen,
                 raw_json,canonical_json,source_tier,validation_error)
                VALUES (?,?,?,?,?,?,?,?,?,?,?)''',
                (record_id,kind,source_id,country,digest,observed_at,observed_at,
                 _json(original),_json(canonical) if canonical is not None else None,tier,error))
        elif tier >= prior[1]:
            # Comparing timestamps avoids overwriting a more recent capture with
            # an older replay. Preserve first_seen forever.
            latest = max(prior[2] or '', observed_at)
            if updated:
                self.db.execute('''UPDATE leads SET kind=?,source_id=?,country=?,
                    revision_hash=?,last_seen=?,raw_json=?,canonical_json=?,
                    source_tier=?,validation_error=? WHERE record_id=?''',
                    (kind,source_id,country,digest,latest,_json(original),
                     _json(canonical) if canonical is not None else None,
                     tier,error,record_id))
            else:
                self.db.execute('UPDATE leads SET last_seen=? WHERE record_id=?', (latest,record_id))
        self.db.commit()
        return ('inserted' if inserted else 'updated' if updated else 'unchanged')

    def ingest_run(self, run: dict, *, now: datetime | None = None):
        """Accept all candidate notices individually; quarantine bad items, never drop.

        The original input is stored before stage-one validation, and every
        notice is saved before normalization. Stage-two invalid records remain
        visible in review and cannot be falsely promoted to Active.
        """
        stamp = run.get('finished_at') or utcnow().isoformat()
        identity = run.get('run_id') or 'invalid_run_' + _sha(run)[:24]
        self.db.execute('INSERT OR IGNORE INTO source_runs VALUES (?,?,?,?,?,?)',
                        (identity,run.get('source_id'),run.get('country_code'),
                         run.get('run_status','unknown'),stamp,_json(run)))
        self.db.commit()
        errors = []
        run_valid=True
        working_run=run
        stage_one_uri_normalized=False
        try:
            validate_run(run)
        except Exception as exc:
            # CONTRATAR's public HTML can contain literal pipes in the
            # anonymous direct-detail URL token. Preserve original raw run,
            # but validate and adapt a bounded URI-encoded copy when this is
            # the *only* stage-one defect. All other errors are quarantined.
            from integration.official_uri import normalized_ar_collector_run
            candidate=normalized_ar_collector_run(run)
            if candidate is not run and candidate!=run:
                try:
                    validate_run(candidate)
                    working_run=candidate
                    stage_one_uri_normalized=True
                except Exception:
                    run_valid=False
                    errors.append('run: ' + type(exc).__name__ + ': ' + str(exc)[:350])
            else:
                run_valid=False
                errors.append('run: ' + type(exc).__name__ + ': ' + str(exc)[:350])
        count = Counter()
        notices=run.get('tenders') or []
        if not isinstance(notices,list):
            errors.append('tenders field not an array; original CollectorRun preserved')
            notices=[]
        for index, raw in enumerate(notices):
            rid = None
            tender = None
            error = None
            try:
                if not run_valid:
                    raise ValueError('CollectorRun stage-one validation failed; raw notice preserved')
                safe_notice=working_run['tenders'][index] if stage_one_uri_normalized else raw
                tender = to_tender(working_run, safe_notice, now=now)
                rid = tender['record_id']
                require_schema(tender, 'tender.v1_1.schema.json')
                issues = semantic_errors(tender, None, now=now)
                if issues:
                    raise ValueError('business validation: ' + '; '.join(issues))
            except Exception as exc:
                error = type(exc).__name__ + ': ' + str(exc)[:350]
                # Preserve exact record/source identity when stage 1 is broken.
                if not rid and isinstance(raw,dict):
                    identity=(raw.get('source_tender_id') or raw.get('tender_url') or
                              f"{raw.get('listing_url')}:{raw.get('title_original')}")
                    if identity and run.get('source_id'):
                        rid='tender_'+hashlib.sha256(
                            f"{run['source_id']}:{identity}".encode()).hexdigest()[:24]
                rid = rid or 'quarantine_' + _sha({'source_id':run.get('source_id'),
                      'index':index, 'raw':raw})[:30]
                tender = None
                errors.append(f'{rid}: {error}')
            self._store(rid, 'tender' if tender else 'quarantine', run.get('source_id'),
                        run.get('country_code'), raw, tender, stamp, error=error)
            if tender is not None:
                # The canonical lead may be a newer or more authoritative
                # observation than this incoming replay. Re-materialize the
                # inbox ONLY from the accepted source revision, never from a
                # stale candidate that _store() correctly declined to replace.
                source_row=self.db.execute('SELECT raw_json FROM leads WHERE record_id=?',
                                           (rid,)).fetchone()
                effective=self.get_enriched(rid) or tender
                routed,_=self.effective_view(rid,now=now)
                accepted_raw_json=source_row[0] if source_row else _json(raw)
                self.db.execute('''INSERT INTO candidate_inbox
                  (record_id,source_id,state,raw_json,tender_json,updated_at)
                  VALUES (?,?,?,?,?,?)
                  ON CONFLICT(record_id) DO UPDATE SET
                    state=excluded.state, raw_json=excluded.raw_json,
                    tender_json=excluded.tender_json, updated_at=excluded.updated_at
                  WHERE candidate_inbox.raw_json!=excluded.raw_json
                     OR candidate_inbox.tender_json!=excluded.tender_json
                     OR candidate_inbox.state!=excluded.state''',
                  (rid,run.get('source_id'),routed['assessment']['decision'],
                   accepted_raw_json,_json(effective),effective['audit']['last_checked_at']))
                self.db.commit()
            count['received'] += 1
            count['valid' if tender else 'quarantined'] += 1
        return {'source_id':run.get('source_id'), 'run_status':run.get('run_status'),
                'stage_one_uri_normalized':stage_one_uri_normalized,
                'received':count['received'], 'valid':count['valid'],
                'quarantined':count['quarantined'], 'errors':errors,
                'retained_total':self.count()}

    def ingest_plan(self, plan: dict):
        from collectors.planning.models import validate
        validate(plan)
        # Platform project IDs don't enter TenderRecord; never auto-promote plans.
        rid = 'plan_' + str(plan['project_key'])
        return self._store(rid, 'planned_project',plan.get('source_id'),
                           plan.get('country_code'),plan,plan,
                           plan.get('fetched_at') or utcnow().isoformat())

    def ingest_plan_file(self, path):
        items = json.loads(Path(path).read_text(encoding='utf-8'))
        if isinstance(items,dict):
            items = items.get('projects', [])
        report=Counter()
        for plan in items:
            try:report[self.ingest_plan(plan)]+=1
            except Exception as exc:
                rid='plan_quarantine_'+_sha(plan)[:25]
                report[self._store(rid,'quarantine_plan',plan.get('source_id'),
                         plan.get('country_code'),plan,None,utcnow().isoformat(),
                         error=type(exc).__name__+': '+str(exc)[:350])]+=1
        return dict(report)

    def import_summary_csv(self, path, *, kind='tender'):
        """Restore prior audit inventories as unverified leads, never Active.

        The original CSV is a *report*, not a canonical CollectorRun. The raw
        fields are kept with tier=0 and cannot supersede a schema-valid record.
        """
        if kind not in {'tender','planned_project'}:
            raise ValueError('Unknown summary kind')
        counter=Counter()
        with open(path,encoding='utf-8-sig',newline='') as fh:
            for row in csv.DictReader(fh):
                rid=_str(row.get('record_id'))
                if not rid:
                    rid='summary_'+_sha(row)[:24]
                if kind=='planned_project':
                    rid = 'plan_' + rid.removeprefix('plan_')
                bucket='reported_plan' if kind=='planned_project' else 'reported_tender'
                record={'record_type':bucket,'record_id':rid,'source_report':str(Path(path).name),
                        'country':row.get('country') or row.get('country_code'),
                        'title_original':row.get('title_original'),
                        'official_url':row.get('direct_tender_url') or row.get('official_url'),
                        'source_id':row.get('source_id'),
                        'previous_report_route':row.get('route'),
                        'deadline_date_unverified':row.get('deadline_date'),
                        'contacts_unverified':row.get('contact_email'),
                        'raw_report_row':row}
                counter[self._store(rid,bucket,record['source_id'],record['country'],
                                     row,record,utcnow().isoformat(),tier=0)] += 1
        return dict(counter)

    def count(self):
        return self.db.execute('SELECT COUNT(*) FROM leads').fetchone()[0]

    def store_research(self, record_id, name, status, facts, evidence, *, now=None):
        item={'tool':name,'status':status,'facts':facts,'evidence':evidence,
              'model_facts_are_unverified':True}
        key=_sha(item)
        self.db.execute('''INSERT INTO research VALUES (?,?,?,?,?,?)
                        ON CONFLICT(record_id,evidence_hash) DO UPDATE SET researched_at=excluded.researched_at
                        WHERE excluded.tool_name='document_schedule' ''',
                        (record_id,key,(now or utcnow()).isoformat(),name,status,_json(item)))
        self.db.commit()
        return key

    def repair_legacy_official_uri_encoding(self, *, now=None):
        """Audited idempotent repair of historical CONTRATAR pipes in URI query.

        Original CollectorRun and old observations stay immutable. Strict JSON
        Schema and central semantic validation are required before replacing
        the normalized projection. This is not fresh procurement evidence.
        """
        from integration.official_uri import normalize_tender_urls
        now=now or utcnow()
        result={'reviewed':0,'repaired':0,'failed':[],'records':[]}
        items=self.db.execute("SELECT record_id,raw_json,canonical_json FROM leads WHERE kind='tender' AND canonical_json IS NOT NULL").fetchall()
        for rid,raw_text,canonical_text in items:
            original=json.loads(canonical_text)
            normalized=normalize_tender_urls(original)
            if normalized==original:
                continue
            result['reviewed']+=1
            try:
                require_schema(normalized,'tender.v1_1.schema.json')
                issues=semantic_errors(normalized,None,now=now)
                if issues:
                    raise ValueError('central validation: '+ '; '.join(issues[:3]))
                raw=json.loads(raw_text)
                revision=_sha({'kind':'tender','original':raw,'normalized':normalized})
                self.db.execute('''INSERT OR IGNORE INTO observations
                    (record_id,revision_hash,observed_at,raw_json,canonical_json,validation_error)
                    VALUES (?,?,?,?,?,?)''',
                    (rid,revision,now.isoformat(),raw_text,_json(normalized),
                     'uri_percent_encoding_migration_original_preserved'))
                self.db.execute('''UPDATE leads SET revision_hash=?,canonical_json=?
                                   WHERE record_id=?''',(revision,_json(normalized),rid))
                # Overlay evidence is source-revision scoped, so all previous
                # approvals must be reviewed again after URI normalization.
                self.db.execute('''UPDATE candidate_inbox SET raw_json=?,tender_json=?,state=?
                                   WHERE record_id=?''',
                    (raw_text,_json(normalized),normalized['assessment']['decision'],rid))
                self.db.commit()
                result['repaired']+=1
                result['records'].append({'record_id':rid,'transformation':'literal_pipe_to_%7C'})
            except (ValueError,KeyError,TypeError) as exc:
                self.db.rollback()
                result['failed'].append({'record_id':rid,'error_type':type(exc).__name__,
                                         'reason':str(exc)[:180]})
        return result

    def review_ai_facts(self, record_id, proposal, *, tool_evidence=None, model=None, now=None):
        # Persist exact-source-verifiable LLM suggestions, separately from source truth.
        from integration.evidence_enrichment import review_proposals, apply_review
        now=now or utcnow()
        if now.tzinfo is None:raise ValueError('now must be timezone-aware')
        row=self.db.execute('SELECT revision_hash,kind,canonical_json FROM leads WHERE record_id=?',
                            (record_id,)).fetchone()
        if not row or row[1]!='tender' or not row[2]:
            raise ValueError('Only schema-valid CollectorRun tender records can receive fact reviews')
        revision,_,original_json=row
        original=json.loads(original_json)
        review_hash=_sha({'revision':revision,'proposal':proposal,'evidence':tool_evidence})
        existing=self.db.execute('SELECT review_json,effective_json FROM fact_reviews WHERE record_id=? AND review_hash=?',(record_id,review_hash)).fetchone()
        if existing:
            old=json.loads(existing[0])
            return {'record_id':record_id,'accepted':len(old['accepted']),'rejected':old['rejected'],
                    'central_route_unchanged':True,'review_hash':review_hash,
                    'source_revision':revision,'effective_applied':existing[1] is not None,'replayed':True}
        # Review against already confirmed values, not a blank original that can overwrite them.
        current=self.get_enriched(record_id) or original
        reviewed=review_proposals(current,proposal,tool_evidence=tool_evidence,now=now)
        effective=None
        if reviewed['accepted']:
            try:effective=apply_review(current,reviewed,now=now)
            except (ValueError,KeyError,TypeError) as exc:
                reviewed['rejected'].append({'field':'accepted','reason':'central_validator_rejected',
                                             'error_type':type(exc).__name__})
                reviewed['accepted']=[]
        self.db.execute('''''''''INSERT OR IGNORE INTO fact_reviews
            (record_id,review_hash,source_revision,reviewed_at,model_name,
             proposal_json,evidence_json,review_json,effective_json)
            VALUES(?,?,?,?,?,?,?,?,?)''''''''',
            (record_id,review_hash,revision,now.isoformat(),model,
             _json(proposal),_json(tool_evidence or []),_json(reviewed),
             _json(effective) if effective else None))
        if effective:
            self.db.execute('''''''''UPDATE candidate_inbox SET tender_json=?,state=?
                 WHERE record_id=?''''''''',
                (_json(effective),original['assessment']['decision'],record_id))
        self.db.commit()
        self.refresh_route(record_id,now=now)
        return {'record_id':record_id,'accepted':len(reviewed['accepted']),
                'rejected':reviewed['rejected'],'central_route_unchanged':True,
                'review_hash':review_hash,'source_revision':revision,
                'effective_applied':effective is not None}

    def get_enriched(self, record_id):
        # Source revision scoped overlays never rewrite original CollectorRun JSON.
        row=self.db.execute('SELECT revision_hash,kind,canonical_json FROM leads WHERE record_id=?',
                            (record_id,)).fetchone()
        if not row or row[1]!='tender' or not row[2]:return None
        original=json.loads(row[2])
        # Each effective snapshot was validated and built on the preceding snapshot.
        # Rowid provides insertion order even when two reviews share a timestamp.
        # Do not revalidate historic proof against the wall clock on every read.
        effective=self.db.execute("""SELECT effective_json FROM fact_reviews
                WHERE record_id=? AND source_revision=? AND effective_json IS NOT NULL
                ORDER BY rowid DESC LIMIT 1""",(record_id,row[0])).fetchone()
        return json.loads(effective[0]) if effective else original

    def effective_view(self, record_id, *, now=None):
        """Current route, derived from latest trusted source review for this revision.
        get_enriched is the immutable evidence overlay, not a publication route.
        """
        from integration.effective_routing import current_projection
        original=self.get_enriched(record_id)
        if not original:return None,None
        row=self.db.execute('SELECT revision_hash,raw_json FROM leads WHERE record_id=?',(record_id,)).fetchone()
        latest=self.db.execute('''SELECT snapshot_json,outcome_json FROM temporal_reviews
                                  WHERE record_id=? AND source_revision=? ORDER BY reviewed_at DESC,rowid DESC LIMIT 1''',
                               (record_id,row[0])).fetchone()
        record,meta=current_projection(original,json.loads(latest[0]) if latest else None,now=now,raw=json.loads(row[1]) if row[1] else None)
        if latest:
            saved=json.loads(latest[1]);meta['last_review_at']=saved.get('checked_at')
            meta['source_error']=saved.get('source_error')
        return record,meta

    def refresh_route(self, record_id, *, now=None):
        # Inbox tender_json remains the evidence materialization; state is a
        # cached route. All consumers requiring current truth use effective_view.
        effective,_=self.effective_view(record_id,now=now)
        if effective is not None:
            self.db.execute('UPDATE candidate_inbox SET state=? WHERE record_id=?',
                            (effective['assessment']['decision'],record_id))
            self.db.commit()

    def review_current_deadline(self, record_id, tools, *, now=None):
        """Read-only Python tool capture; persist review, never let the LLM route."""
        from integration.temporal_reliability import capture_from_tools,check_deadline
        row=self.db.execute('SELECT raw_json,revision_hash FROM leads WHERE record_id=? AND kind=?',(record_id,'tender')).fetchone()
        if not row:raise ValueError('unknown tender')
        raw=json.loads(row[0]);record=self.get_enriched(record_id)
        tender_id=str(raw.get('source_tender_id') or '')
        if tools.tender!=record:raise ValueError('tool record mismatch')
        capture,error=capture_from_tools(tools,tender_id)
        now=now or utcnow()
        outcome=check_deadline(capture,tender_id=tender_id,official_url=record['source']['tender_url'],permitted=tools.policy.permitted,now=now)
        if error:outcome['source_error']=error
        outcome['source_revision']=row[1]
        # Separate trusted table: LLM research rows cannot grant current proof.
        self.db.execute('''INSERT OR REPLACE INTO temporal_reviews
                          VALUES (?,?,?,?,?)''',(record_id,row[1],now.astimezone(timezone.utc).isoformat(),_json(capture),_json(outcome)))
        self.db.commit()
        self.store_research(record_id,'deadline_reliability',outcome['decision'],outcome,[],now=now)
        self.refresh_route(record_id,now=now)
        return outcome

    def last_research(self, record_id):
        rows=self.db.execute('SELECT proposal_json FROM research WHERE record_id=? ORDER BY researched_at',
                             (record_id,)).fetchall()
        return [json.loads(x[0]) for x in rows]

    def get(self, record_id):
        row=self.db.execute('SELECT canonical_json FROM leads WHERE record_id=?',(record_id,)).fetchone()
        return json.loads(row[0]) if row and row[0] else None

    def _official_ais_scope(self, item, scope, raw):
        """Use a previously fetched source notice for the current record revision."""
        from agent.official_research import SourcePolicy
        from collectors.common.relevance import SUBSTATION_ASSET, norm
        from integration.sales_priority import scope_match

        if (scope['level'] == 'direct' or scope['category'] == 'ais_substation'
                or scope.get('explicit_exclusion') or item['central_decision'] == 'excluded'
                or not SUBSTATION_ASSET.search(norm(scope['subject']))):
            return scope
        result = self.db.execute("""SELECT r.proposal_json FROM research r JOIN leads l USING(record_id)
                WHERE r.record_id=? AND r.tool_name='official_notice_details' AND r.status='observed'
                  AND json_extract(r.proposal_json, '$.facts.source_revision')=l.revision_hash
                ORDER BY r.researched_at DESC, r.rowid DESC LIMIT 1""", (item['record_id'],)).fetchone()
        if result:
            details = json.loads(result[0])['facts']
            text = details.get('text')
            identifier = details.get('identifier')
            if (isinstance(text, str) and text and not details.get('error')
                    and (not identifier or identifier == raw.get('source_tender_id'))
                    and SourcePolicy.load(item['source_id']).permitted(details.get('url'))):
                updated = scope_match(item.get('title_original'), text)
                if updated['category'] == 'ais_substation':
                    return updated
        return scope

    def inventory(self, *, now: datetime | None = None, record_ids=None):
        from agent.portfolio import report_row
        from integration.sales_priority import annotate_row, scope_match
        now=now or utcnow()
        items=[]
        sql = '''SELECT record_id,kind,source_id,country,first_seen,last_seen,
                 raw_json,canonical_json,validation_error,
                 (SELECT proposal_json FROM research r WHERE r.record_id=leads.record_id
                  AND r.tool_name='document_schedule'
                  AND json_extract(r.proposal_json, '$.facts.source_revision')=leads.revision_hash
                  ORDER BY r.researched_at DESC, r.rowid DESC LIMIT 1)
                 FROM leads'''
        params = tuple(record_ids) if record_ids is not None else ()
        if record_ids is not None:
            if not params:return []
            sql += ' WHERE record_id IN (' + ','.join('?' for _ in params) + ')'
        for row in self.db.execute(sql + ' ORDER BY record_id', params):
            rid,kind,src,country,first,last,raw_text,canon_text,error,schedule_json=row
            raw=json.loads(raw_text) if raw_text else {}
            obj=json.loads(canon_text) if canon_text else {}
            if kind=='tender' and obj:
                obj,temporal=self.effective_view(rid,now=now)
                item=report_row(obj,raw)
                item['deadline_current_verified']=temporal['deadline_current_verified']
                item['deadline_current_reason']=temporal['reason']
                item['deadline_current_proof']=temporal.get('proof')
                item['prior_deadline']=temporal.get('prior_deadline')
                item['deadline_last_review_at']=temporal.get('last_review_at')
                item['deadline_source_error']=temporal.get('source_error')
                item['pipeline_bucket']=deadline_bucket(obj,now=now,raw=raw)
                item['deadline_evidence_verified']=_evidence(obj)
                hint=_source_deadline_evidence(raw,now=now)
                item['source_deadline_original']=raw.get('deadline_text')
                item['source_deadline_window_verified']=bool(hint and hint['source_proven'])
                # A sourced date can be displayed even when canonical
                # procurement.deadline_date is intentionally still unknown.
                # Never use display fields for Active eligibility/routing.
                schedule = json.loads(schedule_json).get("facts") if schedule_json else None
                item.update(deadline_display_fields(item, raw, temporal, schedule=schedule, now=now))
                item['central_decision']=obj['assessment']['decision']
                scope=scope_match(item.get('title_original'),item.get('description'))
                annotate_row(item,record=obj,raw=raw,now=now,scope=self._official_ais_scope(item,scope,raw))
            elif kind=='planned_project' and obj:
                item=report_row(obj,raw)
                item['pipeline_bucket']='planned_project'
                item['deadline_evidence_verified']=False
                item['central_decision']=None
                annotate_row(item,now=now)
            elif kind in ('reported_tender','reported_plan'):
                item={'record_id':rid,'record_type':kind,'country':country,
                    'source_id':src,'title_original':obj.get('title_original'),
                    'official_url':obj.get('official_url'),
                    'direct_tender_url':obj.get('official_url') if kind=='reported_tender' else None,
                    'bid_deadline':None, 'deadline_timezone':None,
                    'previous_report_route':obj.get('previous_report_route'),
                    'contacts':[], 'contact_needed':True,'contact_verified':False,
                    'pipeline_bucket':('planned_project_unverified' if kind=='reported_plan'
                                       else 'reported_only_requires_refresh'),
                    'not_an_open_tender':kind=='reported_plan',
                    'deadline_evidence_verified':False,'central_decision':None,
                    'opportunity_group_id':'source_report:'+rid}
                # Source report contact must not become verified contact. Keep
                # alongside the row for prioritization without changing status.
                if obj.get('contacts_unverified'):
                    item['unverified_report_email']=obj['contacts_unverified']
            else:
                item={'record_id':rid,'record_type':kind,'source_id':src,'country':country,
                      'title_original':raw.get('title_original'),
                      'official_url':raw.get('tender_url') or raw.get('listing_url'),
                      'direct_tender_url':raw.get('tender_url'),
                      'bid_deadline':None,'contacts':[],'contact_needed':True,
                      'pipeline_bucket':'quarantine_requires_review',
                      'deadline_evidence_verified':False,
                      'central_decision':None,'opportunity_group_id':'quarantine:'+rid}
            for key in ('official_url','direct_tender_url','official_source_url'):
                if key in item:item[key]=_public_url(item.get(key))
            public_page=brazil_public_tender_page(src,item.get('direct_tender_url'),raw)
            if public_page:
                item['official_page_url']=public_page
            for contact in item.get('contacts') or []:
                if isinstance(contact,dict) and 'evidence_url' in contact:
                    contact['evidence_url']=_public_url(contact.get('evidence_url'))
            item.update(first_seen=first,last_seen=last,source_id=src or item.get('source_id'),
                        validation_error=error)
            items.append(item)
        return items

    def snapshot(self, *, now: datetime | None = None):
        rows=self.inventory(now=now)
        by=Counter(r['pipeline_bucket'] for r in rows)
        priority={'future_bid_evidenced':0,'future_bid_source_verified':0,
                  'future_bid_unverified':1,'today_time_unverified':2,
                  'deadline_unknown':3,'reported_only_requires_refresh':4,
                  'planned_project':5,'planned_project_unverified':5,
                  'past_deadline_review':6,'history':7,'excluded':8}
        rows.sort(key=lambda r:(priority.get(r['pipeline_bucket'],9), r.get('bid_deadline') or r.get('deadline_display_date') or '9999-12-31',
                                r.get('country') or '',r.get('record_id') or ''))
        return {'generated_at':(now or utcnow()).isoformat(),
                'counts':dict(by),'total':len(rows),
                'sales_status_counts':dict(Counter(r.get('sales_status','review') for r in rows)),
                'actionable_future_bid_count':by['future_bid_evidenced']+by['future_bid_source_verified'],
                'source_native_future_bid_count':by['future_bid_source_verified'],
                'needs_verification_count':sum(by[k] for k in ['future_bid_unverified','today_time_unverified','deadline_unknown','reported_only_requires_refresh','past_deadline_review']),
                'planned_projects':by['planned_project']+by['planned_project_unverified'],
                'fully_sourced_planned_projects':by['planned_project'],
                'report_only_planned_projects':by['planned_project_unverified'],
                'contactless_retained':sum(not any(c.get('email') for c in r.get('contacts',[])) for r in rows),
                'rows':rows}

    def export(self, directory, *, now: datetime | None = None):
        directory=Path(directory);directory.mkdir(parents=True,exist_ok=True)
        snapshot=self.snapshot(now=now)
        # Re-materialize time-dependent inbox state on every export; never
        # alter stored evidence or the original source revision.
        self.db.executemany('UPDATE candidate_inbox SET state=? WHERE record_id=?',
                            [(r['central_decision'],r['record_id']) for r in snapshot['rows'] if r.get('record_type')=='tender'])
        self.db.commit()
        (directory/'all_candidates.json').write_text(json.dumps(snapshot,ensure_ascii=False,indent=2,default=str)+'\n',encoding='utf-8')
        cols=['record_id','record_type','country','source_id','title_original','direct_tender_url',
              'official_url','pipeline_bucket','central_decision','sales_status','commercial_scope','commercial_subject','sales_reason','bid_deadline','source_deadline_original',
              'source_deadline_window_verified','bid_deadline_time','deadline_timezone',
              'deadline_display_date','deadline_display_time','deadline_display_timezone',
              'deadline_display_timezone_type','deadline_display_origin',
              'deadline_display_current_verified','deadline_display_status',
              'deadline_evidence_verified','deadline_current_verified','deadline_current_reason','deadline_last_review_at','deadline_source_error','contact_email','contact_name','contact_phone',
              'contact_verified','contact_evidence_url','first_seen','last_seen']
        def write_csv(path,rows):
            with path.open('w',encoding='utf-8-sig',newline='') as fh:
                w=csv.DictWriter(fh,fieldnames=cols);w.writeheader()
                for row in rows:
                    contacts=row.get('contacts') or []
                    c=next((x for x in contacts if x.get('verified') and x.get('email')),
                           next((x for x in contacts if x.get('email')),contacts[0] if contacts else {}))
                    data={k:row.get(k) for k in cols}
                    data.update(contact_email=c.get('email') or row.get('unverified_report_email'),
                                contact_name=c.get('name'),contact_phone=c.get('phone'),
                                contact_verified=bool(c.get('verified')),
                                contact_evidence_url=c.get('evidence_url'))
                    w.writerow(data)
        write_csv(directory/'leads.csv',snapshot['rows'])
        public={k:v for k,v in snapshot.items() if k!='rows'}
        (directory/'summary.json').write_text(json.dumps(public,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
        views = {
            'future_deadlines': {'future_bid_evidenced','future_bid_source_verified','future_bid_unverified'},
            'needs_verification': {'today_time_unverified','deadline_unknown','reported_only_requires_refresh','quarantine_requires_review','past_deadline_review'},
            'future_projects': {'planned_project','planned_project_unverified'},
            'history': {'history'},
            'excluded': {'excluded'},
        }
        for name,buckets in views.items():
            data=[r for r in snapshot['rows'] if r['pipeline_bucket'] in buckets]
            (directory/(name+'.json')).write_text(json.dumps(data,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
            write_csv(directory/(name+'.csv'),data)
        return public
