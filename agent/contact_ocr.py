"""Bounded OCR hypotheses on official contact images; no automatic verification."""
from collections import Counter
import re,subprocess,hashlib,time
from pathlib import Path
from PIL import Image,ImageOps

EMAIL=re.compile(r'[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}')
WHITELIST='abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789._%+-@'

def contact_ocr(path,directory,*,max_seconds=12):
    started=time.monotonic();directory=Path(directory);directory.mkdir(parents=True,exist_ok=True)
    with Image.open(path) as im:
        if im.width*im.height>8_000_000:raise ValueError('image_pixel_budget')
        fg=im.convert('RGBA');bg=Image.new('RGBA',fg.size,'white');bg.alpha_composite(fg)
        gray=bg.convert('L')
    variants=[];votes=Counter();render=None
    for scale,threshold in [(3,None),(4,None),(3,200),(4,200)]:
        remaining=max_seconds-(time.monotonic()-started)
        if remaining<=0:break
        image=ImageOps.autocontrast(gray.resize((min(gray.width*scale,1800),min(gray.height*scale,800)),Image.Resampling.LANCZOS))
        image=ImageOps.expand(image,border=10,fill=255)
        if threshold is not None:image=image.point(lambda x:255 if x>threshold else 0)
        target=directory/f'contact_{scale}_{threshold}.png';image.save(target)
        if render is None:render=target
        entry={'scale':scale,'threshold':threshold,'render_sha256':hashlib.sha256(target.read_bytes()).hexdigest()}
        try:
            proc=subprocess.run(['tesseract',str(target),'stdout','-l','eng','--psm','7','-c','tessedit_char_whitelist='+WHITELIST],capture_output=True,text=True,timeout=min(3.0,remaining))
            candidate=proc.stdout.strip()
            entry.update(exit=proc.returncode,text=candidate[:500])
            if proc.returncode==0 and EMAIL.fullmatch(candidate):
                votes[candidate]+=1;entry['email']=candidate
        except (OSError,subprocess.TimeoutExpired) as exc:entry['error']=type(exc).__name__
        variants.append(entry)
    ordered=sorted(votes.items(),key=lambda x:(-x[1],x[0]))
    preferred=ordered[0][0] if ordered and ordered[0][1]>=2 and (len(ordered)==1 or ordered[0][1]>ordered[1][1]) else None
    return {'preferred_candidate':preferred,'email_candidates':[v for v,_ in ordered],'votes':dict(ordered),
            'variants':variants,'independently_verified':False,'render':render}
