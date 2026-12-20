"""Read-only, policy-gated official-source enrichment for eight tender countries.

No unrestricted search, subdomains by inference, authentication, CAPTCHA, JS bypass,
third-party aggregation, or promotion to Active. Unknown evidence never deletes a lead.
"""
from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from urllib.parse import urlsplit, urljoin
from urllib.robotparser import RobotFileParser
from typing import Any

import httpx

ROOT = Path(__file__).resolve().parents[1]
# Two previously audited, read-only Indonesian legacy channels without SourceConfig.
# Restricted SPSE and unverified feeds are deliberately absent.
INDONESIA_LEGACY = {
    "pln_batam": ("ID", frozenset({"www.plnbatam.com"}), ("https://www.plnbatam.com/pengumuman-pengadaan/",)),
    "world_bank": ("ID", frozenset({"search.worldbank.org", "projects.worldbank.org", "documents1.worldbank.org"}), ("https://search.worldbank.org/api/v2/procnotices",)),
}
EMAIL = re.compile(r'(?<![\w.+-])[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}(?![\w-])')
CONTACT_ROLE = re.compile(
    r'procurement|purchasing|tender|bid(?:ding)?|clarif(?:ication)?|buyer|contact|'
    r'compras|contrataç|licitaç|esclarecim|impugnaç|contato|consultas?|'
    r'adquisicion|licitaci[oó]n|contrataci[oó]n|ofertas?|'
    r'ihale|teklif|satın\s*alma|başvuru|'
    r'pengadaan|penawaran|pelelangan|informasi|'
    r'จัดซื้อ|จัดจ้าง|ประกวดราคา|สอบถาม|ติดต่อ', re.I)
PHONE = re.compile(r'(?:(?:\+\d{1,3}[\s.\-]?)?\(?\d{2,4}\)?[\s.\-]){2,4}\d{3,5}')
PHONE_LABEL = re.compile(r'\b(?:tel[eé]fono|telephone|phone|telefone|telf?|whatsapp|telefon|телефон)\b|โทรศัพท์', re.I)
LOCAL_DASHED_PHONE = re.compile(r'(?<![\d/-])\d{2,4}[ \t]*[-–][ \t]*\d{6,8}(?![\d/-])')
BUYER_HEADING = re.compile(
    r'^\s*(?:\d+(?:\.\d+)*\.?[ \t]+)?(?:entidad contratante|entidade contratante|contracting (?:authority|entity))\s*:?\s*$', re.I)
NUMBERED_HEADING = re.compile(r'^\s*\d+(?:\.\d+)+\.?[ \t]+\S')
STATUS_TERMINAL = re.compile(r'\bcontract award\b|\bawarded\b|\bcancelled\b|\bcanceled\b|\banulada\b|\badjudicad[oa]\b|\bannullat[oa]\b|\biptal\b|\bdibatalkan\b|ยกเลิก', re.I)
OFFER = re.compile(r'\b(?:bids?|submission|offers?|proposal|closing|deadline|tender|penawaran|pemasukan|'
    r'propostas?|ofertas?|presentaci[oó]n|apertura|teklif|son\s+tarih|'
    r'ยื่นข้อเสนอ|เสนอราคา|ประกวดราคา)', re.I)
