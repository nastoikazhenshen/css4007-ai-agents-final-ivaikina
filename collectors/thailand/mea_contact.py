"""Exact MEA contact image embedded in the identity-checked public notice."""
import base64,hashlib,re,io
from pathlib import Path
from PIL import Image
LABEL=re.compile(r'e\s*-?\s*mail|อีเมล|อีเมล์|อีเม็ล|จดหมายอิเล็กทรอนิกส์',re.I)

def inline_contact_images(tree,notice_url,html_bytes,directory):
    result=[]
    digest_notice=hashlib.sha256(html_bytes).hexdigest()
    notice_path=Path(directory)/'contact_images'/(digest_notice+'.html')
    for tr in tree.xpath('//table[contains(@class,"detailTable")]//tr'):
        label=' '.join(' '.join(tr.xpath('./th//text()|./td[1]//text()')).split())[:250]
        if not LABEL.search(label):continue
        for img in tr.xpath('.//img[@src]'):
            m=re.fullmatch(r'data:image/(png|jpeg|webp);base64,([A-Za-z0-9+/=\s]+)',img.get('src') or '')
            if not m or len(m[2])>4_000_000:continue
            try:
                data=base64.b64decode(''.join(m[2].split()),validate=True)
                if len(data)>3_000_000:continue
                with Image.open(io.BytesIO(data)) as im:
                    if im.format.lower()!=m[1] or im.width*im.height>8_000_000:continue
                    im.verify()
            except (OSError,ValueError,Image.DecompressionBombError):continue
            digest=hashlib.sha256(data).hexdigest()
            path=Path(directory)/'contact_images'/(digest+'.'+('jpg' if m[1]=='jpeg' else m[1]))
            path.parent.mkdir(parents=True,exist_ok=True);path.write_bytes(data);notice_path.write_bytes(html_bytes)
            result.append({'source_url':notice_url,'notice_url':notice_url,'location':tree.getroottree().getpath(img),
                           'sha256':digest,'notice_sha256':hashlib.sha256(html_bytes).hexdigest(),
                           'contact_label':label,'local_path':str(path.resolve()),'notice_local_path':str(notice_path.resolve()),'kind':'inline_contact_email_image'})
            if len(result)>=2:return result
    return result
