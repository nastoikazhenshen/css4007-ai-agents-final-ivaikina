"""Revision-bound commercial assessment with original document citations."""

import re
from pathlib import Path

from agent.document_workbench import stored_translation
from collectors.common.relevance import GRID_SCALE
from integration.sales_priority import HARDWARE, INS, norm, scope_match


WORKFLOW_VERSION = 3
MATCH_LEVEL = {'direct': 2, 'adjacent': 1}
SPECIFIED_INSULATOR = re.compile(
    r'\b(?:aislador(?:es)?|isolador(?:es)?|insulators?)\s+(?:polimeric\w*|polymeric|composite)\b'
    r'|\b(?:polymeric|composite)\s+insulators?\b')
PRIMARY_NETWORK = re.compile(r'\b(?:redes? primarias?|sistemas? de distribucion primaria|primary distribution)\b')
ITEM_QUANTITY = re.compile(r'\b(?:und|unid|units?|uds|pcs)\.?\s+\d')
UNSCOPED_ITEM = re.compile(r'\b(?:no (?:se requiere|incluye)|nao (?:inclui|se exige)|not (?:required|included)|example only|a modo de ejemplo)\b')


def translated_pages(root, documents):
    """Use pages whose translation still matches the extracted original."""
    result = {}
    for doc in documents:
        digest = doc['source_sha256']
        for target in ('en', 'ru'):
            translated = stored_translation(Path(root)/digest, target, doc) or {}
            warnings = {w.get('page') for w in translated.get('quality_warnings', [])}
            for page in translated.get('pages', []):
                if (page.get('status') == 'translated' and page.get('translation')
                        and page['page'] not in warnings):
                    result.setdefault((digest, page['page']), (target, page['translation']))
    return result


def _matching_line(text):
    # Use short contiguous clauses. A mention in a footer should not supply
    # keywords to a different, unrelated part of the document.
    for clause in re.split(r'(?<=[.!?;])\s+|\n\s*\n', text):
        words = ' '.join(clause.split())
        if not 15 <= len(words) <= 700:
            continue
        scope = scope_match(words)
        if scope['category'] in ('line_fittings', 'insulators') and UNSCOPED_ITEM.search(norm(words)):
            continue
        if scope['level'] in MATCH_LEVEL:
            yield scope, words
    # A material schedule or specification may have no sentence punctuation.
    # Score its individual rows before normalizing surrounding table content.
    for line in text.splitlines():
        quote = ' '.join(line.split())
        if not 15 <= len(quote) <= 450:
            continue
        normalized = norm(quote)
        if UNSCOPED_ITEM.search(normalized):
            continue
        if HARDWARE.search(normalized):
            yield {'level': 'direct', 'category': 'line_fittings'}, quote
        if INS.search(normalized) or (SPECIFIED_INSULATOR.search(normalized) and GRID_SCALE.search(normalized)):
            yield {'level': 'direct', 'category': 'insulators'}, quote
        if PRIMARY_NETWORK.search(normalized) and GRID_SCALE.search(normalized):
            yield {'level': 'adjacent', 'category': 'grid_project'}, quote


def evaluate(documents, translations):
    best = {}
    evidence = {}
    ranks = {}
    pages_readable = 0
    for doc in documents:
        for page in doc['pages']:
            original = page.get('text') or ''
            pages_readable += bool(original.strip())
            translation = translations.get((doc['source_sha256'], page['page']))
            original_matches = list(_matching_line(original))
            matches = [(scope, quote, False) for scope, quote in original_matches]
            if translation and not original_matches:
                # A translation can surface a candidate for review. Only an
                # original-language match can establish direct relevance.
                matches.extend(({**scope, 'level': 'adjacent'}, None, True)
                               for scope, _ in _matching_line(translation[1]))
            for scope, quote, translation_only in matches:
                rank = (MATCH_LEVEL[scope['level']], not translation_only)
                old_rank = (MATCH_LEVEL.get(best.get('level'), 0), not best.get('translation_only'))
                category = scope['category']
                item = {'level': scope['level'], 'category': category, 'quote': quote,
                        'page': page['page'], 'locator': page.get('locator'), 'url': doc['url'],
                        'sha256': doc['source_sha256'], 'manual_upload': bool(doc.get('manual_upload')),
                        'translation_only': translation_only}
                if rank > old_rank:
                    best = item
                if quote:
                    # Keep one attributable excerpt per category. Prefer an
                    # official item row with a quantity over generic mentions.
                    evidence_rank = (not item['manual_upload'], bool(ITEM_QUANTITY.search(quote.casefold())),
                                     bool(GRID_SCALE.search(norm(quote))), -len(quote))
                    if category not in evidence or evidence_rank > ranks[category]:
                        evidence[category] = item
                        ranks[category] = evidence_rank
    return {**best, 'evidence': list(evidence.values()), 'pages_readable': pages_readable,
            'pages_total': sum(doc.get('pages_total', len(doc['pages'])) for doc in documents)}


def context(passages, translations, assessment, documents):
    """Bound bilingual context sent to the existing card model."""
    ranked = sorted(passages, key=lambda p: (
        not (p['sha256'] == assessment.get('sha256') and p['page'] == assessment.get('page')),
        not bool(p.get('retrieved_for')),
    ))
    excerpts = []
    seen = set()
    # Attach the strongest original citation and any additional categories to
    # the existing bounded prompt, with the quotation tied to its exact page.
    for item in [assessment, *assessment.get('evidence', [])]:
        digest, number = item.get('sha256'), item.get('page')
        if not digest or (digest, number) in seen:
            continue
        doc = next(d for d in documents if d['source_sha256'] == digest)
        original = next(page['text'] for page in doc['pages'] if page['page'] == number)
        language, translation = translations.get((digest, number), ('', ''))
        excerpts.append({'source_url': doc['url'], 'location': f'page {number}', 'sha256': digest,
                         'excerpt': (item.get('quote') or original)[:1000],
                         'translation': translation[:1000], 'translation_language': language,
                         'manual_upload': bool(doc.get('manual_upload'))})
        seen.add((digest, number))
    for row in ranked:
        if len(excerpts) >= 5:
            break
        key = (row['sha256'], row['page'])
        if key in seen:
            continue
        seen.add(key)
        language, translation = translations.get(key, ('', ''))
        excerpts.append({'source_url': row['url'], 'location': f'page {row["page"]}', 'sha256': row['sha256'],
                         'excerpt': row['text'][:1000], 'translation': translation[:1000],
                         'translation_language': language, 'manual_upload': row['manual_upload']})
    return excerpts