# Prefer the closest explicit date label. A generic procurement word is not a submission label.
BID_EXPLICIT = re.compile(r'(?:bid(?:s)?\s+(?:close|deadline|submission)|submission\s+(?:of\s+)?(?:bids?|offers?|proposals?)|bid\s+closing|deadline\s+for\s+(?:bid|offer|proposal)|pemasukan\s+(?:dokumen\s+)?penawaran|batas\s+akhir\s+penawaran|(?:envio|recebimento|encerramento|entrega)\s+d(?:e|as?)\s+propostas?|presentaci[oó]n\s+de\s+ofertas\s+y\s+apertura\s+de\s+ofertas\s+t[eé]cnicas|(?:presentaci[oó]n|recepci[oó]n|entrega)\s+de\s+(?:las\s+)?(?:ofertas|propuestas)|при[её]м\s+заявок|подач[аи]\s+(?:заявок|предложений)|teklif\s+(?:verme\s+)?son\s+tarihi|son\s+teklif\s+(?:verme\s+)?tarih(?:i|\s+ve\s+saati)?|ยื่นข้อเสนอ|ยื่นซอง|เสนอราคา)',re.I)
DATE_OTHER = re.compile(r'(?:registration|pendaftaran|inscriç(?:ão|ões)?|inscripci[oó]n|kayıt|ลงทะเบียน|opening\s+of\s+(?:bids?|offers?)|bid\s+opening|apertura|abertura|açılış|pembukaan|เปิดซอง|publication|published|publicaç|publicaci[oó]n|yayın|pengumuman|ประกาศ|ลงวันที่|completion\s+of\s+works|construction\s+completion|conclusão\s+da\s+obra|fin\s+de\s+obra|teslim\s+tarihi|penyelesaian\s+pekerjaan)',re.I)
REGISTER = re.compile(r'registration|pendaftaran|inscriç|inscripci[oó]n|kayıt|ลงทะเบียน', re.I)
DATE_NUM = re.compile(r'(?<!\d)(\d{4})[/-](\d{1,2})[/-](\d{1,2})(?!\d)|(?<!\d)(\d{1,2})[./-](\d{1,2})[./-](\d{4})(?!\d)')
CLOCK = re.compile(r'\b(?:[01]?\d|2[0-3])[:.]\d{2}\b|\b(?:[01]?\d|2[0-3])h(?:[0-5]\d)?\b', re.I)
MONTHS = {
    'january':1, 'jan':1,'januari':1,'janeiro':1,'enero':1,'ocak':1,'มกราคม':1,
    'february':2,'feb':2,'februari':2,'fevereiro':2,'febrero':2,'şubat':2,'กุมภาพันธ์':2,
    'march':3,'mar':3,'maret':3,'março':3,'marzo':3,'mart':3,'มีนาคม':3,
    'april':4,'apr':4,'abril':4,'nisan':4,'เมษายน':4,
    'may':5,'mei':5,'mayo':5,'maio':5,'mayıs':5,'พฤษภาคม':5,
    'june':6,'jun':6,'juni':6,'junho':6,'junio':6,'haziran':6,'มิถุนายน':6,
    'july':7,'jul':7,'juli':7,'julho':7,'julio':7,'temmuz':7,'กรกฎาคม':7,
    'august':8,'aug':8,'agustus':8,'agosto':8,'ağustos':8,'สิงหาคม':8,
    'september':9,'sep':9,'setembro':9,'septiembre':9,'eylül':9,'กันยายน':9,
    'october':10,'oct':10,'oktober':10,'outubro':10,'octubre':10,'ekim':10,'ตุลาคม':10,
    'november':11,'nov':11,'novembro':11,'kasım':11,'พฤศจิกายน':11,
    'december':12,'dec':12,'desember':12,'dezembro':12,'diciembre':12,'aralık':12,'ธันวาคม':12,
    'января':1,'февраля':2,'марта':3,'апреля':4,'мая':5,'июня':6,
    'июля':7,'августа':8,'сентября':9,'октября':10,'ноября':11,'декабря':12,
}
THAI_DIGITS = str.maketrans('๐๑๒๓๔๕๖๗๘๙', '0123456789')
THAI_MONTHS = {month: number for number, month in enumerate(
    ('ม.ค.', 'ก.พ.', 'มี.ค.', 'เม.ย.', 'พ.ค.', 'มิ.ย.', 'ก.ค.', 'ส.ค.', 'ก.ย.', 'ต.ค.', 'พ.ย.', 'ธ.ค.'), 1)}
THAI_DATE = re.compile(r'(\d{1,2})\s*('+'|'.join(map(re.escape, THAI_MONTHS))+r')\s*(\d{4}|\d{2})(?!\d)')
RANGE_START = re.compile(r'(?:\bfrom\b|\bmulai\b|\bdari\b|\bdesde\b|\bde\b|\ba partir de\b|ตั้งแต่|จาก)\s*[:\-]?\s*$', re.I)
RANGE_JOIN = re.compile(r'^\s*(?:(?:[01]?\d|2[0-3])[:.]\d{2}\s*(?:น\.\s*)?)?(?:until|through|to|hasta|até|a|sampai(?:\s+dengan)?|hingga|s\.\s*d\.|ถึง|–|—|-)\s*$', re.I)
MONTH_PATTERN = re.compile(r'(\d{1,2})\s+(?:de\s+)?('+'|'.join(sorted(map(re.escape,MONTHS),key=len,reverse=True))+r')(?:\s*,)?\s+(?:de\s+)?(\d{4})',re.I)
ZONE_LABELS = {'WIB':'Asia/Jakarta','WITA':'Asia/Makassar','WIT':'Asia/Jayapura',
               'UTC':'UTC','GMT':'UTC','TÜRKIYE SAATI':'Europe/Istanbul',
               'HORÁRIO DE BRASÍLIA':'America/Sao_Paulo','HORA DE LIMA':'America/Lima',
               'เวลาประเทศไทย':'Asia/Bangkok'}


