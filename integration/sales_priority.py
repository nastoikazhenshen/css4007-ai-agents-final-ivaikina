"""Commercial visibility is independent of optional contacts.

The strict central Active route remains a current verified procurement state.
A published relevant/adjacent lead is actionable for research, not a promise
that amendments or the submission portal have been checked.
"""
from datetime import datetime, timedelta, timezone
import re
import hashlib
import json
import unicodedata
from urllib.parse import urlsplit

from agent.official_research import SourcePolicy
from collectors.common.relevance import (
    BIRD_PROTECTION, EXPLICIT_AERIAL_LINE, LINE_WORK, NETWORK_WORK, SUBSTATION_ASSET,
    air_insulated_substation_project, assess, explicit_exclusion, norm as scope_norm, project_scope,
)
from integration.deadline_display import source_deadline_parts

def norm(s):
    return ''.join(c for c in unicodedata.normalize('NFKD', (s or '').casefold().replace('ı','i'))
                   if "\u0e00" <= c <= "\u0e7f" or not unicodedata.combining(c))

def scope_text(title, description=None):
    """Use the procurement subject, not the utility name or boilerplate."""
    title=title or ''
    d=description or ''
    if re.fullmatch(r'(?:COMISION FEDERAL DE ELECTRICIDAD|CFE[^:]*?)\s*-\s*REF:\d+', title, re.I):
        ids=set(re.findall(r'CFE-[A-Z0-9-]{10,}',d,re.I))
        if len(ids)==1:
            m=re.search(r'Descripci[oó]n del Concurso:\s*(.+?)\s+Fecha de publicaci[oó]n',d,re.I)
            if not m:
                m=re.search(r'para la contrataci[oó]n de (?:los trabajos de (?:la )?|(?:el )?proyecto )(.+?)\.\s+Los interesados',d,re.I)
            if not m:
                m=re.search(re.escape(next(iter(ids)))+r'\s+(.+?)\s+Fecha de publicaci[oó]n',d,re.I)
            if m and 5<=len(m[1])<=1500:return m[1].strip()
    return title

NEG=re.compile(r'\b(?:underground|subterrane\w*|sktt|kabel bawah tanah|submarine|submarin\w*|power line conditioner|conditioner,?\s*power line|ground patrol|vegetation|tree trimming|pemangkasan pohon|pembersihan tapak|routine maintenance|preventive maintenance|consultori[aa]|consultant|supervision|railway|railroad|ferroviari\w*|caf[eé]|software|saas|water treatment|tratamiento de agua|transformador\w*|transformers?|shunt reactors?|photovoltaic|fotovoltaic\w*|turbina\w*|cctv|monitoring baterai)\b')
OHL=re.compile(r'\b(?:overhead\s+(?:(?:electric(?:al)?|transmission|distribution|power)\s+)*lines?|ohl|sutt|sutet|saluran udara|havai\s+(?:hat|enerji)|enerji\s+(?:iletim|nakil)\s+hat\w*|eih|(?:linha|linea)s?\s+aereas?)\b|สายส่งอากาศ|สายจำหน่ายอากาศ')
LINE=re.compile(r'\b(?:transmission\s+lines?|distribution\s+lines?|power\s+lines?|(?:linha|linea)s?\s+(?:de\s+)?(?:transmissao|transmision|distribuicao|distribucion)|redes?\s+(?:de\s+)?distribu(?:icao|cion)\s+(?:de\s+)?energia\s+ele(?:trica|ctrica)|jaringan\s+(?:transmisi|distribusi)|jaringan tegangan menengah)\b')
INS=re.compile(r'\b(?:(?:glass|porcelain|ceramic|suspension|disc|strain|pin|anti[ -]?fog)\s+insulators?|insulators?\s+(?:for|class|suspension|strain|pin|disc|[0-9])|(?:isolator|isolador|aislador|izolator)\w*\s+(?:anti[ -]?fog|de vidrio|de vidro|de suspension|de suspensao|[0-9]+))\b|ลูกถ้วยแขวน|ลูกถ้วยแรงดึง|ลูกถ้วยขนาด')
HARDWARE=re.compile(r'\b(?:line fittings|transmission line hardware|herrajes\s+(?:electricos|para\s+lineas)|ferragens?\s+(?:para|de)\s+(?:linhas|redes)|suspension clamps?|strain clamps?|grapas?\s+de\s+(?:suspension|anclaje)|grampo\w*\s+de\s+(?:suspensao|ancoragem)|aski klemensi|gergi klemensi|rantai isolator|izolator zinciri|(?:opgw|opwg))\b|อุปกรณ์สายยึดโยง')
GENERIC_GRID=re.compile(r'\b(?:substations?|subestac\w*|gardu induk|grid\s+(?:upgrade|expansion|modernization)|transmission\s+investment\s+plan|electrification|eletrificacao|electrificacion|iletim tesisleri|jtm)\b')
DISTRIBUTION_SYSTEM=re.compile(r'\bsistemas? de distribucion primaria\b')

