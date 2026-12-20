"""Restartable API pagination: raw pages first, all rows cached before relevance screening."""
import hashlib,json
from dataclasses import dataclass
from .runtime import SourceError,allowed,utc,safe_url

@dataclass
class Page:
    rows:list
    next_url:str|None
    total:int|None=None

class Pager:
    def __init__(self,fetch,scope,initial,parse,identity,*,max_pages=None,resume=False,loader=None,allow_overlap=False,allow_changing_total=False):
        self.fetch=fetch;self.loader=loader or fetch.json;self.scope=scope;self.initial=initial;self.parse=parse;self.identity=identity;self.max_pages=max_pages;self.resume=resume
        self.complete=False;self.error=None;self.pages=0;self.requests=0;self.total=None;self.rows=[];self.next_url=initial
        self.allow_overlap=allow_overlap;self.overlap_rows=0;self.received_rows=0
        self.allow_changing_total=allow_changing_total;self.totals_seen=[]
    def collect(self):
        db=self.fetch.state.db
        db.execute('CREATE TABLE IF NOT EXISTS page_rows(scope TEXT,id TEXT,payload TEXT,observed TEXT,PRIMARY KEY(scope,id))')
        saved=self.fetch.state.checkpoint(self.scope) if self.resume else None
        if saved and not saved.get('complete'):
            self.next_url=saved['next_url'];seen=set(saved.get('seen',[]));first_total=saved.get('total');received=saved.get('received',0)
            self.overlap_rows=saved.get('overlap_rows',0)
            self.totals_seen=saved.get('totals_seen',[first_total] if first_total is not None else [])
        else:
            with db:db.execute('DELETE FROM page_rows WHERE scope=?',(self.scope,))
            seen=set();first_total=None;received=0
        try:
            while self.next_url:
                if self.max_pages is not None and self.pages>=self.max_pages:
                    self.error=SourceError('Explicit page budget reached; resume checkpoint preserved','other',True);break
                current=self.next_url;self.requests+=1;obj=self.loader(current);page=self.parse(obj,current)
                if not isinstance(page.rows,list) or not all(isinstance(row,dict) for row in page.rows):raise SourceError('Rows must be an array of objects','parse_error')
                ids=[self.identity(x) for x in page.rows]
                if any(not x for x in ids) or not self.allow_overlap and len(set(ids))!=len(ids):raise SourceError('Missing or duplicate source IDs in page','parse_error')
                digest=hashlib.sha256(json.dumps(ids).encode()).hexdigest()
                if ids and digest in seen:raise SourceError('Repeated page detected','parse_error')
                if first_total is None:first_total=page.total
                elif page.total is not None and page.total!=first_total and not self.allow_changing_total:raise SourceError('Source total changed during scan; restart required','parse_error')
                if page.total is not None and page.total not in self.totals_seen:self.totals_seen.append(page.total)
                if not page.rows and page.next_url:raise SourceError('Empty page with nonterminal next link','parse_error')
                observed=utc()
                new_rows=0
                with db:
                    for row,key in zip(page.rows,ids):
                        old=db.execute('SELECT 1 FROM page_rows WHERE scope=? AND id=?',(self.scope,key)).fetchone()
                        if old:
                            if not self.allow_overlap:raise SourceError('Repeated record across pages; completeness not proven','parse_error')
                            self.overlap_rows+=1
                        else:new_rows+=1
                        db.execute('INSERT OR REPLACE INTO page_rows VALUES (?,?,?,?)',(self.scope,key,json.dumps(row,ensure_ascii=False),observed))
                if ids and not new_rows:raise SourceError('Page supplied no new record IDs; pagination stopped without a completeness claim','parse_error')
                seen.add(digest);received+=len(page.rows);self.pages+=1
                if page.next_url and not allowed(page.next_url,self.fetch.config['approved_hosts']):raise SourceError('Unsafe next link','auth_required')
                self.next_url=page.next_url
                self.fetch.state.checkpoint(self.scope,dict(next_url=safe_url(self.next_url) if self.next_url else None,seen=sorted(seen),total=first_total,received=received,overlap_rows=self.overlap_rows,totals_seen=self.totals_seen,complete=False))
            if self.error is None:
                count=db.execute('SELECT count(*) FROM page_rows WHERE scope=?',(self.scope,)).fetchone()[0]
                if len(self.totals_seen)>1:raise SourceError(f'Source total changed during scan: {self.totals_seen}; exhausted published pages and retained {count} unique records; completeness is unproven','parse_error')
                if first_total is not None and count!=first_total:raise SourceError(f'total_count mismatch: {count} vs {first_total}','parse_error')
                if self.overlap_rows:raise SourceError(f'Pagination exhausted with {self.overlap_rows} overlapping records; unique rows retained but source completeness is unproven','parse_error')
                self.complete=True
                self.fetch.state.checkpoint(self.scope,dict(next_url=None,seen=sorted(seen),total=first_total,received=received,totals_seen=self.totals_seen,complete=True))
        except (SourceError,TypeError,KeyError,ValueError) as e:
            self.error=e if isinstance(e,SourceError) else SourceError('Invalid page schema: '+type(e).__name__,'parse_error')
        self.total=first_total
        self.received_rows=received
        self.rows=[(json.loads(row),observed) for row,observed in db.execute('SELECT payload,observed FROM page_rows WHERE scope=? ORDER BY rowid',(self.scope,))]
        return self