@dataclass(frozen=True)
class SourcePolicy:
    source_id: str
    country_code: str
    approved_hosts: frozenset[str]
    enabled: bool
    automation_permission: str
    official_endpoints: tuple[str,...]

    @classmethod
    def load(cls, source_id: str, root: Path = ROOT):
        path = root/'collectors'/'sources'/f'{source_id}.json'
        if not path.is_file():
            # Legacy ID channels are exact-host and robots-gated; unverified
            # Indonesian SPSE/VMS/eProc feeds remain disabled.
            if source_id in INDONESIA_LEGACY:
                country, hosts, endpoints=INDONESIA_LEGACY[source_id]
                return cls(source_id,country,hosts,True,'confirmed_permitted',endpoints)
            return cls(source_id,'',frozenset(),False,'unverified',())
        c=json.loads(path.read_text(encoding='utf-8'))
        return cls(source_id,c.get('country_code',''),frozenset(c.get('approved_hosts') or []),
                   c.get('enabled') is True,c.get('automation_permission','unverified'),
                   tuple(x['url'] for x in c.get('endpoints',[]) if x.get('url')))

    def permitted(self, url: str):
        try:
            u=urlsplit(url)
            return (self.enabled and self.automation_permission=='confirmed_permitted'
                    and u.scheme=='https' and u.hostname in self.approved_hosts
                    and not u.username and not u.password and u.port in (None,443)
                    and not u.fragment and not u.hostname.endswith('.local'))
        except (ValueError,TypeError,AttributeError):return False


class ResearchBlocked(RuntimeError):pass


class OfficialReader:
    """Bounded GETs only; validates redirects & robots and offers MockTransport for tests."""
    def __init__(self, policy: SourcePolicy, *, client: httpx.Client | None = None,
                 max_requests: int = 4, max_bytes: int = 8_000_000):
        self.policy=policy
        if client is None:
            options = {'timeout':12, 'follow_redirects':False,
                       'headers':{'User-Agent':'TenderScout/0.1 (+read-only official tender research)'}}
            try:
                client = httpx.Client(**options)
            except ImportError as exc:
                if 'socksio' not in str(exc):
                    raise
                from collectors.common.runtime import CurlTransport
                client = httpx.Client(**options, transport=CurlTransport(), trust_env=False)
        self.client=client
        self.max_requests=max_requests
        self.max_bytes=max_bytes
        self.requests=0
        self._robots: dict[str,bool|RobotFileParser]={}

    def _robot(self, host: str):
        if host not in self._robots:
            try:
                r=self.client.get('https://'+host+'/robots.txt',follow_redirects=False,timeout=8)
                if r.status_code in (401,403) or 300 <= r.status_code < 400:
                    self._robots[host]=False
                elif r.status_code in (404,410):
                    self._robots[host]=True
                elif r.status_code == 200 and len(r.content)<=65_536:
                    parser=RobotFileParser();parser.parse(r.text.splitlines());self._robots[host]=parser
                else:self._robots[host]=False
            except (httpx.HTTPError, ValueError):self._robots[host]=False
        return self._robots[host]

    def get(self, url: str, *, public_redirects: int = 0):
        if not self.policy.permitted(url):raise ResearchBlocked('source_not_permitted')
        if self.requests>=self.max_requests:raise ResearchBlocked('request_budget')
        p=urlsplit(url);policy=self._robot(p.hostname)
        if policy is False or (isinstance(policy,RobotFileParser) and not policy.can_fetch('TenderScout',url)):
            raise ResearchBlocked('robots_disallow_or_unavailable')
        self.requests+=1
        try:
            with self.client.stream('GET',url,follow_redirects=False,timeout=15) as r:
                if r.status_code in (301, 302, 303, 307, 308):
                    target = urljoin(url, r.headers.get('location', ''))
                    if not public_redirects or target == url:
                        raise ResearchBlocked('redirect_not_followed')
                    r.close()
                    return self.get(target, public_redirects=public_redirects-1)
                if 300 <= r.status_code < 400:raise ResearchBlocked('redirect_not_followed')
                if r.status_code in (401,403,429):raise ResearchBlocked('access_restricted')
                if r.status_code != 200:raise ResearchBlocked('http_'+str(r.status_code))
                mime=r.headers.get('content-type','').split(';')[0].lower()
                disposition=r.headers.get('content-disposition','')
                if mime not in ('text/html','text/plain','application/json','application/pdf',
                                'image/png','image/jpeg','image/webp','application/octet-stream','application/zip',
                                'binary/octet-stream','application/force-download','application/x-download',
                                'application/x-zip-compressed','application/msword','application/vnd.ms-excel',
                                'application/vnd.openxmlformats-officedocument.wordprocessingml.document',
                                'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet') and not (
                                    not mime and disposition.lower().startswith('attachment')):
                    raise ResearchBlocked('unsupported_content_type')
                chunks=[];size=0
                for x in r.iter_bytes():
                    size+=len(x)
                    if size>self.max_bytes:raise ResearchBlocked('response_too_large')
                    chunks.append(x)
                payload=b''.join(chunks)
                return {'url':url,'content':payload,'content_type':mime,
                        'content_disposition':disposition,
                        'sha256':hashlib.sha256(payload).hexdigest(),
                        'status_code':200}
        except httpx.HTTPError:raise ResearchBlocked('network_unavailable') from None