def distribution_work(text):
    return bool(DISTRIBUTION_SYSTEM.search(text) and NETWORK_WORK.search(text) and 'suministro electrico' in text)

def scope_match(title, description=None, *, planned=False):
    subject=scope_text(title,description)
    normalized_subject=scope_norm(subject)
    text=normalized_subject.replace(',', ' ')
    if not text:return {'level':'review','category':None,'subject':subject}
    if reason := explicit_exclusion(text):
        return {'level':'out_of_scope','category':None,'subject':subject,'explicit_exclusion':reason}
    # Do not classify an unrelated procurement from a footer or parent programme.
    if NEG.search(text) and not (OHL.search(text) and LINE_WORK.search(text) and not re.search(r'patrol|vegetation|pemangkasan|pembersihan|consultor|consultant|supervision',text)):
        return {'level':'out_of_scope','category':None,'subject':subject}
    if INS.search(text):return {'level':'direct','category':'insulators','subject':subject}
    if HARDWARE.search(text):return {'level':'direct','category':'line_fittings','subject':subject}
    signal = project_scope(text)
    if (OHL.search(text) or EXPLICIT_AERIAL_LINE.search(text)) and (LINE_WORK.search(text) or planned):
        return {'level':'direct','category':'overhead_line','subject':subject}
    if SUBSTATION_ASSET.search(text) and air_insulated_substation_project(normalized_subject, scope_norm(description)):
        return {'level':'adjacent','category':'ais_substation','subject':subject}
    if planned and re.search(r'\b(?:linea|linha|line|tl\d+)\b',text) and (re.search(r'\b\d{2,3}\s*kv\b',text) or LINE_WORK.search(text)):
        return {'level':'direct','category':'grid_project','subject':subject}
    if signal or LINE.search(text) and LINE_WORK.search(text) or distribution_work(text):
        return {'level':'adjacent','category':'grid_project','subject':subject}
    if description and 'REF:' not in subject.upper():
        for clause in re.split(r'(?<=[.!?;])\s+|[\r\n]+', description):
            if not 5 <= len(clause) <= 1500:
                continue
            clause_text = scope_norm(clause)
            if not NEG.search(clause_text) and (project_scope(clause_text) or distribution_work(clause_text)):
                return {'level':'adjacent','category':'grid_project','subject':subject}
    if OHL.search(text) or LINE.search(text) or GENERIC_GRID.search(text) or BIRD_PROTECTION.search(text):
        return {'level':'review','category':'grid_project','subject':subject}
    if assess(subject,description)['verdict'] in ('relevant','needs_documents'):
        return {'level':'review','category':'grid_project','subject':subject}
    return {'level':'review' if not subject or 'REF:' in subject else 'out_of_scope','category':None,'subject':subject}

def _stamp(value):
    try:
        d=datetime.fromisoformat(str(value).replace('Z','+00:00'))
        return d if d.tzinfo else None
    except (ValueError,TypeError):return None

def fresh(value,now):
    stamp=_stamp(value)
    return stamp is not None and timedelta(0)<=now-stamp<=timedelta(hours=48)

def approved_capture(record,raw,now):
    s=record.get('source') or {}
    p=record.get('project') or {}
    url=s.get('tender_url')
    # Strict binding to validated CollectorRun notice, not a reported CSV row.
    if not isinstance(raw,dict) or not url or raw.get('tender_url')!=url or not raw.get('source_tender_id'):
        return False
    if p.get('title')!=raw.get('title_original') or p.get('description')!=raw.get('description_original'):
        return False
    policy=SourcePolicy.load(s.get('source_id') or '')
    return policy.permitted(url) and policy.country_code==p.get('country_code') and fresh(raw.get('fetched_at'),now)

def _future_date(value,now):
    try:
        if not isinstance(value,str):return False
        d=datetime.fromisoformat(value.replace('Z','+00:00'))
        # Unknown time/zone: require even the earliest possible UTC instant.
        return (d.astimezone(timezone.utc) if d.tzinfo else (d-timedelta(hours=14)).replace(tzinfo=timezone.utc))>now
    except (ValueError,TypeError):return False

