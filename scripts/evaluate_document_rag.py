"""Paired, offline document retrieval and evidence checks for the final report."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory

from agent.document_intelligence import normalize, retrieve_passages, select_passages, validate_findings
from agent.document_workbench import atomic_json
from agent.manual_documents import documents_bound_to_tender


def fixtures():
    boilerplate = (
        'BASES ESTÁNDAR. Especificaciones para red primaria y línea aérea. '
        'Aisladores, herrajes y crucetas. Metrado de obra y presupuesto de obra. '
        'Requisitos de calificación, experiencia del postor, IEC 61109. '
        'Presentación de ofertas. Bases integradas y circular aclaratoria.'
    )
    examples = (
        ('peru', 105, {
            'contact': (73, 'Correo electrónico para consultas: licitaciones@municipio.example'),
            'schedule': (81, 'Presentación de ofertas: 18 de enero de 2027 a las 10:00.'),
            'technical': (92, 'Tensión nominal de la red: 22.9 kV.'),
            'quantity': (96, '96 unidades de amortiguadores.'),
            'budget': (101, 'Monto de inversión: PEN 250000.'),
        }),
        ('brazil', 65, {
            'contact': (32, 'Contato do órgão: compras@rede.example'),
            'schedule': (39, 'Entrega de propostas: 24 de janeiro de 2027 às 14:00.'),
            'technical': (46, 'Tensão nominal: 138 kV.'),
            'quantity': (54, '420 peças para o lote. Total: 420 unidades.'),
            'budget': (60, 'Valor estimado: BRL 830000.'),
        }),
        ('short_control', 1, {
            'contact': (1, 'Procurement contact: bids@utility.example'),
            'schedule': (1, 'Bid submission deadline: 26 January 2027 at 16:00.'),
            'technical': (1, 'Transmission line voltage: 230 kV.'),
            'quantity': (1, 'Supply 540 units for Lot A.'),
            'budget': (1, 'Contract value: USD 690000.'),
        }),
    )
    for index, (name, count, targets) in enumerate(examples):
        facts = {number: '\n'.join(quote for page, quote in targets.values() if page == number)
                 for number, _ in targets.values()}
        pages = [{'page': page, 'text': facts.get(page, boilerplate), 'method': 'embedded_text'}
                 for page in range(1, count + 1)]
        yield name, {'url': f'https://procurement.example/{name}.pdf', 'source_sha256': str(index+1)*64,
                     'pages_total': count, 'pages': pages}, targets


def evidence_hit(passages, document, target):
    page, quote = target
    return any(row['sha256'] == document['source_sha256'] and row['page'] == page
               and normalize(quote) in normalize(row['text']) for row in passages)


def evaluate():
    cases = []
    for name, document, targets in fixtures():
        baseline, _ = select_passages([document])
        rag, coverage = retrieve_passages([document])
        cases.append({
            'fixture': name, 'pages': document['pages_total'], 'method': coverage['retrieval'],
            'baseline_preserved': rag[:len(baseline)] == baseline,
            'baseline': {field: evidence_hit(baseline, document, target) for field, target in targets.items()},
            'rag': {field: evidence_hit(rag, document, target) for field, target in targets.items()},
            'baseline_chars': sum(len(row['text']) for row in baseline),
            'rag_chars': sum(len(row['text']) for row in rag),
        })

    _, document, targets = next(fixtures())
    rag, _ = retrieve_passages([document])
    page, quote = targets['technical']
    passage = next(row for row in rag if row['page'] == page and normalize(quote) in normalize(row['text']))
    clean = {'category': 'technical', 'value_ru': 'Номинальное напряжение 22.9 кВ',
             'passage_id': passage['id'], 'quote': quote}
    drift = {'category': 'technical', 'text_ru': clean['value_ru'],
             'evidence_id': passage['id'], 'excerpt': quote}
    contract = {}
    for name, finding in {'clean': clean, 'schema_drift': drift,
                          'fabricated_quote': {**drift, 'excerpt': 'Invented voltage: 33 kV.'},
                          'fabricated_number': {**drift, 'text_ru': 'Напряжение 33 кВ'}}.items():
        contract[name] = {mode: bool(validate_findings({'findings': [finding]}, rag, repair=repair)[0])
                          for mode, repair in (('strict', False), ('repair', True))}

    owner = 'tender_' + '1'*24
    with TemporaryDirectory() as root:
        bundle = Path(root)/document['source_sha256']
        bundle.mkdir()
        atomic_json(bundle/'source_refs.json', {'source_sha256': bundle.name,
                    'links': [{'record_id': owner, 'document_url': document['url'],
                               'link_type': 'verified_original_cached_file_only'}]})
        scope = {name: bool(documents_bound_to_tender(root, record, [document]))
                 for name, record in (('correct_tender', owner), ('wrong_tender', 'tender_' + '2'*24))}

    return {'cases': cases, 'contract_accepted': contract, 'scope_accepted': scope}


if __name__ == '__main__':
    print(json.dumps(evaluate(), indent=2))
