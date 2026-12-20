"""Attribute evidence in a planning publication to the specific project card."""

import re
from pathlib import Path


PDF_PAGE = re.compile(r'\bPDF page (\d+)\b', re.I)
MILESTONE = re.compile(
    r'(?:expected\s+in[ -]?service(?:\s+date)?|(?:expected|target|project)\s+completion(?:\s+date)?|'
    r'planned\s+(?:completion|commissioning)(?:\s+date)?|'
    r'(?:puesta|entrada)\s+en\s+servicio|fecha\s+(?:prevista\s+)?de\s+(?:terminaci[oó]n|finalizaci[oó]n)|'
    r'entrada\s+em\s+opera[cç][aã]o|previs[aã]o\s+de\s+conclus[aã]o|'
    r'devreye\s+alma|hizmete\s+giri[şs]|tamamlanma\s+tarihi|'
    r'target\s+operasi|target\s+penyelesaian|กำหนดแล้วเสร็จ|กำหนดจ่ายไฟ)'
    r'\s*[:–-]?\s*(?:(?:en|in|em|by)\s+)?(?P<date>20\d{2}(?:-\d{2}-\d{2})?(?![\d/-])|'
    r'\d{1,2}[./-]\d{1,2}[./-]20\d{2}(?!\d)|'
    r'(?:\d{1,2}\s+(?:de\s+)?)?[^\W\d_]{3,12}\s+(?:de\s+)?20\d{2})', re.I)


def project_analysis_sources(plan, documents, *, specific_urls=(), workbench=None):
    """Use exact original project blocks in shared plans, never neighboring projects."""
    source = plan.get('official_plan_url')
    evidence = [item for item in plan.get('evidence') or [] if item.get('source_url') == source]
    title = ' '.join((plan.get('title_original') or '').split())
    result = []
    for doc in documents:
        url = doc.get('url')
        if doc.get('manual_upload') or (url in specific_urls and source != url):
            result.append(doc)
            continue
        pages = []
        source_pages = doc['pages']
        if url == source and doc.get('source_format') == 'pdf' and workbench:
            page_numbers = {int(match[1]) for item in evidence if (match := PDF_PAGE.search(item.get('locator') or ''))}
            if page_numbers:
                source_pages = _plan_pdf_pages(workbench, doc, page_numbers)
        for page in source_pages:
            lines = page.get('text') or ''
            body = ' '.join(lines.split())
            if url == source:
                for item in evidence:
                    match = PDF_PAGE.search(item.get('locator') or '')
                    excerpt = ' '.join((item.get('original_excerpt') or '').split())
                    if not match or page['page'] != int(match[1]) or not excerpt:
                        continue
                    if quoted := re.search(re.escape(excerpt), body, re.I):
                        pages.append({**page, 'text': quoted[0]})
                        break
            elif len(title) >= 12:
                # An attachment referenced from a project page can still be a
                # multi-project report. Use only paragraphs naming the project.
                paragraphs = (' '.join(part.split()) for part in re.split(r'\n\s*\n', lines))
                matches = [part for part in paragraphs if len(part) <= 1800 and title.casefold() in part.casefold()]
                if matches:
                    pages.append({**page, 'text': '\n\n'.join(matches)})
        if pages:
            result.append({**doc, 'pages': pages, 'project_excerpt_only': True})
    return result


def _plan_pdf_pages(workbench, doc, page_numbers):
    """Read the same PDF text order used by the planning collectors."""
    import fitz
    from agent.document_workbench import bundle_original

    by_page = {page['page']: page for page in doc['pages'] if page['page'] in page_numbers}
    try:
        with fitz.open(bundle_original(Path(workbench) / doc['source_sha256'])) as pdf:
            return [{**by_page.get(number, {}), 'page': number, 'text': pdf[number-1].get_text(),
                     'method': 'embedded_text'} for number in sorted(page_numbers) if 1 <= number <= len(pdf)] or list(by_page.values())
    except (OSError, ValueError, RuntimeError):
        return list(by_page.values())


def project_milestones(documents):
    """Extract explicitly labeled implementation dates, with their original quotes."""
    result = {}
    for doc in sorted(documents, key=lambda item: bool(item.get('manual_upload'))):
        for page in doc['pages']:
            original = ' '.join((page.get('text') or '').split())
            for match in MILESTONE.finditer(original):
                value = match['date']
                key = (value, bool(doc.get('manual_upload')))
                result.setdefault(key, {'value': value, 'quote': match[0], 'page': page['page'],
                                        'url': doc.get('url'), 'sha256': doc['source_sha256'],
                                        'manual_upload': bool(doc.get('manual_upload'))})
    return list(result.values())[:16]
