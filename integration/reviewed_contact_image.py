"""Independent exact-image review; no model text or generic OCR can verify itself."""
from datetime import datetime,timedelta,timezone
import hashlib,json,base64,re
from pathlib import Path
from lxml import html
from agent.contact_ocr import contact_ocr,EMAIL
from agent.local_evidence import verified_local_contact_images
from collectors.thailand.mea_contact import LABEL
from integration.evidence_enrichment import apply_review

def evaluate(db,rid,root,label,*,now=None):
    now=now or datetime.now(timezone.utc)
    r=db.get_enriched(rid);result={'status':'pending','record_id':rid,'accepted':False}
    def reject(why):return {**result,'reason':why}
    if not r or r['source']['source_id']!='th_mea' or r['source']['tender_url']!=label.get('notice_url'):
        return reject('wrong_tender')
    for image in verified_local_contact_images(db,rid,root).values():
        meta=image['source'];p=image['path']
        if meta['sha256']!=label.get('sha256') or meta['location']!=label.get('location'):continue
        if not EMAIL.fullmatch(label.get('email') or ''):return reject('invalid_transcription')
        # Revalidate original notice bytes, DOM position and the pixels, not
        # only a copied metadata claim in the CollectorRun.
        try:
            notice=Path(image['notice_path']).resolve()
            if not notice.is_relative_to(Path(root).resolve()) or notice.stat().st_size>8_000_000:return reject('notice_path')
            blob=notice.read_bytes()
            if hashlib.sha256(blob).hexdigest()!=meta['notice_sha256']:return reject('notice_hash')
            tree=html.fromstring(blob.decode('utf-8'))
            nodes=tree.xpath(meta['location'])
            if len(nodes)!=1 or nodes[0].tag!='img':return reject('image_locator')
            src=nodes[0].get('src','')
            if not re.fullmatch(r'data:image/(?:png|jpeg|webp);base64,[A-Za-z0-9+/=\s]+',src):return reject('image_not_inline')
            data=base64.b64decode(''.join(src.split(',',1)[1].split()),validate=True)
            if hashlib.sha256(data).hexdigest()!=meta['sha256']:return reject('pixel_binding')
            rows=nodes[0].xpath('ancestor::tr[1]')
            if not rows or not LABEL.search(rows[0].text_content()):return reject('contact_role')
            titles=tree.xpath('//table[contains(@class,"detailTable")]//tr[th[contains(.,"ชื่อโครงการที่จัดซื้อจัดจ้าง")]]/td')
            if len(titles)!=1 or ' '.join(titles[0].text_content().split())!=' '.join(r['project']['title'].split()):return reject('notice_title')
            checked=datetime.fromisoformat(meta['checked_at'].replace('Z','+00:00'))
            if not checked.tzinfo or not timedelta(0)<=now-checked<=timedelta(hours=48):return reject('stale_image_observation')
        except (OSError,ValueError,TypeError,KeyError,IndexError):return reject('missing_or_invalid_original_notice')
        import tempfile
        with tempfile.TemporaryDirectory() as scratch:
            ocr=contact_ocr(p,scratch)
        result.update(image_sha256=meta['sha256'],notice_sha256=meta['notice_sha256'],
                      preferred=ocr['preferred_candidate'],independent_expected=label['email'],
                      exact_match=ocr['preferred_candidate']==label['email'],review_method=label.get('review_method'))
        if not result['exact_match']:return reject('ocr_exact_mismatch')
        # This is a reviewed image-derived transcription, not a claim the
        # address appears literally in HTML text and not a deliverability test.
        proof={'source_url':meta['notice_url'],'location':meta['location']+' image SHA256 '+meta['sha256'],
               'excerpt':'[Independently reviewed image transcription] '+meta['contact_label']+' '+label['email'],
               'source_checked_at':meta['checked_at'],'image_sha256':meta['sha256'],'notice_sha256':meta['notice_sha256']}
        contact={'name':None,'role':'MEA procurement notice contact','email':label['email'],'phone':None,'official_channel_url':None,
                 'kind':'tender_specific','verified':True,'evidence_url':meta['notice_url'],'evidence_location':proof['location']}
        patch={'accepted':[{'field':'contacts.email','value':contact,'proof':proof,'accepted_at':meta['checked_at']}],'rejected':[]}
        from integration.unified_registry import _sha,_json
        revision=db.db.execute('SELECT revision_hash FROM leads WHERE record_id=?',(rid,)).fetchone()[0]
        key=_sha({'revision':revision,'image':meta['sha256'],'review':label})
        if db.db.execute('SELECT 1 FROM fact_reviews WHERE record_id=? AND review_hash=?',(rid,key)).fetchone():
            return {**result,'status':'verified','accepted':True,'replayed':True,'review_hash':key}
        updated=apply_review(r,patch,now=now)
        with db.db:
            db.db.execute('INSERT INTO fact_reviews VALUES (?,?,?,?,?,?,?,?,?)',
                          (rid,key,revision,now.isoformat(),'independent_image_review_not_llm',_json(label),_json([proof]),_json(patch),_json(updated)))
            db.db.execute('UPDATE candidate_inbox SET tender_json=? WHERE record_id=?',(_json(updated),rid))
        db.refresh_route(rid,now=now)
        return {**result,'status':'verified','accepted':True,'review_hash':key}
    return reject('reviewed_image_not_found')