def visible_text(blob:bytes,content_type:str):
    if content_type=='application/json':
        try:return json.dumps(json.loads(blob),ensure_ascii=False)[:40_000]
        except (ValueError,UnicodeDecodeError):return ''
    if content_type=='text/html':
        from lxml import html
        try:
            doc=html.fromstring(blob)
            for x in doc.xpath('//script|//style|//noscript|//svg'):x.drop_tree()
            return ' '.join(doc.text_content().split())[:40_000]
        except (ValueError,TypeError):return ''
    if content_type=='text/plain':return blob.decode('utf-8',errors='replace')[:40_000]
    return ''


# Explicit labels are kept distinct; an opening/publication date is not a bid cutoff.
DATE_TYPES={
    'physical_documents':re.compile(r'recepci[oó]n de documentos(?: en soporte f[ií]sico)?|physical documents|documentos em suporte f[ií]sico',re.I),
    'clarifications':re.compile(r'clarifications?|sesion de aclaraciones|sesi[oó]n de aclaraciones|esclarecimentos|a[çc]ıklama|aanwijzing|ชี้แจง|สอบถาม',re.I),
    'award':re.compile(r'award date|fecha (?:del )?fallo|fallo|adjudicaci[oó]n|adjudica[çc][ãa]o|ihale karar[ıi]|penetapan pemenang',re.I),
    'validity':re.compile(r'bid validity|validez de la oferta|validade da proposta|masa berlaku penawaran|teklif ge[çc]erlilik',re.I),
    'hearing':re.compile(r'audiencia p[uú]blica|public hearing|audi[eê]ncia p[uú]blica',re.I),
    'registration':re.compile(r'registration|pendaftaran|inscriç(?:ão|ões)?|inscripci[oó]n|kayıt|ลงทะเบียน',re.I),
    'opening':re.compile(r'opening\s+of\s+(?:bids?|offers?)|bid\s+opening|apertura|abertura|açılış|pembukaan|เปิดซอง',re.I),
    'publication':re.compile(r'publication|published|опубликован[ао]?|публикаци[яи]|publicaç|publicaci[oó]n|yayın|pengumuman|ประกาศ|ลงวันที่',re.I),
    'document_availability':re.compile(r'ดาวน์โหลด\s*เอกสาร(?:ประกวดราคา)?|จัดเตรียมเอกสารข้อเสนอ',re.I),
    'guarantee_document':re.compile(r'ส่งต้นฉบับเอกสาร|ตรวจสอบ\s*ความถูกต้อง|original\s+(?:bid\s+)?guarantee\s+documents?',re.I),
    'completion':re.compile(r'completion\s+of\s+works|construction\s+completion|conclusão\s+da\s+obra|fin\s+de\s+obra|teslim\s+tarihi|penyelesaian\s+pekerjaan',re.I),
}
EXTENSION=re.compile(r'extended|extension|prorroga|ampliaci[oó]n|prolongaci[oó]n|perpanjangan|uzat|ขยาย',re.I)
ZONE_LABELS.update({'BRT':'America/Sao_Paulo','ICT':'Asia/Bangkok',
                    'HORA ARGENTINA':'America/Argentina/Buenos_Aires',
                    'HORA DE BUENOS AIRES':'America/Argentina/Buenos_Aires',
                    'HORA DE CIUDAD DE MÉXICO':'America/Mexico_City',
                    'TÜRKİYE SAATİ':'Europe/Istanbul'})

