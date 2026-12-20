"""Resolve collector-downloaded artifacts only after source URL, path and SHA-256 checks."""
import hashlib,json
from pathlib import Path

def verified_local_documents(db,record_id,root):
    if root is None:return {}
    base=Path(root).resolve()
    row=db.db.execute('SELECT raw_json FROM leads WHERE record_id=?',(record_id,)).fetchone()
    if not row or not row[0]:return {}
    raw=json.loads(row[0]);record=db.get(record_id) or {}
    allowed={d.get('url') for d in record.get('documents',[])}
    output={}
    for d in (raw.get('raw_payload') or {}).get('documents',[]):
        if d.get('download_status')!='downloaded' or d.get('source_url') not in allowed or not d.get('local_path') or not d.get('sha256'):continue
        try:
            p=Path(d['local_path']).resolve()
            if not p.is_relative_to(base) or not p.is_file() or p.stat().st_size>20_000_000:continue
            if hashlib.sha256(p.read_bytes()).hexdigest()!=d['sha256']:continue
            output[d['source_url']]=p
        except OSError:continue
    return output


def verified_local_contact_images(db,record_id,root):
    """Return original source-bound inline images, never a PDF page as email."""
    if root is None:return {}
    base=Path(root).resolve()
    row=db.db.execute('SELECT raw_json FROM leads WHERE record_id=?',(record_id,)).fetchone()
    if not row or not row[0]:return {}
    raw=json.loads(row[0]);payload=raw.get('raw_payload') or {}
    record=db.get(record_id) or {};source=record.get('source') or {}
    url=source.get('tender_url')
    detail=payload.get('verified_detail') or {}
    if source.get('source_id')!='th_mea' or not url or payload.get('detail_url')!=url or str(detail.get('source_id'))!=str(raw.get('source_tender_id')):return {}
    result={}
    for item in payload.get('contact_images',[]):
        if item.get('kind')!='inline_contact_email_image' or item.get('notice_url')!=url or item.get('source_url')!=url or not item.get('location') or not item.get('notice_sha256'):continue
        try:
            p=Path(item['local_path']).resolve()
            if not p.is_relative_to(base) or not p.is_file() or p.stat().st_size>3_000_000:continue
            if hashlib.sha256(p.read_bytes()).hexdigest()!=item['sha256']:continue
            result['official_contact_'+item['sha256'][:18]]={'path':p,'notice_path':item.get('notice_local_path'),'source':{k:v for k,v in item.items() if k not in {'local_path','notice_local_path'}}}
        except (OSError,KeyError,TypeError,ValueError):continue
    return result
