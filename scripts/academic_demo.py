"""Final academic demonstration, offline by default. No source browsing or uploads."""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path

from agent.orchestrator import AgentLimits, BoundedOrchestrator
from agent.research_graph import run_research_graph
from agent.openrouter_client import FREE_MODELS
from agent.openai_provider import MODEL
from agent.release_paid import ReleasePaidProvider, TENDER_LIMIT, paid_snapshot
from integration.collector_to_tender import to_tender
from src.demo_week13_agent import MockModel
from scripts.serve_local import load_local_keys

ROOT = Path(__file__).resolve().parents[1]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", action="store_true", help="Real OpenAI API, explicit authorization required")
    parser.add_argument("--authorize-paid", action="store_true")
    parser.add_argument("--output", type=Path, default=ROOT/"var/classroom/academic_demo.json")
    parser.add_argument("--run-id", default=None)
    args = parser.parse_args()
    if args.live != args.authorize_paid:
        parser.error("Live paid mode requires both --live and --authorize-paid")
    os.umask(0o077)
    # Prevent external tracing even when the shell has LangSmith enabled.
    os.environ["LANGSMITH_TRACING"] = "false"
    os.environ["LANGCHAIN_TRACING_V2"] = "false"
    source = json.loads((ROOT/"tests/fixtures/collector_run_dayone_handoff.json").read_text())
    record = to_tender(source, source["tenders"][0])
    budget_path = Path(os.environ.get("TENDERSCOUT_DB", str(ROOT/"var/tenderscout/unified_registry.sqlite3"))).expanduser().resolve().parent/"local_operator_paid.sqlite3"
    client = None
    try:
        if args.live:
            load_local_keys(ROOT/".env")
            client = ReleasePaidProvider(budget_path, authorize_paid=True,record_id=record['record_id'],record_limit=TENDER_LIMIT)
            client.check_available()
            model = MODEL
            limits = AgentLimits(max_actions=6,max_completions=7,max_tokens=22000,max_seconds=120,max_documents=2,max_cost_usd=float(TENDER_LIMIT))
        else:
            client = MockModel()
            model = FREE_MODELS[0]
            limits = AgentLimits(max_actions=4,max_completions=4)
        agent = BoundedOrchestrator(client, limits=limits)
        result = run_research_graph(agent, record, model, checkpoint_db=args.output.parent/"academic_graph.sqlite3",thread_id=args.run_id,enable_network=False,
            research_goal='Archived fixture only: no external source access or downloaded attachments. Inspect saved metadata, verify recorded status/deadline and evaluate relevance or stored contacts as useful. Finish with explicit unknown fields; do not claim fresh verification.' if args.live else None)
        result["mode"] = "live_openai_archived_fixture" if args.live else "offline_mock_native_calls"
        if args.live:
            result["budget_snapshot"] = {k:v for k,v in paid_snapshot(budget_path,record_id=record['record_id']).items() if k!="ledger"}
        args.output.parent.mkdir(parents=True,exist_ok=True)
        args.output.write_text(json.dumps(result,ensure_ascii=False,indent=2,default=str)+"\n")
        print(json.dumps({k:result.get(k) for k in ("mode","status","executed_tool_calls","native_tool_calls","validated_central_decision","usage","cost_data_complete","budget_snapshot")},indent=2))
        print("Graph nodes:", ", ".join(x["node"] for x in result["graph"]["trace"]))
        print("Evidence:", args.output)
        if result.get("status") != "completed" or result.get("executed_tool_calls",0) < 2 or result.get("canonical_record_modified") is not False:
            raise SystemExit(1)
    finally:
        if isinstance(client, ReleasePaidProvider):
            client.budget.db.close()


if __name__ == "__main__":
    main()