def classify_dates_with_evidence(text:str,url:str,*,max_candidates:int=30):
    """Return typed date occurrences with original excerpts, never an Active claim."""
    text=(text or '')[:45000]
    normalized = text.translate(THAI_DIGITS)
    matches=sorted([(m.start(),m.end(),m) for rx in (DATE_NUM,MONTH_PATTERN,THAI_DATE) for m in rx.finditer(normalized)],key=lambda x:x[0])
    found=[]
    previous_end=0
    for i,(start,end,m) in enumerate(matches):
        left=max(previous_end,start-120)
        before=text[left:start]
        previous_end=end
        labels=[(x.end(),'submission') for x in BID_EXPLICIT.finditer(before)]
        for kind,rx in DATE_TYPES.items():labels.extend((x.end(),kind) for x in rx.finditer(before))
        kind=max(labels,key=lambda x:x[0])[1] if labels else 'unknown'
        joins_next = i+1 < len(matches) and RANGE_JOIN.fullmatch(normalized[end:matches[i+1][0]])
        if kind == 'submission' and (RANGE_START.search(before) or joins_next):
            kind = 'submission_start'
        elif kind == 'submission' and EXTENSION.search(before):
            kind = 'extended_submission'
        if (kind == 'unknown' and found and found[-1]['date_type'] == 'submission_start'
                and i and RANGE_JOIN.fullmatch(normalized[matches[i-1][1]:start])):
            kind = 'submission'
            left = max(0, matches[i-1][0]-95)
            before = text[left:start]
        try:
            if m.re is DATE_NUM:
                if m.group(1):year,month,day=map(int,m.group(1,2,3))
                else:day,month,year=map(int,m.group(4,5,6))
            elif m.re is THAI_DATE:
                day, month, year = int(m[1]), THAI_MONTHS[m[2]], int(m[3])
                if year < 100:
                    year += 2500
            else:day=int(m.group(1));month=MONTHS[m.group(2).lower()];year=int(m.group(3))
            if year>=2400:year-=543
            iso=datetime(year,month,day).date().isoformat()
        except (ValueError,TypeError,KeyError):continue
        right=min(len(text),end+100,matches[i+1][0] if i+1<len(matches) else len(text))
        after=text[end:right]
        # Do not borrow the clock or timezone of the next labelled event.
        next_labels=[x.start() for rx in (BID_EXPLICIT,*DATE_TYPES.values()) for x in rx.finditer(after)]
        if next_labels:after=after[:min(next_labels)]
        # Thai original quotes often use national digits and a submission window.
        # Normalize only a same-length working copy, never the preserved evidence.
        clock_area=after[:75].translate(THAI_DIGITS)
        clocks=list(CLOCK.finditer(clock_area))
        clock=clocks[0] if clocks else None
        if len(clocks)>1:
            between=clock_area[clocks[0].end():clocks[1].start()]
            if re.fullmatch(r'\s*(?:น\.?\s*)?(?:ถึง|–|—|-|to|até|hasta)\s*',between,re.I):
                clock=clocks[1]
            else:
                clock=None
        clock_text=clock.group(0).replace('h',':').replace('.',':') if clock else None
        if clock_text and clock_text.endswith(':'):clock_text+='00'
        if clock_text and re.fullmatch(r'\d{1,2}:\d{2}',clock_text):
            clock_text=clock_text.zfill(5)
            if int(clock_text.split(':')[1])>59:clock_text=None
        else:clock_text=None
        region='unconfirmed'
        context=before+text[start:end]+after
        # Prefer only zone after this date, then a zone explicitly in its label.
        for zone_text in (after.upper(),before[max([pos for pos,_ in labels],default=len(before)):].upper()):
            for label,tz in sorted(ZONE_LABELS.items(),key=lambda x:-len(x[0])):
                if re.search(r'(?<![A-Z])'+re.escape(label.upper())+r'(?![A-Z])',zone_text):
                    region=tz;break
            if region!='unconfirmed':break
        found.append({'deadline_date_proposed':iso,'deadline_time_proposed':clock_text,
                      'timezone_proposed':region,'source_url':url,
                      'locator':f'text chars {left}-{end+len(after)}',
                      'original_excerpt':context.strip()[:250],
                      'date_type':kind,'type':'bid_deadline_candidate_requires_confirmation' if kind in ('submission','extended_submission') else 'non_submission_date'})
        if len(found)>=max_candidates:break
    return found

