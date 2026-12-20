"""Safe AI tool implementations for official tenders AND future-project proposals.

The seven tool surfaces are read-only; return evidenced hypotheses, never mutate
TenderRecord or decide Active. They reuse common document_text and SourceConfig.
"""
from __future__ import annotations
import base64
import hashlib
import io
import ipaddress
import json
import mimetypes
import re
import tempfile
import subprocess
import os
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit, urljoin

from .tool_contract import ToolResult
from .official_research import (
    SourcePolicy, OfficialReader, ResearchBlocked, visible_text, contact_evidence,
    parse_dates_with_evidence, classify_dates_with_evidence, official_anchors, attachment_links, STATUS_TERMINAL, PHONE,
)
from .notice_details import BRAZIL_ATTACHMENT_VERSION, brazil_attachments, nypa_notice, oece_attachments, world_bank_notice, world_bank_url
from collectors.usa.nypa import public_detail_url as nypa_detail_url


def _valid_https(url):
    try:
        p=urlsplit(url)
        if not isinstance(url,str) or p.scheme!='https' or p.username or p.password or not p.hostname or p.port not in (None,443):return False
        try:ipaddress.ip_address(p.hostname);return False
        except ValueError:return '.' in p.hostname and not p.hostname.endswith('.local')
    except (TypeError,ValueError):return False


