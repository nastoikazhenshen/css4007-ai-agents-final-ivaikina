"""PNCP native current purchase and maintenance-history verification.

Official read-only integration API, manual v2.6:
https://pncp.gov.br/manual/pt-br/latest/singlehtml/index.html
Purchase status 1 means published, not by itself a currently open competition.
No synthetic dates, no inference from listing timestamps, no paid model.
"""
import hashlib,json,re
from datetime import datetime,timedelta,timezone
from zoneinfo import ZoneInfo
from agent.official_research import OfficialReader,ResearchBlocked
BASE='https://pncp.gov.br/api/pncp/v1/orgaos/'
ZONE=ZoneInfo('America/Sao_Paulo')

def identity(tender_id,url):
    m=re.fullmatch(r'(\d{14})-1-(\d{1,10})/(\d{4})',str(tender_id))
    if not m:return None
    cnpj,seq,year=m.groups()
    if not 2000<=int(year)<=2100 or int(seq)<=0:return None
    path=f'{cnpj}/compras/{year}/{int(seq)}'
    if url not in ('https://pncp.gov.br/api/consulta/v1/orgaos/'+path,BASE+path):return None
    return cnpj,int(year),int(seq),BASE+path

def capture(tender_id,url,policy,*,reader=None):
    key=identity(tender_id,url)
    out={'kind':'pncp_native','tender_id':tender_id,'url':url,'observations':[]}
    if not key:return out,'pncp_identity_unverified'
    own=reader is None;reader=reader or OfficialReader(policy,max_requests=5,max_bytes=3_000_000)
    def read(endpoint):
        result={'url':endpoint,'checked_at':None,'body':None,'sha256':None,'error':None}
        try:
            value=reader.get(endpoint);data=value['content']
            result.update(body=data.decode('utf-8'),sha256=hashlib.sha256(data).hexdigest(),
                          checked_at=datetime.now(timezone.utc).isoformat())
        except (ResearchBlocked,ValueError,UnicodeError) as exc:result['error']=str(exc)[:120]
        out['observations'].append(result);return result
    try:
        primary=read(key[3])
        if primary['error']:
            # The Consultation API exposes the current published schedule. Keep
            # restricted access, contradictory data, and partial history distinct.
            if primary['error'] in ('http_404','http_500','http_502','http_503','http_504','network_unavailable') and url!=key[3]:
                consultation=read(url)
                if not consultation['error']:
                    out['kind']='pncp_consultation'
                    return out,None
            return out,'pncp_current_record_unavailable'
        # Two bounded pages. Do not call a saturated page complete.
        for page in (1,2):
            endpoint=key[3]+f'/historico?pagina={page}&tamanhoPagina=100'
            obs=read(endpoint)
            if obs['error']:return out,'pncp_history_unavailable'
            try:rows=json.loads(obs['body'])
            except ValueError:return out,'pncp_history_schema'
            if not isinstance(rows,list):return out,'pncp_history_schema'
            if len(rows)<100:break
        else:return out,'pncp_history_page_budget'
        if read(key[3])['error']:return out,'pncp_current_record_recheck_unavailable'
        return out,None
    finally:
        if own:reader.client.close()

