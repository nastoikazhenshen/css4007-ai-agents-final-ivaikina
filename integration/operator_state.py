"""Durable local operator metadata, independent of canonical tender routing."""
from datetime import datetime,timezone

def storage_id(row):
    return 'plan_'+row['record_id'] if row.get('record_type')=='planned_project' else row['record_id']

def attach_state(db,rows):
    if not rows or not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='operator_state'").fetchone():return
    has_paid = any(c[1] == 'paid_attempt_revision' for c in db.execute('PRAGMA table_info(operator_state)'))
    paid_revision = 's.paid_attempt_revision' if has_paid else 'NULL'
    for i in range(0,len(rows),500):
        batch=rows[i:i+500]
        ids=[storage_id(row) for row in batch]
        q=','.join('?' for _ in ids)
        found={x[0]:x[1:] for x in db.execute("SELECT s.record_id,s.viewed_at,s.shortlisted,s.attempt_revision,l.revision_hash,"+paid_revision+" FROM operator_state s JOIN leads l ON l.record_id=s.record_id WHERE s.record_id IN ("+q+")",ids)}
        for row in batch:
            item=found.get(storage_id(row))
            if item:
                viewed,selected,attempt,rev,paid=item
                row.update(viewed_at=viewed,shortlisted=bool(selected),card_attempted=bool(attempt and attempt==rev), card_paid_attempted=bool(paid and paid==rev))

def update_state(db,row,*,viewed=False,shortlisted=None,attempt=False,paid=False):
    rid=storage_id(row)
    with db:
        db.execute('CREATE TABLE IF NOT EXISTS operator_state(record_id TEXT PRIMARY KEY,viewed_at TEXT,shortlisted INTEGER NOT NULL DEFAULT 0,attempt_revision TEXT)')
        db.execute('INSERT OR IGNORE INTO operator_state(record_id) VALUES (?)',(rid,))
        if viewed:db.execute('UPDATE operator_state SET viewed_at=COALESCE(viewed_at,?) WHERE record_id=?',(datetime.now(timezone.utc).isoformat(),rid))
        if shortlisted is not None:db.execute('UPDATE operator_state SET shortlisted=? WHERE record_id=?',(int(shortlisted),rid))
        if attempt:
            db.execute('UPDATE operator_state SET attempt_revision=(SELECT revision_hash FROM leads WHERE record_id=?) WHERE record_id=?',(rid,rid))
            if paid:
                if not any(c[1] == 'paid_attempt_revision' for c in db.execute('PRAGMA table_info(operator_state)')):
                    db.execute('ALTER TABLE operator_state ADD COLUMN paid_attempt_revision TEXT')
                db.execute('UPDATE operator_state SET paid_attempt_revision=attempt_revision WHERE record_id=?',(rid,))
    attach_state(db,[row])
    return {k:row.get(k) for k in ('viewed_at','shortlisted','card_attempted','card_paid_attempted')}
