"""Role checks on original source text, independent of a model's guesses."""
import re
NON_BUYER=re.compile(
    r"(?:bidder(?:'s)?|supplier(?:'s)?|vendor(?:'s)?|successful bidder|contractor(?:'s)?|"
    r"adjudicatario|proveedor|licitante|contratista|fornecedor|contratad[oa]|"
    r"istekli|yuklenici|yüklenici|penyedia|peserta|ผู้เสนอราคา|ผู้รับจ้าง)"
    r"\s*(?:contact(?: person)?|e-?mail|correo(?: electr[oó]nico)?|contato|e-posta|alamat email|อีเมล)"
    r"|(?:e-?mail|correo(?: electr[oó]nico)?|contato)\s+(?:of|do|da|del|de la)\s+"
    r"(?:bidder|supplier|vendor|adjudicatario|proveedor|licitante|fornecedor|contratad[oa])",re.I)
EMAIL=re.compile(r'[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}')

def same_email(a,b):
    """Preserve local-part spelling; DNS domain case is immaterial."""
    if not isinstance(a,str) or not isinstance(b,str) or '@' not in a or '@' not in b:return False
    al,ad=a.rsplit('@',1);bl,bd=b.rsplit('@',1)
    return al==bl and ad.lower()==bd.lower()

def non_buyer_contact(text,email):
    matches=list(EMAIL.finditer(text or ''))
    for i,m in enumerate(matches):
        if not same_email(m.group(),email):continue
        start=max(m.start()-150,matches[i-1].end() if i else 0)
        if NON_BUYER.search(text[start:m.start()]):return True
    return False