def parse_dates_with_evidence(text:str,url:str,*,max_candidates:int=8):
    return [x for x in classify_dates_with_evidence(text,url,max_candidates=100)
            if x['date_type'] in ('submission','extended_submission')][:max_candidates]


def contact_evidence(text:str,url:str,*,notice_specific:bool):
    """Extract contact leads; verified role only with contextual official notice attribution."""
    contacts=[];seen=set()
    for match in EMAIL.finditer(text or ''):
        email=match.group(0)
        if email.lower() in seen:continue
        seen.add(email.lower())
        left=max(0,match.start()-150);right=min(len(text),match.end()+100)
        excerpt=text[left:right]
        local=text[max(0,match.start()-95):min(len(text),match.end()+45)]
        from agent.contact_roles import non_buyer_contact
        attribution=bool(CONTACT_ROLE.search(local)) and not non_buyer_contact(text,email)
        contacts.append({'email':email,'name':None,'phone':None,'evidence_url':url,
                         'original_excerpt':excerpt[:260],
                         'role_evidence':'explicit_tender_context' if notice_specific and attribution else 'unconfirmed',
                         'procurement_role_verified':bool(notice_specific and attribution)})
        if len(contacts)>=15:break
    return contacts


def labeled_phones(line):
    if label := PHONE_LABEL.search(line):
        value = line[label.end():].strip()
        matches = list(PHONE.finditer(value)) or LOCAL_DASHED_PHONE.finditer(value)
        return [m[0] for m in matches]
    return []


def document_contact_evidence(text, url):
    """Prefer the explicitly labelled buyer section of a procurement document."""
    lines = text.splitlines()
    buyer_lines = set()
    for index, line in enumerate(lines):
        if not BUYER_HEADING.fullmatch(line):
            continue
        for following in lines[index+1:index+20]:
            if NUMBERED_HEADING.match(following):
                break
            buyer_lines.add(following)
    buyer_emails = {m[0].casefold() for line in buyer_lines for m in EMAIL.finditer(line)}
    contacts = contact_evidence(text, url, notice_specific=True)
    for contact in contacts:
        if contact['email'].casefold() in buyer_emails:
            contact.update(role_evidence='buyer_section', procurement_role_verified=True)
    for line in lines:
        for phone in labeled_phones(line):
            lead = {'phone': phone, 'evidence_url': url, 'original_excerpt': line.strip()[:300]}
            if line in buyer_lines:
                lead.update(role_evidence='buyer_section', procurement_role_verified=True)
            contacts.append(lead)
    return contacts


def official_anchors(content:bytes, base_url:str, policy:SourcePolicy):
    """Only linked official clarification/contact pages, never web search/crawl."""
    from lxml import html
    try:doc=html.fromstring(content)
    except (ValueError,TypeError):return []
    found=[]
    labels=re.compile(r'contact|clarif|question|comunicaç|esclarecim|contato|consulta|licitaci[oó]n|'
                      r'ihale|informaci[oó]n|pengadaan|สอบถาม|ติดต่อ',re.I)
    for a in doc.xpath('//a[@href]'):
        label=' '.join(a.text_content().split())+' '+(a.get('title') or '')
        if not labels.search(label):continue
        url=urljoin(base_url,a.get('href'))
        if policy.permitted(url) and url!=base_url and url not in found:found.append(url)
        if len(found)>=2:break
    return found


