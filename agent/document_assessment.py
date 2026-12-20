"""Revision-bound commercial assessment with original document citations."""

import re
from pathlib import Path

from agent.document_workbench import stored_translation
from integration.sales_priority import scope_match


WORKFLOW_VERSION = 1
MATCH_LEVEL = {'direct': 2, 'adjacent': 1}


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
        if scope['level'] in MATCH_LEVEL:
            yield scope, words


def evaluate(documents, translations):
    best = {}
    for doc in documents:
        for page in doc['pages']:
            original = page.get('text') or ''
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
                if rank > old_rank:
                    best = {'level': scope['level'], 'category': scope['category'], 'quote': quote,
                            'page': page['page'], 'url': doc['url'], 'sha256': doc['source_sha256'],
                            'manual_upload': bool(doc.get('manual_upload')), 'translation_only': translation_only}
    return best


def context(passages, translations, assessment, documents):
    """Bound bilingual context sent to the existing card model."""
    ranked = sorted(passages, key=lambda p: (
        not (p['sha256'] == assessment.get('sha256') and p['page'] == assessment.get('page')),
        not bool(p.get('retrieved_for')),
    ))
    excerpts = []
    seen = set()
    if assessment:
        digest, number = assessment['sha256'], assessment['page']
        doc = next(d for d in documents if d['source_sha256'] == digest)
        original = next(page['text'] for page in doc['pages'] if page['page'] == number)
        language, translation = translations.get((digest, number), ('', ''))
        excerpts.append({'source_url': doc['url'], 'location': f'page {number}', 'sha256': digest,
                         'excerpt': (assessment.get('quote') or original)[:1000],
                         'translation': translation[:1000], 'translation_language': language,
                         'manual_upload': bool(doc.get('manual_upload'))})
        seen.add((digest, number))
    for row in ranked:
        key = (row['sha256'], row['page'])
        if key in seen:
            continue
        seen.add(key)
        language, translation = translations.get(key, ('', ''))
        excerpts.append({'source_url': row['url'], 'location': f'page {row["page"]}', 'sha256': row['sha256'],
                         'excerpt': row['text'][:1000], 'translation': translation[:1000],
                         'translation_language': language, 'manual_upload': row['manual_upload']})
        if len(excerpts) == 5:
            break
    return excerpts
