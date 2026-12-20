"""Short, field-specific evidence retrieval over the pages of one tender."""
from contextlib import closing
import re
import sqlite3

from agent.contact_roles import non_buyer_contact
from agent.official_research import EMAIL, labeled_phones, parse_dates_with_evidence

EXTRA_LIMIT = 5
MAX_EVIDENCE_CHARS = 420

# Query text is application-owned. The same queries work across all approved
# sources, and FTS5 folds Latin diacritics in the index.
FIELDS = {
    "contact": (
        '"correo electronico" OR "email" OR "e-mail" OR "persona de contacto" OR procurement OR '
        'contacto OR contato OR telefone OR "e posta" OR "narahubung" OR "contact person" OR "project contact" OR "ติดต่อ"',
        re.compile(r'contacto|contato|contact person|project\s+contact|procurement|correo|e-?mail|tel[eé]fono|telefone|'
                   r'whatsapp|โทรศัพท์|ติดต่อ|narahubung|kontak|e[- ]posta|telefon|контакт', re.I),
    ),
    "schedule": (
        '"presentacion de ofertas" OR "recepcion de ofertas" OR "bid submission" OR "bid closing" OR '
        '"entrega de propostas" OR "envio de propostas" OR "teklif verme" OR "penyampaian penawaran" OR '
        '"pemasukan penawaran" OR "ยื่นข้อเสนอ"',
        re.compile(r'presentaci[oó]n de (?:las )?ofertas|recepci[oó]n de ofertas|bid submission|bid closing|'
                   r'(?:entrega|envio|recebimento) (?:de |das )?propostas|teklif|'
                   r'(?:pemasukan|penyampaian) (?:dokumen )?penawaran|ยื่นข้อเสนอ|при[её]м заявок', re.I),
    ),
    "technical": (
        '"red primaria" OR "red secundaria" OR "linea aerea" OR conductores OR subestacion OR '
        'distribution OR "transmission line" OR "linha aerea" OR "enerji nakil" OR "saluran udara" OR kv',
        re.compile(r'\b\d+(?:[.,]\d+)?\s*(?:kV|kVA|MVA|km)\b|'
                   r'\b(?:AAAC|ACSR|OPGW)\b|\d[\d.,]*\s*(?:เควี|กิโลโวลต์)', re.I),
    ),
    "quantity": (
        'metrados OR aisladores OR insulators OR isoladores OR izolatör OR isolator OR '
        'herraje* OR "line fittings" OR postes OR unidades OR "supply quantity"',
        re.compile(r'\b\d[\d.,]*\s*(?:und\b|unidades?\b|units?\b|pcs\b|pieces?\b|piezas?\b|'
                   r'aisladores?\b|insulators?\b|isoladores?\b|izolatör\w*|isolator\w*|postes?\b|'
                   r'herraj\w*|лу[кч]\w*|изолятор\w*)', re.I),
    ),
    "budget": (
        '"presupuesto de obra" OR "valor referencial" OR "valor estimado" OR "contract value" OR '
        'orcamento OR "yaklasik maliyet" OR "pagu anggaran" OR PEN OR USD OR BRL OR IDR OR TRY OR THB',
        re.compile(r'(?:\b(?:PEN|USD|BRL|IDR|TRY|THB)\b|(?<!\w)S/\.?|(?<!\w)R\$)\s*\d[\d.,]*', re.I),
    ),
}


def contact_values(text):
    emails = {m[0] for m in EMAIL.finditer(text) if not non_buyer_contact(text, m[0])}
    phones = {re.sub(r'\D', '', phone) for line in text.splitlines() for phone in labeled_phones(line)}
    return emails | phones


def contact_value_quoted(value, quote):
    if not FIELDS['contact'][1].search(quote):
        return False
    value = value.strip()
    if EMAIL.fullmatch(value):
        return value in contact_values(quote)
    return bool(re.fullmatch(r'[\d+() .\-–]+', value)) and re.sub(r'\D', '', value) in contact_values(quote)


def _snippet(text, start, end):
    # Keep the original wording, while including adjacent lines for tables
    # whose label and value were extracted separately.
    left = max(0, start - 125)
    right = min(len(text), max(start + 280, end + 60), left + MAX_EVIDENCE_CHARS)
    return text[left:right].strip()


def _candidate(field, pattern, text):
    for match in pattern.finditer(text):
        excerpt = _snippet(text, *match.span())
        if field == 'schedule' and not parse_dates_with_evidence(excerpt, '', max_candidates=1):
            continue
        if field == 'contact' and not contact_values(excerpt):
            continue
        if len(excerpt) >= 12:
            return excerpt
    return None


def contact_excerpt(text):
    excerpt = _candidate('contact', FIELDS['contact'][1], text)
    if excerpt:
        values = [m[0] for m in EMAIL.finditer(excerpt)]
        values.extend(phone for line in excerpt.splitlines() for phone in labeled_phones(line))
        for value in values:
            if contact_value_quoted(value, excerpt):
                return value, excerpt
    return None


def focus_passages(candidates, baseline):
    """Augment the baseline with at most one short excerpt per missing field."""
    rows = []
    covered = {field for field, (_, pattern) in FIELDS.items()
               if any(_candidate(field, pattern, row['text']) for row in baseline)}
    seen = set()
    for row in candidates:
        for field, (_, pattern) in FIELDS.items():
            if field in covered or not (excerpt := _candidate(field, pattern, row['text'])):
                continue
            key = (field, ' '.join(excerpt.casefold().split()))
            if key in seen:
                continue
            seen.add(key)
            rows.append({**row, 'text': excerpt, 'retrieved_for': field})
    if not rows:
        return [], 'baseline'

    best = {}
    try:
        with closing(sqlite3.connect(':memory:')) as db:
            db.execute("CREATE VIRTUAL TABLE passages USING fts5(field UNINDEXED, text, tokenize='unicode61 remove_diacritics 2')")
            db.executemany("INSERT INTO passages(rowid, field, text) VALUES (?, ?, ?)",
                           ((i, row['retrieved_for'], row['text']) for i, row in enumerate(rows, 1)))
            for field, (query, _) in FIELDS.items():
                result = db.execute(
                    "SELECT rowid FROM passages WHERE passages MATCH ? AND field = ? ORDER BY bm25(passages), rowid LIMIT 1",
                    (query, field)).fetchone()
                if result:
                    best[field] = rows[result[0] - 1]
        method = 'fts5'
    except sqlite3.OperationalError:
        method = 'pattern_fallback'
    for row in rows:
        best.setdefault(row['retrieved_for'], row)
    return [best[field] for field in FIELDS if field in best][:EXTRA_LIMIT], method