DOCUMENT_PATH = re.compile(r'\.(?:pdf|docx?|xlsx?|zip|png|jpe?g|webp)(?:$|/)|/(?:download|descarga)[\w.-]*(?:$|/)',re.I)
DOCUMENT_URL = re.compile(r'https://[^\s<>"\']+?\.(?:pdf|docx?|xlsx?|zip|png|jpe?g|webp)'
                          r'(?:\?[^\s<>"\']*)?(?=$|[\s<>"\',;)]|\.(?:\s|$))',re.I)


def attachment_links(content: bytes, base_url: str, policy: SourcePolicy) -> list[str]:
    from lxml import etree, html

    try:
        tree = html.fromstring(content)
    except (etree.ParserError, TypeError, ValueError):
        return []
    # Public sites often repeat unrelated PDF links in the navigation or sidebar.
    # Prefer the actual procurement article when the page provides one.
    main = (tree.xpath('(self::main | .//main | self::*[@role="main"] | .//*[@role="main"])[1]') or [tree])[0]
    if policy.source_id == 'us_grda':
        article = main.xpath('.//*[contains(concat(" ", normalize-space(@class), " "), " entry-content ")]')
        if article:
            main = article[0]
    links = []
    outside = 'not(ancestor::aside or ancestor::nav or ancestor::footer or ancestor::header)'

    def add(url):
        if url != base_url and url not in links and policy.permitted(url):
            links.append(url)

    for anchor in main.xpath(f'descendant-or-self::a[@href][{outside}] | descendant-or-self::*[@data-download-url][{outside}]'):
        download_url = anchor.get('data-download-url')
        url = urljoin(base_url, download_url or anchor.get('href') or '')
        if url == base_url or url in links or not policy.permitted(url):
            continue
        path = urlsplit(url).path
        label = ' '.join((anchor.text_content(), anchor.get('title') or '', anchor.get('aria-label') or ''))
        if (download_url or 'download' in anchor.attrib or
                DOCUMENT_PATH.search(path) or
                re.search(r'descarg\w*|baixa[rt]|anexos?|adjuntos?|download|bases integradas|bidding documents?|pliego|'
                          r'unduh|lampiran|dokumen (?:lelang|pengadaan)|şartname|dosya indir|ดาวน์โหลด|เอกสารแนบ|'
                          r'amendment|addendum|corrigendum|prorroga|retifica|adenda|modificaci[oó]n|perubahan|zeyilname|แก้ไข|ขยาย', label, re.I)):
            add(url)
        if len(links) == 6:
            break
    if len(links)<6:
        for chunk in main.xpath(f'.//text()[{outside} and not(ancestor::script or ancestor::style or ancestor::a)]'):
            for match in DOCUMENT_URL.finditer(chunk):
                add(match[0].rstrip('.,;)'))
                if len(links)==6:return links
    return links


def official_documents(content, base_url, source_id):
    return [
        {'title': 'Official attachment', 'url': url, 'kind': 'other', 'access': 'unknown'}
        for url in attachment_links(content, base_url, SourcePolicy.load(source_id))
    ]


def pdf_attachment_links(content: bytes, base_url: str, policy: SourcePolicy) -> list[str]:
    """Keep public file links given in a specification or invitation PDF."""
    import fitz

    links = []
    try:
        with fitz.open(stream=content,filetype='pdf') as pdf:
            for page in pdf.pages(0,min(10,len(pdf))):
                targets = []
                for annotation in page.get_links():
                    if annotation.get('kind')==fitz.LINK_URI and annotation.get('uri'):
                        targets.append(annotation['uri'])
                targets.extend(match[0].rstrip('.,;)') for match in DOCUMENT_URL.finditer(page.get_text()))
                for target in targets:
                    try:
                        url=urljoin(base_url,target)
                        if (url!=base_url and url not in links and policy.permitted(url)
                                and DOCUMENT_PATH.search(urlsplit(url).path)):
                            links.append(url)
                    except ValueError:
                        continue
                    if len(links)==6:return links
    except (RuntimeError, ValueError, TypeError):
        pass
    return links
