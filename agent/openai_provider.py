"""Opt-in Responses API adapter for the existing BoundedOrchestrator.
No automatic retries, paid fallback, external tools or stored responses.
"""
import os,json,time,sqlite3,urllib.request,urllib.error,threading
from decimal import Decimal
from pathlib import Path
from .openrouter_client import Completion, MissingKey, ModelUnavailable, ProviderError

MODEL='gpt-6-luna'
# Conservative reservation includes long-context/cache-write pricing margin.
INPUT=Decimal('0.30')/1000000
OUTPUT=Decimal('0.90')/1000000
PRICING_URL='https://developers.openai.com/api/docs/models/gpt-6-luna'
PRICING_CHECKED='2026-12-06'

def reserved_input_tokens(n):
    # Live Responses tool-call envelope had +78 tokens versus input_tokens.
    # Reserve for protocol framing as well as measured input; never refund.
    return n+max(256,(n+3)//4)

def standard_cost(a,b,details):
    cached=details.get('cached_tokens',0)
    writes=details.get('cache_write_tokens',0)
    split=details.get('cache_write_tokens_details') or {}
    short=split.get('ttl_30m_tokens',0)
    long=split.get('ttl_12h_tokens',0)
    if any(type(x) is not int or x<0 for x in (cached,writes,short,long)) or cached+writes>a or short+long>writes:
        raise ProviderError('OpenAI invalid cached token usage')
    # Unknown cache-write TTL is conservatively priced as the higher tier.
    long+=writes-short-long
    return float((Decimal(a-cached-writes)*Decimal('0.10')+Decimal(cached)*Decimal('0.01')+Decimal(short)*Decimal('0.125')+Decimal(long)*Decimal('0.25')+Decimal(b)*Decimal('0.50'))/1000000)

class Budget:
    def __init__(self,path,limit='1.00',*,record_id=None,record_limit=None):
        self.limit=Decimal(str(limit))
        if not self.limit.is_finite() or not 0<self.limit<=5:raise ValueError('Budget must be within $5')
        self.record_id=record_id
        self.record_limit=Decimal(str(record_limit)) if record_limit is not None else None
        if self.record_limit is not None and (not self.record_limit.is_finite() or not 0<self.record_limit<=self.limit):
            raise ValueError('Invalid per-record budget')
        Path(path).parent.mkdir(parents=True,exist_ok=True)
        self.lock=threading.RLock()
        self.db=sqlite3.connect(path,timeout=20,check_same_thread=False)
        self.db.execute('CREATE TABLE IF NOT EXISTS paid_reservations(id INTEGER PRIMARY KEY, micros INTEGER NOT NULL)')
        self.db.execute('CREATE TABLE IF NOT EXISTS paid_budget_stop(reason TEXT NOT NULL)')
        with self.db:
            self.db.execute('BEGIN IMMEDIATE')
            if not any(row[1]=='record_id' for row in self.db.execute('PRAGMA table_info(paid_reservations)')):
                self.db.execute('ALTER TABLE paid_reservations ADD COLUMN record_id TEXT')
            self.db.execute('CREATE INDEX IF NOT EXISTS paid_reservations_record ON paid_reservations(record_id)')
        self.db.commit()
    def halt(self,reason):
        with self.lock, self.db:self.db.execute('INSERT INTO paid_budget_stop VALUES (?)',(reason,))
    def stopped(self):
        with self.lock:
            return self.db.execute('SELECT reason FROM paid_budget_stop LIMIT 1').fetchone()
    def reserve(self,amount):
        if not amount.is_finite() or amount<=0:raise ValueError('Reservation must be positive and finite')
        micros=int((amount*1000000).to_integral_value(rounding='ROUND_CEILING'))
        with self.lock, self.db:
            self.db.execute('BEGIN IMMEDIATE')
            if self.stopped():raise ProviderError('paid_budget_stopped')
            spent=self.db.execute('SELECT COALESCE(SUM(micros),0) FROM paid_reservations').fetchone()[0]
            if Decimal(spent+micros)/1000000>self.limit:raise ProviderError('paid_budget_exhausted')
            if self.record_limit is not None:
                if not self.record_id:raise ProviderError('paid_budget_record_required')
                used=self.db.execute('SELECT COALESCE(SUM(micros),0) FROM paid_reservations WHERE record_id=?',(self.record_id,)).fetchone()[0]
                if Decimal(used+micros)/1000000>self.record_limit:raise ProviderError('paid_tender_budget_exhausted')
            self.db.execute('INSERT INTO paid_reservations(micros,record_id) VALUES (?,?)',(micros,self.record_id))
        # Never refund unknown/failed requests; persistent conservative cap.
        return micros/1000000

def responses_input(messages):
    result=[]
    for m in messages:
        role=m['role']; content=m.get('content') or ''
        if role=='tool':
            result.append({'type':'function_call_output','call_id':m['tool_call_id'],'output':content});continue
        if role=='assistant':
            if content:result.append({'role':'assistant','content':content})
            for call in m.get('tool_calls',[]):
                f=call['function'];result.append({'type':'function_call','call_id':call['id'],'name':f['name'],'arguments':f['arguments']})
            continue
        if isinstance(content,list):
            content=[{'type':'input_image','image_url':p['image_url']['url'],'detail':'auto'} if p['type']=='image_url' else {'type':'input_text','text':p['text']} for p in content]
        result.append({'role':role,'content':content})
    return result

class OpenAIProvider:
    supports_finalization=True
    supports_bounded_completion=True
    supports_response_schema=True

    def __init__(self,budget,*,enabled=False,api_key=None,timeout=40):
        self.budget=budget;self.enabled=enabled
        self.key=os.getenv('OPENAI_API_KEY') if api_key is None else api_key
        self.timeout=timeout;self.ledger=[]
    def check_available(self):
        if not self.enabled:raise ModelUnavailable('Explicit Luna opt-in required')
        if not self.key:raise MissingKey('OPENAI_API_KEY is not configured')
        req=urllib.request.Request('https://api.openai.com/v1/models/'+MODEL,headers={'Authorization':'Bearer '+self.key})
        try:
            with urllib.request.urlopen(req,timeout=self.timeout) as res:obj=json.loads(res.read(100000))
        except urllib.error.HTTPError as e:raise ProviderError('OpenAI model HTTP '+str(e.code)) from None
        except (OSError,ValueError):raise ProviderError('OpenAI model availability unavailable') from None
        if obj.get('id')!=MODEL:raise ModelUnavailable('Exact Luna model unavailable')
        return {'model':MODEL,'pricing_url':PRICING_URL,'pricing_checked':PRICING_CHECKED}
    def _post(self,endpoint,payload):
        req=urllib.request.Request('https://api.openai.com/v1/responses'+endpoint,data=json.dumps(payload).encode(),headers={'Authorization':'Bearer '+self.key,'Content-Type':'application/json'},method='POST')
        try:
            with urllib.request.urlopen(req,timeout=self.timeout) as response:return json.loads(response.read(5000000))
        except urllib.error.HTTPError as e:raise ProviderError('OpenAI HTTP '+str(e.code)) from None
        except (OSError,ValueError):raise ProviderError('OpenAI response unavailable') from None
    def complete(self,model,messages,*,tools=None,max_tokens=800,image=False,remaining_tokens=None,wall_deadline=None,response_schema=None):
        def bounded_post(endpoint,payload):
            if wall_deadline is None:return self._post(endpoint,payload)
            left=wall_deadline-time.monotonic()
            if left<=0:raise ProviderError('wall_time_budget_exhausted')
            timeout=self.timeout
            try:
                self.timeout=min(timeout,left)
                return self._post(endpoint,payload)
            finally:self.timeout=timeout
        if not self.enabled or model!=MODEL:raise ModelUnavailable('Explicit Luna opt-in required')
        if not self.key:raise MissingKey('OPENAI_API_KEY is not configured')
        if self.budget.stopped():raise ProviderError('paid_budget_stopped')
        if not 16<=max_tokens<=4096:raise ProviderError('output_budget_invalid')
        inp=responses_input(messages)
        specs=[{'type':'function',**t['function'],'strict':False} for t in (tools or [])]
        base={'model':MODEL,'input':inp,'tools':specs}
        if not tools and response_schema:
            base['text']={'format':{'type':'json_schema','name':'tender_final','strict':True,'schema':response_schema}}
        elif not tools and any('JSON' in str(m.get('content','')) for m in messages):
            base['text']={'format':{'type':'json_object'}}
        n=bounded_post('/input_tokens',base).get('input_tokens')
        if type(n) is not int or not 0<n<=100000:raise ProviderError('input_token_count_unavailable_or_too_large')
        ceiling=reserved_input_tokens(n)
        if remaining_tokens is not None:
            max_tokens=min(max_tokens,remaining_tokens-ceiling)
            if max_tokens<16:raise ProviderError('token_preflight_limit')
        if wall_deadline is not None and wall_deadline<=time.monotonic():raise ProviderError('wall_time_budget_exhausted')
        reserved=self.budget.reserve(ceiling*INPUT+max_tokens*OUTPUT)
        entry={'provider':'openai','model':MODEL,'input_tokens_preflight':n,'reserved_input_tokens':ceiling,'reserved_usd':reserved,'status':'reserved','image_inputs':sum(p.get('type')=='input_image' for m in inp if isinstance(m.get('content'),list) for p in m['content'])}
        self.ledger.append(entry)
        start=time.monotonic()
        try:
            data=bounded_post('',{**base,'store':False,'service_tier':'default','reasoning':{'effort':'none'},'max_output_tokens':max_tokens,'parallel_tool_calls':False})
        except Exception:
            entry['status']='request_failed_usage_unknown'
            self.budget.halt('request_failed_usage_unknown')
            raise
        usage=data.get('usage') or {}; a=usage.get('input_tokens');b=usage.get('output_tokens')
        if type(a) is not int or type(b) is not int or min(a,b)<0:
            entry['status']='usage_unknown'
            self.budget.halt('usage_unknown')
            raise ProviderError('OpenAI usage missing')
        details=usage.get('input_tokens_details') or {}
        try:cost=standard_cost(a,b,details)
        except ProviderError:
            self.budget.halt('invalid_cached_usage')
            raise
        entry.update(status=data.get('status'),input_tokens=a,output_tokens=b,input_token_details=usage.get('input_tokens_details'),output_token_details=usage.get('output_tokens_details'),estimated_standard_usd=cost,invoice_verified=False,pricing_checked=PRICING_CHECKED)
        entry['safe_upper_cost_usd']=float(Decimal(a)*INPUT+Decimal(b)*OUTPUT)
        entry['input_preflight_delta']=a-n
        if a>ceiling or b>max_tokens or entry['safe_upper_cost_usd']>reserved:
            self.budget.halt('usage_exceeded_reservation')
            raise ProviderError('usage exceeded reservation assumptions')
        calls=[];texts=[]
        for item in data.get('output',[]):
            if item.get('type')=='function_call':
                calls.append({'id':item['call_id'],'type':'function','function':{'name':item['name'],'arguments':item['arguments']}})
            if item.get('type')=='message':
                texts.extend(p['text'] for p in item.get('content',[]) if p.get('type')=='output_text')
        if data.get('model') not in (None,MODEL):
            self.budget.halt('unexpected_model')
            raise ProviderError('Unexpected response model')
        if data.get('status')!='completed':raise ProviderError('OpenAI completion incomplete')
        return Completion(MODEL,{'content':'\n'.join(texts),'tool_calls':calls},'stop',{'prompt_tokens':a,'completion_tokens':b,'total_tokens':a+b},cost,time.monotonic()-start,data.get('id'))