class TenderTools:
    def __init__(self, tender:dict, *, document_files=None, image_files=None,
                 document_root=None, reader:OfficialReader|None=None,
                 enable_network:bool=False, registry_root=None, contact_images=None):
        self.tender=tender
        self.docs=document_files or {}
        self.images=image_files or {}
        self.root=Path(document_root).resolve() if document_root else None
        self._scratch=tempfile.TemporaryDirectory(prefix='tenderscout_evidence_')
        self._runtime_images={}
        self._extracted={}
        self._fetch_cache={}
        self._image_sources={}
        for key,item in (contact_images or {}).items():
            self.images[key]=item['path'];self._image_sources[key]=item['source']
        self.policy=SourcePolicy.load((tender.get('source') or {}).get('source_id') or tender.get('source_id',''),
                                      root=Path(registry_root) if registry_root else __import__('agent.official_research',fromlist=['ROOT']).ROOT)
        self._owns_reader=bool(enable_network and reader is None)
        self.reader=reader if enable_network else None
        if enable_network and reader is None:self.reader=OfficialReader(self.policy)
        self._linked_contact_urls=[]
        self._linked_docs=[]
        self._linked_images=[]

    def close(self):
        if self._owns_reader and self.reader:self.reader.client.close()
        self._scratch.cleanup()

    def _allowed_path(self,value):
        if self.root is None:raise PermissionError('Document root is not configured')
        p=Path(value).resolve()
        if not p.is_relative_to(self.root):raise PermissionError('File path escapes permitted directory')
        if not p.is_file():raise FileNotFoundError('Document not available')
        if p.stat().st_size>20_000_000:raise ValueError('File exceeds byte cap')
        return p

    def _evidence(self,field=None):
        return [x for x in (self.tender.get('evidence') or []) if isinstance(x,dict)
                and _valid_https(x.get('source_url')) and
                (field is None or str(x.get('field_path') or '').startswith(field))][:20]

    def bound_evidence(self, evidence):
        """Bind actual Python observations to this record; a shared listing is not a tender proof."""
        from integration.evidence_enrichment import normalize
        canonical=self.tender.get('evidence') or []
        title=normalize((self.tender.get('project') or {}).get('title') or '')
        number=str((self.tender.get('procurement') or {}).get('tender_number') or '')
        result=[]
        for ev in evidence:
            if not isinstance(ev,dict):continue
            item=dict(ev)
            url=item.get('source_url')
            quote=item.get('excerpt') or item.get('original_excerpt')
            if any(e.get('source_url')==url and e.get('excerpt')==quote for e in canonical):
                binding='canonical'
            else:
                # Existing extraction contains only original bytes. A title or
                # identifier must occur in that document, not only in the URL.
                read=self._extracted.get(url)
                bodies=[x.get('text','') for x in read.facts.get('excerpts',[]) if isinstance(x,dict)] if read else []
                fetched=self._fetch_cache.get(url)
                if fetched:bodies.append(visible_text(fetched['content'],fetched['content_type']))
                body=normalize(' '.join(bodies))
                exact_id=bool(len(number)>=6 and re.search(r'(?<![\w-])'+re.escape(number.casefold())+r'(?![\w-])',body))
                exact_title=bool(len(title)>=20 and title in body)
                binding='document_identity' if (url==self._direct_url() or url in self._candidate_urls() or url in self._linked_docs) and (exact_id or exact_title) else 'unverified'
            if item.get('record_id') not in (None,self.tender.get('record_id')) or item.get('tender_id') not in (None,(self.tender.get('procurement') or {}).get('tender_number')):
                binding='wrong_record'
            item.update(record_id=self.tender.get('record_id'),tender_id=(self.tender.get('procurement') or {}).get('tender_number'),source_binding=binding)
            result.append(item)
        return result

    def _direct_url(self):
        source=self.tender.get('source') or {}
        return source.get('tender_url') or self.tender.get('official_plan_url')

    def _source_url(self):
        return (self.tender.get('source') or {}).get('source_url') or self.tender.get('official_plan_url')

    def _candidate_urls(self):
        urls=[self._direct_url()]
        urls.extend(x.get('url') for x in self.tender.get('documents') or [])
        return [u for u in urls if _valid_https(u)]

    def _fetch(self,url,*,allow_extra=False):
        if not self.reader:return None,'network_not_enabled'
        if not _valid_https(url):return None,'invalid_url'
        if not (url in self._candidate_urls() or (allow_extra and url in (self._linked_contact_urls+self._linked_docs+self._linked_images))):
            return None,'not_linked_to_candidate'
        try:
            if url not in self._fetch_cache:
                number = (self.tender.get('procurement') or {}).get('tender_number')
                lookup = world_bank_url(self.policy.source_id, url, number) if url == self._direct_url() else None
                obj = None
                if lookup:
                    try:
                        obj = world_bank_notice(self.reader, lookup, url)
                    except ResearchBlocked:
                        pass  # The visible public page may still carry the notice.
                if self.policy.source_id=='us_nypa' and url==self._direct_url():
                    if endpoint:=nypa_detail_url(url,number):
                        obj=nypa_notice(self.reader,endpoint,(self.tender.get('project') or {}).get('title'))
                self._fetch_cache[url] = obj if obj is not None else self.reader.get(url, public_redirects=2)
                self._fetch_cache[url]['checked_at']=datetime.now(timezone.utc).isoformat()
            return self._fetch_cache[url],None
        except ResearchBlocked as exc:return None,str(exc)

    def source_details(self, *, contact_fallback=False):
        url = self._direct_url()
        number = (self.tender.get('procurement') or {}).get('tender_number')
        brazil_documents = None
        document_error = None
        if self.reader and self.policy.source_id in ('br_pncp', 'br_compras'):
            try:
                brazil_documents = brazil_attachments(self.reader, url, number)
            except ResearchBlocked as exc:
                document_error = str(exc)
        obj, error = self._fetch(url)
        details = dict(obj.get('notice_details') or {}) if obj else {}
        details.setdefault('url', url)
        details.setdefault('contacts', [])
        details.setdefault('documents', [])
        details['error'] = error
        if document_error:
            details['documents_error'] = document_error
        if brazil_documents is not None:
            details['documents'] = brazil_documents
        if brazil_documents is not None or document_error:
            details['pncp_attachments_version'] = BRAZIL_ATTACHMENT_VERSION
        if not obj:
            self._linked_docs = list(dict.fromkeys(self._linked_docs + [d['url'] for d in details['documents']]))
            return details
        if self.policy.source_id == 'pe_oece' and obj['content_type'] == 'application/json':
            details['documents'] = oece_attachments(obj, number, self.policy)
        from collectors.common.document_formats import document_hint, document_kind
        hint=document_hint(obj.get('url') or url,obj['content_type'],obj.get('content_disposition',''))
        if document_kind(obj['content'],hint) not in ('html','unsupported'):
            details['documents'] = [{'url': url, 'title': 'Official tender document', 'kind': 'tender_notice'}]
        if obj['content_type'] == 'text/html':
            documents, _ = self._discover_notice_media(obj['content'], url)
            details['documents'].extend({'url': link, 'title': 'Official attachment', 'kind': 'other'} for link in documents)
            contacts = contact_evidence(visible_text(obj['content'], 'text/html'), url, notice_specific=True)
            details['contacts'] = [{**lead, 'verified': False, 'evidence_location': 'Official procurement page'} for lead in contacts]
            if contact_fallback and not contacts and not any(c.get('verified') for c in self.tender.get('contacts') or []):
                self._linked_contact_urls = official_anchors(obj['content'], url, self.policy)
                for link in self._linked_contact_urls[:1]:
                    linked, _ = self._fetch(link, allow_extra=True)
                    if linked:
                        other = contact_evidence(visible_text(linked['content'], linked['content_type']), link, notice_specific=False)
                        details['contacts'].extend({**lead, 'verified': False, 'generic': True,
                                                   'evidence_location': 'Official contact page'} for lead in other)
        self._linked_docs = list(dict.fromkeys(self._linked_docs + [d['url'] for d in details['documents']]))
        return details

    def inspect_tender(self):
        planned=self.tender.get('record_type')=='planned_project_proposal'
        p=self.tender.get('project') or {}
        s=self.tender.get('source') or {}
        world_bank = world_bank_url(self.policy.source_id, self._direct_url(), (self.tender.get('procurement') or {}).get('tender_number'))
        details = self.source_details() if self.reader and world_bank else {}
        documents = list(self.tender.get('documents') or []) + (details.get('documents') or [])
        return ToolResult('success',self._evidence() or list(self.tender.get('evidence') or [])[:10],{
            'record_type':'planned_project_proposal' if planned else 'tender',
            'title_original':self.tender.get('title_original') if planned else p.get('title'),
            'country':self.tender.get('country_code') if planned else p.get('country_code'),
            'buyer':self.tender.get('company') if planned else details.get('buyer') or p.get('buyer_name'),
            'official_url':self._direct_url(),
            'description':(details.get('text') or p.get('description') or '')[:16000],
            'details_source_url':details.get('url'),
            'documents':[{'title':d.get('title'),'url':d.get('url'),'kind':d.get('kind')}
                         for d in documents][:30],
            'has_email':any(c.get('email') for c in [*(self.tender.get('contacts') or []), *(details.get('contacts') or [])]),
            'deadline':(self.tender.get('procurement') or {}).get('deadline_date'),
            'recommended_tools':['search_official_contact','verify_status_and_deadline','assess_commercial_relevance'] + (['inspect_document','translate_and_extract'] if documents else []),
            'missing_fields':(self.tender.get('assessment') or {}).get('missing_fields',[]),
            'central_route':(self.tender.get('assessment') or {}).get('decision') if not planned else 'planned_projects',
            'contact_missing_does_not_drop_candidate':True,
            'planned_project_not_active_tender':planned,
        })

    def _image_document(self,data,url,checked_at=None):
        if len(data)>3_000_000:return ToolResult('partial',[],{'reason':'image_byte_budget'},'image_too_large')
        ext='.png' if data.startswith(b'\x89PNG\r\n\x1a\n') else '.jpg' if data.startswith(b'\xff\xd8\xff') else '.webp' if data.startswith(b'RIFF') and data[8:12]==b'WEBP' else None
        if not ext:return None
        digest=hashlib.sha256(data).hexdigest();key='official_contact_'+digest[:18]
        path=Path(self._scratch.name)/(key+ext);path.write_bytes(data)
        self._runtime_images[key]=path
        source={'source_url':url,'sha256':digest,'location':'official linked image','checked_at':checked_at}
        self._image_sources[key]=source
        return ToolResult('partial',[source],{'url':url,'image_ids_for_vision':[key],'excerpts':[],'reason':'image_requires_ocr','text_extraction_complete':False})

    def _read_bytes(self,path,url):
        image=self._image_document(path.read_bytes(),url) if path.suffix.lower() in ('.png','.jpg','.jpeg','.webp') else None
        if image is not None:return image
        from collectors.common.document_text import extract
        if path.read_bytes()[:4]==b'%PDF':
            from .document_pages import extract_pdf_pages
            try:
                info=extract_pdf_pages(path,cache_root=os.getenv('TENDERSCOUT_PAGE_CACHE'))
            except (RuntimeError,ValueError,OSError) as exc:
                return ToolResult('partial',[],{'url':url,'reason':'pdf_parse_failed','issues':[{'reason':type(exc).__name__}]},'document_parse_failed')
        else:
            info=extract(path,max_pages=100,max_text_chars=200_000,max_total_bytes=20_000_000)
        excerpts=[];evidence=[]
        parts=info.get('parts') or []
        needed=[x.get('page_index',0) for x in parts if x.get('needs_ocr') and x.get('format')=='pdf']
        ranked=sorted(parts,key=lambda x: not bool(re.search(r'@|deadline|submission|propostas|ofertas|teklif|penawaran|ยื่นข้อเสนอ',x.get('text') or '',re.I)))
        for i,x in enumerate(ranked[:12]):
            full=x.get('text') or ''
            matches=list(re.finditer(r'@|deadline|submission|propostas|ofertas|teklif|penawaran|ยื่นข้อเสนอ',full,re.I))[:30]
            # Original excerpts must remain contiguous; joining overlapping hits
            # manufactures repetitions and breaks independent quote checking.
            start=max(0,matches[0].start()-180) if matches else 0
            snippet=full[start:start+16000]
            excerpts.append({'text':snippet,'locator':x.get('locator'),
                             'sha256':x.get('sha256'),'needs_ocr':x.get('needs_ocr'),
                             'format':x.get('format'),'pages':x.get('pages')})
            evidence.append({'source_url':url,'location':x.get('locator'),
                             'sha256':x.get('sha256'),'excerpt':snippet[:600]})
        image_ids=[]
        if needed:
            try:
                import fitz
                with fitz.open(path) as pdf:
                    for page_no in list(dict.fromkeys(needed))[:2]:
                        pix=pdf[page_no].get_pixmap(matrix=fitz.Matrix(1.4,1.4),alpha=False)
                        data=pix.tobytes('png')
                        if len(data)>3_000_000:continue
                        key='pdf_page_'+hashlib.sha256((url+str(page_no)+hashlib.sha256(data).hexdigest()).encode()).hexdigest()[:18]
                        f=Path(self._scratch.name)/(key+'.png');f.write_bytes(data)
                        self._runtime_images[key]=f;image_ids.append(key)
                        self._image_sources[key]={'source_url':url,'location':f'PDF page {page_no+1} image','sha256':hashlib.sha256(data).hexdigest()}
            except (OSError,ValueError,RuntimeError):pass
        issues=list(info.get('issues') or [])
        if len(parts)>len(excerpts):issues.append({'reason':'excerpt_budget','pages_scanned':len(parts),'excerpts_returned':len(excerpts)})
        if any(x.get('needs_ocr') for x in parts):issues.append({'reason':'ocr_required'})
        deadlines=[];contacts=[];typed_dates=[]
        for x in parts:
            typed_dates.extend({**d,'location':x.get('locator'),'sha256':x.get('sha256')} for d in classify_dates_with_evidence(x.get('text') or '',url,max_candidates=20))
            for d in parse_dates_with_evidence(x.get('text') or '',url):
                deadlines.append({**d,'location':x.get('locator'),'sha256':x.get('sha256')})
            for lead in contact_evidence(x.get('text') or '',url,notice_specific=True):
                contacts.append({**lead,'location':x.get('locator'),'sha256':x.get('sha256')})
        for d in deadlines[:20]:evidence.append({**d,'field_path':'procurement.deadline_date','excerpt':d['original_excerpt']})
        for lead in contacts[:20]:
            evidence.append({'source_url':url,'location':lead['location'],'sha256':lead['sha256'],'excerpt':lead['original_excerpt'],'field_path':'contacts.email' if lead.get('procurement_role_verified') else None})
        return ToolResult('success' if excerpts and not issues else 'partial',evidence,{
            'url':url,'excerpts':excerpts,'issues':issues,
            'page_progress':{k:info[k] for k in ('pages_total','pages_reused','pages_scanned') if k in info},
            'image_ids_for_vision':image_ids,'text_extraction_complete':not issues,
            'deadline_candidates':deadlines[:20],
            'typed_date_observations':typed_dates[:40],
            'contact_leads':contacts[:20],
            'no_auto_status_promotion':True,
        })

    def inspect_document(self,document_url):
        if not _valid_https(document_url) or document_url not in ({self._direct_url()}|{d.get('url') for d in self.tender.get('documents') or []}|set(self._linked_docs)):
            return ToolResult('blocked',[],{},'document_url_not_in_tender')
        if document_url in self._extracted:return self._extracted[document_url]
        if document_url in self.docs:
            try:result=self._read_bytes(self._allowed_path(self.docs[document_url]),document_url)
            except (OSError,ValueError,PermissionError) as exc:
                return ToolResult('blocked',[],{},type(exc).__name__)
            self._extracted[document_url]=result
            return result
        fetch,err=self._fetch(document_url,allow_extra=True)
        if err:return ToolResult('partial',[],{'url':document_url,'reason':err},'document_not_downloaded')
        if fetch['content_type']=='text/html':
            txt=visible_text(fetch['content'],'text/html')
            deadlines=parse_dates_with_evidence(txt,document_url)
            contacts=contact_evidence(txt,document_url,notice_specific=True)
            common={'source_url':document_url,'location':'HTML','sha256':fetch['sha256'],'checked_at':fetch['checked_at']}
            evidence=[{**common,'excerpt':d['original_excerpt'],'field_path':'procurement.deadline_date'} for d in deadlines]
            evidence += [{**common,'excerpt':x['original_excerpt'],'field_path':'contacts.email' if x['procurement_role_verified'] else None} for x in contacts]
            result=ToolResult('success' if txt else 'partial',evidence or [{**common,'excerpt':txt[:600]}],{'excerpts':[{'text':txt,'locator':'HTML','sha256':fetch['sha256']}],'deadline_candidates':deadlines,'contact_leads':contacts})
            self._extracted[document_url]=result
            return result
        if fetch['content_type'] in ('image/png','image/jpeg','image/webp'):
            result=self._image_document(fetch['content'],document_url,fetch['checked_at'])
            if result is not None:
                self._extracted[document_url]=result
                return result
            return ToolResult('partial',[],{'reason':'image_magic_mismatch'},'unsupported_document')
        if not fetch['content'].startswith((b'%PDF',b'PK')):
            return ToolResult('partial',[],{'url':document_url,'reason':'unsupported_or_not_pdf'},'unsupported_document')
        f=Path(self._scratch.name)/('official_'+fetch['sha256']+('.pdf' if fetch['content'].startswith(b'%PDF') else '.zip'));f.write_bytes(fetch['content'])
        result=self._read_bytes(f,document_url)
        result.facts['network_sha256']=fetch['sha256']
        for ev in result.evidence:ev['checked_at']=fetch['checked_at']
        for candidate in result.facts.get('deadline_candidates',[])+result.facts.get('contact_leads',[]):candidate['checked_at']=fetch['checked_at']
        self._extracted[document_url]=result
        return result

    def extract_image_text(self,image_id):
        """Return pixels to next LLM message; *not* an assertion of successful OCR."""
        if image_id not in self.images and image_id not in self._runtime_images:
            return ToolResult('blocked',[],{},'image_not_allowlisted'),None
        try:
            p=self._runtime_images.get(image_id)
            if p is None:p=self._allowed_path(self.images[image_id])
            data=p.read_bytes()
            if len(data)>3_000_000:raise ValueError('image too large')
            mime=mimetypes.guess_type(p.name)[0]
            if mime not in ('image/png','image/jpeg','image/webp'):
                return ToolResult('blocked',[],{},'unsupported_image_mime'),None
            ocr='';ocr_issues=[]
            # MEA contact images are tiny transparent PNGs. Prepare a derived
            # white-background rendering; retain original bytes and SHA for proof.
            ocr_path=p
            if self._image_sources.get(image_id,{}).get('kind')=='inline_contact_email_image':
                from PIL import Image
                with Image.open(p) as im:
                    fg=im.convert('RGBA');bg=Image.new('RGBA',fg.size,'white');bg.alpha_composite(fg)
                    ocr_path=Path(self._scratch.name)/(image_id+'_display.png')
                    bg.convert('RGB').resize((min(im.width*6,1800),min(im.height*6,800))).save(ocr_path)
            contact_only=ocr_path!=p
            contact_hypotheses=None
            if contact_only:
                from agent.contact_ocr import contact_ocr
                contact_hypotheses=contact_ocr(p,Path(self._scratch.name)/image_id)
                if contact_hypotheses['render']:ocr_path=contact_hypotheses['render']
                ocr=contact_hypotheses['preferred_candidate'] or ''
            country=(self.tender.get('project') or {}).get('country_code')
            lang={'TH':'tha','BR':'por','MX':'spa','PE':'spa','AR':'spa','TR':'tur','ID':'ind'}.get(country)
            langs='eng+'+lang if lang else 'eng'
            for choice in (() if contact_only else dict.fromkeys((langs,'eng'))):
                try:
                    cmd=['tesseract',str(ocr_path),'stdout','-l',choice]
                    if contact_only:cmd+=['--psm','7','-c','tessedit_char_whitelist=abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789._%+-@']
                    proc=subprocess.run(cmd,capture_output=True,text=True,timeout=12)
                    if proc.returncode==0 and proc.stdout.strip():
                        ocr=proc.stdout[:16000];break
                    ocr_issues.append('empty_or_failed_'+choice)
                except (OSError,subprocess.TimeoutExpired) as exc:
                    ocr_issues.append(type(exc).__name__);break
            pixels=ocr_path.read_bytes() if contact_only else data
            part={'type':'image_url','image_url':{'url':'data:'+('image/png' if contact_only else mime)+';base64,'+base64.b64encode(pixels).decode()}}
            return ToolResult('success',[{'location':'approved_image:'+image_id,'sha256':hashlib.sha256(data).hexdigest(),**self._image_sources.get(image_id,{})}],
                              {'image_id':image_id,'image_supplied_to_model':True,
                               'ocr_status':'local_text_extracted_unverified' if ocr.strip() else 'pending_model_response_verification',
                               'local_ocr_text':ocr,'ocr_issues':ocr_issues,'independently_verified':False,'vision_render_sha256':hashlib.sha256(pixels).hexdigest(),'source_image_sha256':hashlib.sha256(data).hexdigest(),
                               'email_candidates':contact_hypotheses['email_candidates'] if contact_hypotheses else re.findall(r'[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}',ocr),
                               'preferred_ocr_email_unverified':contact_hypotheses['preferred_candidate'] if contact_hypotheses else None,
                               'ocr_hypotheses':{k:v for k,v in contact_hypotheses.items() if k!='render'} if contact_hypotheses else None,
                               'phone_candidates':[m.group() for m in PHONE.finditer(ocr)][:10],
                               'date_candidates':classify_dates_with_evidence(ocr,self._image_sources.get(image_id,{}).get('source_url') or '',max_candidates=10)}),part
        except (OSError,ValueError,PermissionError) as exc:
            return ToolResult('blocked',[],{},type(exc).__name__),None

    def translate_and_extract(self,document_url):
        from copy import deepcopy
        res=deepcopy(self.inspect_document(document_url))
        if res.status not in ('success','partial') or not res.facts.get('excerpts'):return res
        res.facts['translation_status']='original_text_supplied_to_model_translation_required'
        res.facts['original_excerpts_preserved']=True
        res.facts['fields_without_evidence_stay_null']=True
        return res

    def verify_status_and_deadline(self):
        status=self.tender.get('procurement') or {}
        assessment=self.tender.get('assessment') or {}
        proposals=[];typed_dates=[];status_signals=[];fetch_status='not_requested';source_checks=[]
        url=self._direct_url()
        if url and self.reader:
            obj,err=self._fetch(url)
            fetch_status=err or 'fetched'
            if obj:
                txt=visible_text(obj['content'],obj['content_type'])
                typed_dates.extend(classify_dates_with_evidence(txt,url))
                proposals.extend(parse_dates_with_evidence(txt,url))
                if obj['content'].startswith((b'%PDF',b'PK')):
                    direct=self.inspect_document(url)
                    proposals.extend(direct.facts.get('deadline_candidates',[]))
                    typed_dates.extend(direct.facts.get('typed_date_observations',[]))
                    source_checks.append({'url':url,'status':direct.status,'error':direct.error_code,'reason':direct.facts.get('reason')})
                for x in proposals:x.update(checked_at=obj['checked_at'],sha256=obj['sha256'])
                source_checks.append({'url':url,'status':'fetched','sha256':obj['sha256']})
                if obj['content_type']=='text/html':
                    docs,imgs=self._discover_notice_media(obj['content'],url)
                    self._linked_docs=list(dict.fromkeys(self._linked_docs+docs))
                if STATUS_TERMINAL.search(txt):
                    m=STATUS_TERMINAL.search(txt)
                    status_signals.append({'status_candidate':m.group(),
                         'source_url':url,'original_excerpt':txt[max(0,m.start()-70):m.end()+65],
                         'unconfirmed_for_this_specific_tender':True})
            else:source_checks.append({'url':url,'status':'blocked','error':err})
        # When no confirmed submission deadline exists, examine linked documents.
        # Do not use an application/registration cutoff as a bid deadline.
        if self.reader or not status.get('deadline_date') or not self._evidence('procurement.deadline'):
            urls=list(dict.fromkeys([d['url'] for d in self.tender.get('documents',[]) if d.get('url')]+self._linked_docs))
            for link in urls[:3]:
                result=self.inspect_document(link)
                typed_dates.extend(result.facts.get('typed_date_observations',[]))
                for candidate in result.facts.get('deadline_candidates',[]):
                    candidate=dict(candidate)
                    if link in self._fetch_cache:candidate['checked_at']=self._fetch_cache[link]['checked_at']
                    proposals.append(candidate)
                source_checks.append({'url':link,'status':result.status,
                        'error':result.error_code,'reason':result.facts.get('reason')})
        unique=[];seen=set()
        for x in proposals:
            key=(x.get('source_url'),x.get('deadline_date_proposed'),x.get('deadline_time_proposed'))
            if key not in seen:seen.add(key);unique.append(x)
        deadline_proof=bool(self._evidence('procurement.deadline_date')) and bool(status.get('deadline_date'))
        return ToolResult('success' if (unique or deadline_proof) else 'partial',
            self._evidence('procurement.')+[{**x,'field_path':'procurement.deadline_date','excerpt':x.get('original_excerpt')} for x in unique[:8]],{
                'published':status.get('published_on'),'deadline_date':status.get('deadline_date'),
                'deadline_time':status.get('deadline_time'),'deadline_timezone':status.get('deadline_timezone'),
                'official_status':status.get('status'),'central_routing':assessment.get('decision'),
                'deadline_proposals':unique[:10],'typed_date_observations':typed_dates[:20],'terminal_status_signals':status_signals,
                'checked_at':datetime.now(timezone.utc).isoformat(),
                'uncertainty_reason':'candidate_dates_require_independent_verification' if unique else 'no_confirmed_new_deadline',
                'network_result':fetch_status,'source_checks':source_checks,
                'time_of_registration_is_not_bid_deadline':True,
                'no_auto_active_promotion':True,
            })

    def _discover_notice_media(self,blob,base_url):
        from lxml import etree, html
        try:doc=html.fromstring(blob)
        except (etree.ParserError,ValueError,TypeError):return [],[]
        documents=attachment_links(blob,base_url,self.policy);images=[]
        for img in doc.xpath('//img[@src]'):
            parent=img.getparent()
            # MEA renders the label in one table cell and the email image in another.
            rows=img.xpath('ancestor::tr[1]')
            row_context=rows[0].text_content()[:250] if rows else ''
            context=' '.join([img.get('alt') or '',img.get('title') or '',row_context,
                parent.text_content()[:120] if parent is not None else ''])
            if re.search(r'e-?mail|correio|อีเมล|อีเมล์|почт',context,re.I):
                link=urljoin(base_url,img.get('src'))
                if self.policy.permitted(link) and link not in images:images.append(link)
        return documents,images[:2]

    def search_official_contact(self):
        existing=[]
        for c in self.tender.get('contacts') or []:
            existing.append({'name':c.get('name'),'email':c.get('email'),'phone':c.get('phone'),
                   'role':c.get('role'),'verified':c.get('verified',False),
                   'evidence_url':c.get('evidence_url')})
        url=self._direct_url();leads=[];errors=[];searched=[];image_ids=[k for k,v in self._image_sources.items() if v.get('kind')=='inline_contact_email_image']
        if url and self.reader:
            page,err=self._fetch(url)
            if err:errors.append({'url':url,'reason':err})
            if page:
                searched.append(url)
                details = self.source_details()
                found_url = details.get('url') or url
                body = details.get('text') or visible_text(page['content'],page['content_type'])
                leads.extend({**lead,'checked_at':page['checked_at']} for lead in
                             details.get('contacts') or contact_evidence(body,found_url,notice_specific=True))
                if page['content'].startswith((b'%PDF',b'PK')):
                    direct=self.inspect_document(url)
                    leads.extend(direct.facts.get('contact_leads',[]))
                    image_ids.extend(direct.facts.get('image_ids_for_vision',[]))
                if page['content_type']=='text/html':
                    self._linked_contact_urls=official_anchors(page['content'],url,self.policy)
                    self._linked_docs,self._linked_images=self._discover_notice_media(page['content'],url)
                    # Prioritize linked procurement-contact pages, but do not
                    # follow arbitrary links or a second hop.
                    for link in self._linked_contact_urls[:1]:
                        follow,followerr=self._fetch(link,allow_extra=True)
                        if followerr:errors.append({'url':link,'reason':followerr});continue
                        searched.append(link)
                        leads.extend(contact_evidence(visible_text(follow['content'],follow['content_type']),link,notice_specific=False))
                    # OCR is a separate model step; fetch only exact linked image.
                    for img_url in self._linked_images[:1]:
                        loaded,imgerr=self._fetch(img_url,allow_extra=True)
                        if imgerr:errors.append({'url':img_url,'reason':imgerr});continue
                        mime=loaded['content_type']
                        if mime not in ('image/png','image/jpeg','image/webp'):continue
                        ext={'image/png':'.png','image/jpeg':'.jpg','image/webp':'.webp'}[mime]
                        key='official_contact_'+loaded['sha256'][:18]
                        path=Path(self._scratch.name)/(key+ext)
                        if len(loaded['content'])<=3_000_000:
                            path.write_bytes(loaded['content'])
                            self._runtime_images[key]=path;image_ids.append(key)
                            self._image_sources[key]={'source_url':img_url,'checked_at':loaded['checked_at'],'sha256':loaded['sha256']}
        # First two already captured or directly linked tender PDFs also matter;
        # parse them read-only and preserve contacts even when email is absent.
        docs=sorted(self.tender.get('documents') or [],key=lambda d:d.get('title')!='Official procurement contact email image')
        pdf_urls=[x.get('url') for x in docs if x.get('url')]
        pdf_urls += self._linked_docs
        for link in list(dict.fromkeys(pdf_urls))[:2]:
            info=self.inspect_document(link)
            leads.extend(info.facts.get('contact_leads') or [])
            if info.status=='success' or info.facts.get('excerpts'):searched.append(link)
            if info.status!='success':errors.append({'url':link,'reason':info.facts.get('reason') or info.error_code or 'partial_document'})
            image_ids.extend(info.facts.get('image_ids_for_vision',[]))
        unique=[];seen=set()
        for c in leads:
            key=(str(c.get('email')).lower(),c.get('evidence_url'))
            if key in seen:continue
            seen.add(key);unique.append(c)
        verified_existing=any(x.get('email') and x.get('verified') for x in existing)
        return ToolResult('success' if verified_existing or unique or image_ids else 'partial',
            self._evidence('contacts.')+
            [{'source_url':x['evidence_url'],'location':x.get('location') or 'official text email context',
              'excerpt':x['original_excerpt'],'field_path':'contacts.email' if x.get('procurement_role_verified') else None,
              'checked_at':x.get('checked_at') or self._fetch_cache.get(x['evidence_url'],{}).get('checked_at'),
              'sha256':x.get('sha256') or self._fetch_cache.get(x['evidence_url'],{}).get('sha256')} for x in unique if x.get('evidence_url')][:20],
            {'contacts_existing':existing,'new_contact_candidates':unique[:20],
             'official_pages_checked':searched,'network_issues':errors,
             'image_ids_for_vision':list(dict.fromkeys(image_ids)),
             'contact_extraction_status':'text_candidates_require_verification' if unique else ('image_pending_ocr' if image_ids else 'no_new_contact_text'),
             'confirmed_email_present':any(x.get('email') and x.get('verified') for x in existing),
             'new_verified_email_count':0,
             'no_contact_is_not_rejection':True,
             'new_leads_require_attribution_before_contact_verification':True})

    def assess_commercial_relevance(self):
        from integration.commercial import initial_assessment
        planned=self.tender.get('record_type')=='planned_project_proposal'
        p=self.tender.get('project') or {}
        title=self.tender.get('title_original') if planned else p.get('title')
        description=self.tender.get('description_original') if planned else p.get('description')
        cats,relevance,demand,line=initial_assessment(title,description)
        # Broader multilingual collector-screening rules may add relevant
        # feeder/insulator/fitting signals, but are NEVER final qualification.
        try:
            from collectors.common.relevance import assess as screening_assess
            screening=screening_assess(title,description)
        except ImportError:
            screening={'verdict':'not_checked','reason':'collector_rules_unavailable'}
        # Existing collector screening historically excluded underground-only.
        # New business scope expressly retains UGC/SKTT as potential, even if
        # the power-line product BOM has not yet been verified.
        if 'underground_cable' in cats and screening['verdict']=='excluded':
            screening={**screening,'verdict':'needs_documents',
                'reason':'UGC retained by expanded industrial supplier scope; component demand unconfirmed'}
        if not cats and screening['verdict'] in ('relevant','needs_documents'):
            relevance='potential'
        return ToolResult('success',self._evidence('project.') or list(self.tender.get('evidence') or [])[:10],{
            'categories':cats,'relevance':'potential' if planned and relevance in ('unknown','uncertain') else relevance,
            'screening_context':screening,
            'product_demand':demand,'line_flag':line,
            'project_stage':'planned_project' if planned else 'procurement',
            'retained_even_if_product_demand_unconfirmed':True,
            'caution':'Deterministic textual hypothesis; verify product specifications separately',
        })

    def browse_official_source(self):
        if not self.reader:return ToolResult('blocked',[],{},'network_not_enabled')
        url=self._direct_url()
        try:
            from .browser_research import render_official_page
            html,text=render_official_page(self.reader,url)
            docs,_=self._discover_notice_media(html,url)
            self._linked_docs=list(dict.fromkeys(self._linked_docs+docs))
            ev={'source_url':url,'location':'Rendered HTML','excerpt':text[:500],'sha256':hashlib.sha256(html).hexdigest()}
            return ToolResult('success' if text else 'partial',[ev],{'documents':[{'url':d,'title':'Official linked document'} for d in docs],'excerpts':[{'text':text[:1500],'locator':'Rendered HTML'}],'browser_read_only':True,'no_auto_active_promotion':True})
        except Exception as exc:
            return ToolResult('partial',[],{'reason':type(exc).__name__},'browser_unavailable')

    def execute(self,name,arguments):
        arguments=arguments if isinstance(arguments,dict) else {}
        if name=='browse_official_source':return self.browse_official_source(),None
        if name=='inspect_tender':return self.inspect_tender(),None
        if name=='inspect_document':return self.inspect_document(arguments.get('document_url','')),None
        if name=='extract_image_text':return self.extract_image_text(arguments.get('image_id',''))
        if name=='translate_and_extract':return self.translate_and_extract(arguments.get('document_url','')),None
        if name=='verify_status_and_deadline':return self.verify_status_and_deadline(),None
        if name=='search_official_contact':return self.search_official_contact(),None
        if name=='assess_commercial_relevance':return self.assess_commercial_relevance(),None
        return ToolResult('blocked',[],{},'unknown_tool'),None