def check(snapshot,*,tender_id,official_url,permitted,now):
    result={'decision':'pending_verification','deadline':None,'proof':None,'reason':None,'schema_repaired':False,
            'checked_at':now.isoformat(),'never_auto_active':True}
    def pending(reason):return {**result,'reason':reason}
    key=identity(tender_id,official_url)
    if not key or snapshot.get('tender_id')!=tender_id or snapshot.get('url')!=official_url:return pending('wrong_tender_context')
    cnpj,year,seq,direct=key;obs=snapshot.get('observations')
    def checked(row,url):
        if not isinstance(row,dict) or row.get('url')!=url or not permitted(url) or row.get('error'):raise ValueError('pncp_source_unavailable')
        body=row.get('body')
        if not isinstance(body,str) or len(body)>3_000_000 or hashlib.sha256(body.encode()).hexdigest()!=row.get('sha256'):raise ValueError('pncp_integrity')
        stamp=datetime.fromisoformat(row['checked_at'])
        if not stamp.tzinfo or not timedelta(0)<=now-stamp<=timedelta(hours=48):raise ValueError('stale_evidence')
        return json.loads(body)
    def dt(v):
        if not isinstance(v,str) or not re.fullmatch(r'\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?',v):raise ValueError('pncp_timestamp_format')
        return datetime.fromisoformat(v).replace(tzinfo=ZONE)
    try:
        if snapshot.get('kind')=='pncp_consultation':
            if not isinstance(obs,list) or len(obs)!=2 or obs[0].get('url')!=direct or obs[0].get('error') not in (
                    'http_404','http_500','http_502','http_503','http_504','network_unavailable'):
                return pending('pncp_required_sources_missing')
            current=checked(obs[1],official_url)
            if not isinstance(current,dict) or current.get('numeroControlePNCP')!=tender_id or (
                    current.get('anoCompra'),current.get('sequencialCompra'),(current.get('orgaoEntidade') or {}).get('cnpj'))!=(year,seq,cnpj):
                return pending('wrong_tender_document')
            if type(current.get('situacaoCompraId')) is not int or current['situacaoCompraId']!=1 or current.get('existeResultado') is not False:
                return pending('pncp_not_published_or_suspended')
            subject=current.get('objetoCompra')
            if current.get('tipoInstrumentoConvocatorioId') not in (1,2) or not isinstance(subject,str) or not subject.strip():
                return pending('pncp_not_bid_instrument')
            opening=dt(current['dataAberturaProposta'])
            deadline=dt(current['dataEncerramentoProposta'])
            updated=dt(current.get('dataAtualizacaoGlobal') or current['dataAtualizacao'])
            if not opening<deadline or updated>now or deadline.second or deadline.microsecond:
                return pending('pncp_invalid_schedule')
            if opening>now:
                return pending('pncp_submissions_not_open')
            body=obs[1]['body']
            fields=re.findall(r'"dataEncerramentoProposta"\s*:\s*"([^"]+)"',body)
            if fields!=[current['dataEncerramentoProposta']]:
                return pending('pncp_ambiguous_deadline_field')
            return {**result,'decision':'eligible_for_business_validation' if deadline>now else 'history_candidate',
                    'reason':'pncp_consultation_window_verified','deadline':{'date':deadline.date().isoformat(),
                    'time':deadline.strftime('%H:%M'),'timezone':'America/Sao_Paulo'},
                    'proof':{'source_url':official_url,'document_id':tender_id,'location':'$.dataEncerramentoProposta',
                             'excerpt':re.search(r'"dataEncerramentoProposta"\s*:\s*"[^"]+"',body).group(),
                             'checked_at':obs[1]['checked_at'],'original_sha256':obs[1]['sha256'],
                             'status_excerpt':json.dumps({k:current[k] for k in ('situacaoCompraId','dataAberturaProposta','existeResultado')}),
                             'procurement_subject':subject.strip(),
                             'scope':'Current official PNCP Consultation API schedule'}}
        if not isinstance(obs,list) or not 3<=len(obs)<=4:return pending('pncp_required_sources_missing')
        first=checked(obs[0],direct);last=checked(obs[-1],direct)
        if first!=last:return pending('pncp_changed_during_review')
        if not isinstance(last,dict) or last.get('numeroControlePNCP')!=tender_id or last.get('anoCompra')!=year or last.get('sequencialCompra')!=seq or (last.get('orgaoEntidade') or {}).get('cnpj')!=cnpj:return pending('wrong_tender_document')
        # An unverified legal state or suspension cannot be converted into
        # History from a date or into Active from published status.
        if type(last.get('situacaoCompraId')) is not int or last['situacaoCompraId']!=1:return pending('pncp_not_published_or_suspended')
        if last.get('tipoInstrumentoConvocatorioId') not in (1,2):return pending('pncp_not_bid_instrument')
        opening=dt(last['dataAberturaProposta']);deadline=dt(last['dataEncerramentoProposta']);updated=dt(last['dataAtualizacao'])
        if not opening<deadline or updated>now or deadline.second or deadline.microsecond:return pending('pncp_invalid_schedule')
        events=[]
        for i,row in enumerate(obs[1:-1],1):
            page=checked(row,direct+f'/historico?pagina={i}&tamanhoPagina=100')
            if not isinstance(page,list) or len(page)>100:return pending('pncp_history_schema')
            if i<len(obs)-2 and len(page)!=100:return pending('pncp_history_pagination')
            if i==len(obs)-2 and len(page)>=100:return pending('pncp_history_incomplete')
            events.extend(page)
        if not events:return pending('pncp_history_empty')
        hashes=set();purchase=[]
        for event in events:
            if not isinstance(event,dict) or (event.get('compraOrgaoCnpj'),event.get('compraAno'),event.get('compraSequencial'))!=(cnpj,year,seq):return pending('wrong_tender_history')
            digest=hashlib.sha256(json.dumps(event,sort_keys=True,ensure_ascii=False).encode()).hexdigest()
            if digest in hashes:return pending('pncp_history_duplicate')
            hashes.add(digest)
            category=event.get('categoriaLogManutencao');op=event.get('tipoLogManutencao')
            if type(category) is not int or type(op) is not int or op not in (0,1,2):return pending('pncp_history_schema')
            at=dt(event['logManutencaoDataInclusao'])
            if at>now:return pending('pncp_history_future_event')
            if category==1:purchase.append((at,op))
            # A later document change cannot be assumed reflected in the
            # current schedule. Require separate document adjudication.
            if category==6 and at>updated:return pending('pncp_newer_document_requires_review')
        if not purchase or not any(op==0 for _,op in purchase):return pending('pncp_history_missing_creation')
        latest=max(at for at,_ in purchase)
        if any(op==2 for at,op in purchase if at==latest) or latest>updated:return pending('pncp_history_conflict')
        # Exact field substring, not a generated paraphrase. The manual defines
        # the source-local time as Brasília. Record identity/field via JSON path.
        body=obs[-1]['body']
        matches=re.findall(r'"dataEncerramentoProposta"\s*:\s*"([^"]+)"',body)
        if matches!=[last['dataEncerramentoProposta']]:return pending('pncp_ambiguous_deadline_field')
        literal=re.search(r'"dataEncerramentoProposta"\s*:\s*"[^"]+"',body).group()
        return {**result,'decision':'eligible_for_business_validation' if deadline>now else 'history_candidate',
                'reason':'pncp_current_published_schedule_verified','deadline':{'date':deadline.date().isoformat(),'time':deadline.strftime('%H:%M'),'timezone':'America/Sao_Paulo'},
                'proof':{'source_url':direct,'document_id':tender_id,'excerpt':literal,'location':'$.dataEncerramentoProposta',
                         'checked_at':obs[-1]['checked_at'],'original_sha256':obs[-1]['sha256'],
                         'history_hashes':[x['sha256'] for x in obs[1:-1]],'source_updated_at':last['dataAtualizacao'],
                         'status_code':last['situacaoCompraId'],'opening_date_original':last['dataAberturaProposta'],
                         'status_excerpt':json.dumps({'situacaoCompraId':last['situacaoCompraId'],'dataAberturaProposta':last['dataAberturaProposta']},ensure_ascii=False),
                         'scope':'PNCP current published schedule and maintenance history, not independent source-system status'}}
    except (ValueError,TypeError,KeyError,AttributeError,OverflowError):return pending('pncp_contract_or_source_unverified')
