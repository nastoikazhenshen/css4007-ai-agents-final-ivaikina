"""Bounded, resumable extraction of original PDF page text.

Cache is optional, private runtime state, keyed by source bytes and parser version.
A changed document never reuses old pages. Cache is not a source of new facts.
"""
import hashlib,json,os,tempfile
from pathlib import Path
import fitz

VERSION='page-text-v1'

def extract_pdf_pages(path, *, cache_root=None, max_pages=100, max_chars=20000):
    path=Path(path)
    digest=hashlib.sha256(path.read_bytes()).hexdigest()
    parts=[];issues=[];reused=0
    cache=Path(cache_root)/VERSION/digest if cache_root else None
    if cache:cache.mkdir(parents=True,exist_ok=True)
    with fitz.open(path) as pdf:
        total=len(pdf)
        if pdf.needs_pass:
            return {'parts':[],'issues':[{'reason':'encrypted_pdf'}],'pages_total':total,'pages_reused':0,'pages_scanned':0}
        for i in range(min(total,max_pages)):
            p=cache/f'{i:05d}.json' if cache else None
            text=None;truncated=False
            if p and p.is_file():
                try:
                    old=json.loads(p.read_text(encoding='utf-8'))
                    if old.get('sha256')==digest and old.get('page_index')==i and old.get('max_chars')==max_chars and isinstance(old.get('text'),str):
                        text=old['text'];truncated=bool(old.get('truncated'));reused+=1
                except (OSError,ValueError):pass
            if text is None:
                try:original=pdf[i].get_text()
                except (RuntimeError,ValueError):
                    issues.append({'reason':'page_extraction_failed','page':i+1})
                    continue
                text=original[:max_chars];truncated=len(original)>max_chars
                if p:
                    row={'sha256':digest,'page_index':i,'max_chars':max_chars,'text':text,'truncated':truncated}
                    with tempfile.NamedTemporaryFile(mode='w',encoding='utf-8',dir=cache,delete=False) as tmp:
                        json.dump(row,tmp,ensure_ascii=False);name=tmp.name
                    os.replace(name,p)
            if truncated:issues.append({'reason':'page_text_budget','page':i+1})
            parts.append({'text':text,'locator':f'PDF page {i+1}','sha256':digest,
                          'format':'pdf','pages':1,'page_index':i,'needs_ocr':len(text.strip())<20})
        if total>max_pages:issues.append({'reason':'page_budget','pages_total':total,'page_limit':max_pages})
    return {'parts':parts,'issues':issues,'pages_total':total,'pages_reused':reused,'pages_scanned':len(parts)}