TOOL_SPECS=[
    {'type':'function','function':{'name':name,'description':description,
      'parameters':{'type':'object','additionalProperties':False,
                    'properties':props,'required':list(props)}}}
    for name,description,props in [
        ('inspect_tender','Read exact official tender/project identity and missing fields',{}),
        ('inspect_document','Read an already linked official PDF or saved document; identify scans',{'document_url':{'type':'string'}}),
        ('extract_image_text','Supply an approved image to vision model on the next turn, then validate OCR evidence',{'image_id':{'type':'string'}}),
        ('translate_and_extract','Supply original-language official document and locators for model extraction',{'document_url':{'type':'string'}}),
        ('verify_status_and_deadline','Read previously saved evidence and safely check the same official notice for date/status candidates',{}),
        ('search_official_contact','Research only the approved official tender page and directly linked procurement contact pages',{}),
        ('assess_commercial_relevance','Classify OHL, UGC, insulators, fittings, grid projects and planned projects without discarding unknowns',{}),
    ]]

BROWSER_TOOL={'type':'function','function':{'name':'browse_official_source','description':'Render the exact official tender or plan page in a bounded read-only browser if ordinary source data is insufficient. Find directly linked official documents. No general web search or login.','parameters':{'type':'object','properties':{},'required':[],'additionalProperties':False}}}
