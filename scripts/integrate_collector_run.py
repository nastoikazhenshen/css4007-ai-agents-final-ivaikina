#!/usr/bin/env python3
"""Deterministic integration proof: CollectorRun -> TenderRecord -> SheetsRow.

No country-collector network calls, LLM calls, or live Google Sheets access.
"""
import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from integration.pipeline import process_run
from integration.candidate_store import CandidateInbox


def main():
    ap=argparse.ArgumentParser()
    ap.add_argument('input', type=Path)
    ap.add_argument('--output-dir', type=Path, required=True)
    args=ap.parse_args()
    args.output_dir.mkdir(parents=True,exist_ok=True)
    run=json.loads(args.input.read_text(encoding='utf-8'))
    inbox=CandidateInbox(args.output_dir/'candidate_inbox.sqlite3')
    outputs=process_run(run,inbox=inbox)
    for record,op in outputs:
        rid=record['record_id']
        (args.output_dir/f'{rid}.tender.json').write_text(json.dumps(record,indent=2,ensure_ascii=False)+'\n')
        if op:
            (args.output_dir/f'{rid}.sheets_row.json').write_text(json.dumps(op['row'],indent=2,ensure_ascii=False)+'\n')
    summary={'input_run_id':run['run_id'],'count':len(outputs),'candidate_rows_in_database':inbox.count(),
             'records':[{'record_id':t['record_id'],
                         'commercial_relevance':t['assessment']['commercial_relevance'],
                         'categories':t['assessment']['project_categories'],
                         'decision':t['assessment']['decision'],
                         'sheet':(op or {}).get('tab')} for t,op in outputs]}
    (args.output_dir/'integration_result.json').write_text(json.dumps(summary,indent=2,ensure_ascii=False)+'\n')
    inbox.close()
    print(json.dumps(summary,ensure_ascii=False,indent=2))


if __name__=='__main__':main()
