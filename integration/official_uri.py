"""Official URL normalization and public links for review.

Argentina CONTRATAR returns anonymous direct tender URLs with an unescaped
pipe inside a query token. RFC3986 JSON Schema validation disallows literal
'|'; percent-encoding it does not change the underlying query token bytes.
The original URI always remains verbatim in CollectorRun/raw SQLite revisions.
Do NOT rewrite host, scheme, query semantics, source identity or unrelated URLs.
"""
from __future__ import annotations
import copy
import re
from urllib.parse import urlsplit


_COMPRAS_PAGE = "https://cnetmobile.estaleiro.serpro.gov.br/comprasnet-web/public/compras/acompanhamento-compra?compra="
_COMPRAS_LINK = re.compile(re.escape(_COMPRAS_PAGE) + r"[0-9]{17}")
_PNCP_PURCHASE = re.compile(
    r"https://pncp\.gov\.br/(?:api/(?:consulta|pncp)/v1/orgaos/([0-9]{14})/compras|"
    r"app/editais/([0-9]{14}))/([0-9]{4})/([0-9]+)"
)


def brazil_public_tender_page(source_id, tender_url, raw):
    """Resolve the human-facing page without changing the source of verification."""
    if source_id not in {"br_pncp", "br_compras"}:
        return None
    match = _PNCP_PURCHASE.fullmatch(tender_url or "")
    if not match:
        return None
    payload = raw.get("raw_payload")
    if not isinstance(payload, dict):
        payload = {}
    for field in ("verified_detail", "source_record"):
        info = payload.get(field)
        if isinstance(info, dict):
            original = info.get("linkSistemaOrigem")
            if isinstance(original, str) and _COMPRAS_LINK.fullmatch(original):
                return original
    source = payload.get("source_record")
    if source_id == "br_compras" and isinstance(source, dict):
        compra_id = source.get("idCompra")
        if isinstance(compra_id, str) and re.fullmatch(r"[0-9]{17}", compra_id):
            return _COMPRAS_PAGE + compra_id
    api_cnpj, page_cnpj, year, sequence = match.groups()
    return f"https://pncp.gov.br/app/editais/{api_cnpj or page_cnpj}/{year}/{sequence}"


def encoded_official_uri(url):
    if not isinstance(url,str) or '|' not in url:
        return url
    try:
        p=urlsplit(url)
        if p.scheme!='https' or p.hostname not in {'contratar.gob.ar','www.contratar.gob.ar'} or p.username or p.password or p.port not in (None,443):
            return url
    except ValueError:
        return url
    # Explicitly encode ONLY characters disallowed by the canonical URI schema.
    return url.replace('|','%7C')


def normalize_tender_urls(record):
    """Return an independent normalized object; never mutate original input."""
    value=copy.deepcopy(record)
    if not isinstance(value,dict) or value.get('record_type')=='planned_project_proposal':
        return value
    source=value.get('source') or {}
    for name in ('source_url','tender_url'):
        if name in source:source[name]=encoded_official_uri(source[name])
    for collection,fields in [('documents',('url',)),('contacts',('official_channel_url','evidence_url')),
                              ('evidence',('source_url',))]:
        for item in value.get(collection) or []:
            if isinstance(item,dict):
                for name in fields:
                    if name in item:item[name]=encoded_official_uri(item[name])
    return value


def normalized_ar_collector_run(run):
    """Only normalize known URI escape defects at a stage-one validation boundary.

    The returned CollectorRun copy may validate; the original captured run must
    remain stored unchanged. No access restrictions are bypassed.
    """
    if not isinstance(run,dict) or run.get('source_id')!='ar_contratar':
        return run
    value=copy.deepcopy(run)
    for notice in value.get('tenders') or []:
        if not isinstance(notice,dict):continue
        for field in ('tender_url','listing_url'):
            notice[field]=encoded_official_uri(notice.get(field))
        for doc in notice.get('documents') or []:
            if isinstance(doc,dict):doc['url']=encoded_official_uri(doc.get('url'))
        for contact in notice.get('contact_hints') or []:
            if isinstance(contact,dict):contact['source_url']=encoded_official_uri(contact.get('source_url'))
    return value


def discovery_identity(row):
    """Compare only the recognized official source's encoded URI token."""
    from urllib.parse import unquote
    url = row.get("official_url") or ""
    if row.get("source_id") == "ar_contratar":
        url = unquote(url)
    return row.get("source_id"), url