def published_submission(raw, source_id, now):
    """Source-specific, explicit bid deadline (never registration or a guessed date)."""
    raw=raw or {}; payload=raw.get('raw_payload') or {}
    deadline=raw.get('deadline_text')
    if not deadline or not _future_date(deadline,now):return False
    if source_id=='mx_sidof':
        detail=payload.get('verified_detail') or {}
        label=payload.get('deadline_label_original')
        if not (str(detail.get('codNota'))==str(raw.get('source_tender_id')) and
                len(payload.get('discovered_contest_ids') or [])==1 and
                isinstance(label,str) and label in (raw.get('description_original') or '') and
                fresh(payload.get('detail_checked_at'),now)):return False
        m=re.search(r'L[ií]mite para presentaci[oó]n de ofertas:\s*(\d{1,2}/\d{1,2}/\d{4}),?\s*(\d{1,2}:\d{2})',label,re.I)
        try:
            if m:return datetime.strptime(m[1]+' '+m[2],'%d/%m/%Y %H:%M')==datetime.fromisoformat(deadline)
            m=re.search(r'Presentaci[oó]n de Ofertas y Apertura de Ofertas T[eé]cnicas:\s*(\d{1,2})\s+de\s+(\w+)\s+de\s+(\d{4})\s+(\d{1,2}:\d{2})',label,re.I)
            months=['enero','febrero','marzo','abril','mayo','junio','julio','agosto','septiembre','octubre','noviembre','diciembre']
            return bool(m and datetime.strptime(f'{m[3]}-{months.index(m[2].lower())+1:02d}-{int(m[1]):02d} {m[4]}','%Y-%m-%d %H:%M')==datetime.fromisoformat(deadline))
        except (ValueError,TypeError):return False
    if source_id in ('br_pncp','br_compras'):
        r=payload.get('source_record') or {}
        from integration.pncp_temporal import identity
        return bool(identity(raw.get('source_tender_id'),raw.get('tender_url')) and
                    r.get('numeroControlePNCP')==raw.get('source_tender_id') and
                    r.get('dataEncerramentoProposta')==deadline and
                    r.get('situacaoCompraId')==1 and
                    fresh(raw.get('fetched_at'),now))
    verification=payload.get('verification') or {}
    return bool(verification.get('submission_window_verified_open') is True and
                verification.get('proof_url')==raw.get('tender_url') and
                fresh(verification.get('checked_at'),now))


def native_current_window(record, raw, now):
    """Authoritative status + submission schedule on a fresh official API row.
    This is not an exhaustive independent amendment review. Never use on a
    generic gazette publication or after a later contradictory temporal check.
    """
    if not approved_capture(record,raw,now):return None
    source=record['source']['source_id'];url=record['source']['tender_url']
    if record['source']['source_url']==url:return None
    if record['procurement'].get('status') in ('cancelled','closed','awarded'):return None
    payload=raw.get('raw_payload') or {}
    r=payload.get('source_record') or {}
    checked_at=raw['fetched_at']
    identifier=raw.get('source_tender_id');deadline=raw.get('deadline_text')
    try:
        if source in ('br_pncp','br_compras'):
            from integration.pncp_temporal import identity,ZONE
            key=identity(identifier,url)
            if not key:return None
            if source=='br_compras':
                r=payload.get('verified_detail') or {}
                checked_at=payload.get('detail_checked_at')
                if payload.get('detail_url')!=url or not fresh(checked_at,now):return None
                if ((r.get('orgaoEntidade') or {}).get('cnpj'),r.get('anoCompra'),r.get('sequencialCompra'))!=key[:3]:return None
                if r.get('existeResultado') is not False:return None
            if r.get('numeroControlePNCP')!=identifier or r.get('existeResultado') is True:return None
            if r.get('situacaoCompraId')!=1 or type(r.get('situacaoCompraId')) is not int:return None
            if r.get('tipoInstrumentoConvocatorioId') not in (1,2):return None
            if (r.get('objetoCompra') or '').strip()!=raw.get('title_original'):return None
            if r.get('dataEncerramentoProposta')!=deadline:return None
            opened=datetime.fromisoformat(r['dataAberturaProposta'])
            due=datetime.fromisoformat(deadline)
            if opened.tzinfo or due.tzinfo:return None
            opened=opened.replace(tzinfo=ZONE);due=due.replace(tzinfo=ZONE)
            if not opened<=now<due:return None
            zone='America/Sao_Paulo'
            locator='$.dataEncerramentoProposta'
            status_fields={'situacaoCompraId':r['situacaoCompraId'],'dataAberturaProposta':r['dataAberturaProposta']}
            date_fields={'dataEncerramentoProposta':deadline}
        elif source=='us_sam':
            # Only solicitations, not sources sought, awards or set-aside notices.
            if str(r.get('noticeId'))!=str(identifier) or not re.fullmatch(r'[A-Za-z0-9_-]{1,128}',str(identifier)):return None
            if urlsplit(url).path.rstrip('/')!='/opp/'+str(identifier)+'/view':return None
            if (r.get('title') or '').strip()!=raw.get('title_original'):return None
            if str(r.get('active')).casefold()!='yes':return None
            if str(r.get('type')).casefold() not in ('solicitation','combined synopsis/solicitation'):return None
            if str(r.get('typeOfSetAside') or '').strip().casefold() not in ('','none','null','no set aside used','not set aside'):return None
            key='responseDeadLine' if r.get('responseDeadLine') else 'reponseDeadLine'
            if r.get(key)!=deadline:return None
            due=datetime.fromisoformat(deadline.replace('Z','+00:00'))
            if not due.tzinfo or due<=now:return None
            if r.get('archiveDate') and datetime.fromisoformat(r['archiveDate']).date()<now.date():return None
            due=due.astimezone(timezone.utc);zone='UTC';locator='$.'+key
            status_fields={'active':r['active'],'type':r['type']}
            date_fields={key:deadline}
        else:return None
        # Conservative minute precision; do not extend a submission deadline.
        if due.replace(second=0,microsecond=0)<=now:return None
        proof={'source_url':url,'document_id':str(identifier),'location':locator,
               'excerpt':json.dumps(date_fields,ensure_ascii=False),
               'status_excerpt':json.dumps(status_fields,ensure_ascii=False),
               'checked_at':checked_at,
               'source_record_sha256':hashlib.sha256(json.dumps(r,sort_keys=True,ensure_ascii=False).encode()).hexdigest(),
               'scope':'Current source-native official API schedule; exhaustive amendments not independently verified'}
        return {'decision':'eligible_for_business_validation','reason':'source_native_current_window',
                'deadline':{'date':due.date().isoformat(),'time':due.strftime('%H:%M'),'timezone':zone},
                'proof':proof}
    except (ValueError,TypeError,KeyError,AttributeError):return None

