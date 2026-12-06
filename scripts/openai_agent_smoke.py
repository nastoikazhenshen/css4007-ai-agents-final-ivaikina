#!/usr/bin/env python3
"""Live OpenAI API tool-call trial using an archived public tender, read-only."""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from agent.openai_client import ALLOWED_MODELS, OpenAIClient
from agent.orchestrator import AgentLimits, BoundedOrchestrator
from integration.collector_to_tender import to_tender


def run(output: Path, model: str) -> dict:
    report = {
        "benchmark_type": "live_openai_platform_tool_workflow",
        "model": model,
        "credential_configured": bool(os.environ.get("OPENAI_API_KEY")),
    }
    if not report["credential_configured"]:
        report["status"] = "not_run_missing_openai_api_key"
    else:
        source = json.loads((ROOT / "tests/fixtures/collector_run_dayone_handoff.json").read_text(encoding="utf-8"))
        record = to_tender(source, source["tenders"][0])
        # No network access to official sites; the agent can only inspect
        # the archived, source-referenced candidate and approved local files.
        limits = AgentLimits(
            max_actions=6, max_tokens=6500, max_seconds=120,
            max_documents=2, max_cost_usd=0, max_completions=6
        )
        agent = BoundedOrchestrator(OpenAIClient(timeout=30, finalize_after_tool_results=2), limits=limits)
        outcome = agent.run(
            record, model, enable_network=False,
            checkpoint=output.parent / "openai_checkpoint.json"
        )
        report.update({
            "status": outcome["status"],
            "actual_model_tool_calls": len(outcome.get("tools") or []),
            "tools": outcome.get("tools") or [],
            "central_decision": outcome.get("validated_central_decision"),
            "central_validation": outcome.get("central_validation"),
            "token_usage": outcome.get("usage"),
            "reported_api_cost_usd": outcome.get("cost_reported_usd")
                if outcome.get("cost_data_complete") else None,
            "cost_data_complete": outcome.get("cost_data_complete"),
            "evidence_review": outcome.get("proposed_evidence_review"),
            "factual_output_valid": isinstance(outcome.get("facts_model_proposed"), dict),
            "error_type": (outcome.get("error") or "").split(":")[0] or None,
            "elapsed_seconds": outcome.get("elapsed_seconds"),
        })
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--model", choices=ALLOWED_MODELS, default=ALLOWED_MODELS[0])
    args = parser.parse_args()
    result = run(args.output, args.model)
    print(json.dumps({
        key: result.get(key) for key in
        ("status", "model", "credential_configured", "actual_model_tool_calls",
         "central_decision", "token_usage", "factual_output_valid")
    }, indent=2, ensure_ascii=False))