def annotate_row(row, *, record=None, raw=None, now=None, scope=None):
    now=now or datetime.now(timezone.utc)
    plan=row.get('record_type')=='planned_project'
    if scope is None:
        scope=scope_match(row.get('title_original'),row.get('description'),planned=plan)
    if scope['level']=='out_of_scope' and not scope.get('explicit_exclusion'):
        payload=(raw or {}).get('raw_payload') or {}
        if (row.get('source_id')=='tr_tredas' and payload.get('scope_document_review_required')
                and assess(row.get('title_original'),row.get('description'))['reason'].startswith('No contextual evidence')):
            scope['level']='review'
        elif record and record['assessment'].get('commercial_relevance')=='relevant':
            from integration.commercial import confirmed_category_evidence
            if confirmed_category_evidence(record):
                scope.update(level='direct',category=next(iter(record['assessment'].get('project_categories') or []),None))
    row.update(commercial_scope=scope['level'],commercial_subject=scope['subject'],
               commercial_category=scope['category'])
    if reason := scope.get('explicit_exclusion'):
        status='excluded'
        row['commercial_scope_exclusion']=reason
    elif plan:
        status='planned_relevant' if scope['level']=='direct' else 'planned_review'
        reason='Official plan; no open procurement implied'
    elif row.get('central_decision')=='active':
        status='active';reason='Current verified tender; contact optional'
    elif row.get('central_decision') in ('history','excluded'):
        status=row['central_decision'];reason='Central lifecycle/business decision'
    elif row.get('record_type')!='tender':
        status='scope_review';reason='Not a canonical source record'
    elif scope['level']=='out_of_scope':
        status='scope_review';reason='No matching line scope in the published notice; available in the full register'
    elif scope['level'] in ('direct','adjacent') and record and approved_capture(record,raw,now) and (
            (row.get('deadline_current_verified') and row.get('pipeline_bucket','').startswith('future_bid')) or
            published_submission(raw,row.get('source_id'),now)):
        status='published_opportunity'
        reason='Official published future submission date; scope/portal amendments may still need review'
    elif scope['level'] in ('direct','adjacent'):
        status='deadline_review';reason='Relevant or adjacent scope; current submission date needs evidence'
    else:
        status='scope_review';reason='Scope requires specification or source review'
    row.update(sales_status=status,sales_reason=reason,contact_optional=True)
    return row

SALES_RANK={'active':0,'published_opportunity':1,'planned_relevant':2,'deadline_review':3,
            'planned_review':4,'scope_review':5,'history':6,'excluded':7}
