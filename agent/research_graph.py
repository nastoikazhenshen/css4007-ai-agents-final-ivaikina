"""Checkpointed research graph using existing source-bound tools.

The graph owns task state, parallel read-only analysis, conditional research and
one bounded evidence-refinement pass. Only the existing orchestrator selects
native model tools. No graph node grants write access or promotes Active.
"""
from __future__ import annotations

import hashlib
import json
import operator
import uuid
from copy import deepcopy
from pathlib import Path
from typing import Annotated, TypedDict

from langgraph.graph import StateGraph, START, END
from langgraph.checkpoint.sqlite import SqliteSaver

from agent.temporal_reasoning import original_documents, deterministic, summarize
from agent.tools_impl import TenderTools
from integration.evidence_enrichment import review_proposals


class ResearchState(TypedDict, total=False):
    fingerprint: str
    valid: bool
    timeline: dict
    scope: dict
    gaps: list[str]
    trace: Annotated[list[dict], operator.add]
    agent_report: dict
    review: dict
    refine: bool
    result_state: str
    stopping_reason: str


def build_graph(record, agent=None, model=None, *, options=None, checkpointer=None):
    # The source record and provider credentials are not graph input channels.
    record = deepcopy(record)
    if isinstance(record, dict) and record.get('record_type')=='planned_project_proposal' and record.get('not_an_open_tender') is True and isinstance(record.get('project_key'),str) and record['project_key'].strip():
        record['record_id']='plan_'+record['project_key']
    options = dict(options or {})
    extra_goal = str(options.pop("research_goal", ""))[:1000]

    def validate(state):
        valid = isinstance(record, dict) and isinstance(record.get("record_id"), str) and bool(record["record_id"].strip())
        return {"valid": valid, "trace": [{"node": "validate", "ok": valid}],
                **({} if valid else {"result_state": "incomplete", "stopping_reason": "invalid_input"})}

    def timeline(state):
        try:
            value = summarize(deterministic(original_documents({}, record)))
            return {"timeline": value, "trace": [{"node": "timeline", "ok": True}]}
        except (ValueError, TypeError, KeyError):
            return {"timeline": {"candidate": None, "current_status_verified": False}, "trace": [{"node": "timeline", "ok": False}]}

    def scope(state):
        tools = TenderTools(record, enable_network=False)
        try:
            result = tools.assess_commercial_relevance()
            return {"scope": result.facts, "trace": [{"node": "scope", "ok": result.status == "success"}]}
        except (ValueError, TypeError, KeyError):
            return {"scope": {}, "trace": [{"node": "scope", "ok": False}]}
        finally:
            tools.close()

    def plan(state):
        gaps = []
        planned = record.get("record_type") == "planned_project_proposal"
        if not planned:
            # A document date is not proof that the current official status is open.
            gaps.append("official_current_status")
            if not state.get("timeline", {}).get("candidate"):
                gaps.append("submission_date")
        if not state.get("scope", {}).get("product_demand") or record.get("documents"):
            gaps.append("technical_scope")
        if not any(c.get("email") and c.get("verified") for c in record.get("contacts", []) if isinstance(c, dict)):
            gaps.append("procurement_contact")
        return {"gaps": gaps, "trace": [{"node": "plan", "gaps": gaps}]}

    def research(state):
        # Exactly one bounded provider session per graph invocation. No graph-
        # level retry of a paid/unknown outcome, and no parallel paid branches.
        goal = "Research missing fields only: " + ", ".join(state["gaps"]) + ". " + extra_goal
        result = agent.run(record, model, research_goal=goal[:1000], **options)
        return {"agent_report": result, "trace": [{"node": "research", "status": result.get("status"), "executed_tools": result.get("executed_tool_calls", 0)}]}

    def verify(state):
        report = state.get("agent_report") or {}
        result = review_proposals(record, report.get("facts_model_proposed"), tool_evidence=report.get("research_evidence") or [])
        return {"review": result, "trace": [{"node": "verify", "accepted": len(result["accepted"]), "rejected": len(result["rejected"])}]}

    def critique(state):
        # Reconcile newly retrieved original excerpts with earlier temporal analysis
        # only when the candidate is missing or conflicts. No additional paid call.
        timeline_value = state.get("timeline") or {}
        evidence = (state.get("agent_report") or {}).get("research_evidence") or []
        refine = bool(evidence and (not timeline_value.get("candidate") or timeline_value.get("conflicting")))
        return {"refine": refine, "trace": [{"node": "self_critique", "refine_timeline": refine}]}

    def refine(state):
        evidence = (state.get("agent_report") or {}).get("research_evidence") or []
        try:
            result = summarize(deterministic(original_documents({}, record, evidence)))
            return {"timeline": result, "trace": [{"node": "refine_timeline", "ok": True}]}
        except (ValueError, TypeError, KeyError):
            return {"trace": [{"node": "refine_timeline", "ok": False}]}

    def finish(state):
        report = state.get("agent_report") or {}
        reason = report.get("stopping_reason") or ("model_not_requested" if agent is None else "no_research_gaps")
        complete = report.get("result_state") == "complete"
        return {"result_state": "complete" if complete else "incomplete",
                "stopping_reason": reason, "trace": [{"node": "finish", "reason": reason}]}

    builder = StateGraph(ResearchState)
    for name, fn in (("validate", validate), ("timeline", timeline), ("scope", scope),
                     ("plan", plan), ("research", research), ("verify", verify),
                     ("self_critique", critique), ("refine_timeline", refine), ("finish", finish)):
        builder.add_node(name, fn)
    builder.add_edge(START, "validate")
    builder.add_conditional_edges("validate", lambda s: ["timeline", "scope"] if s["valid"] else [END],
                                  ["timeline", "scope", END])
    builder.add_edge(["timeline", "scope"], "plan")
    builder.add_conditional_edges("plan", lambda s: "research" if agent is not None and s["gaps"] else "verify",
                                  ["research", "verify"])
    builder.add_edge("research", "verify")
    builder.add_edge("verify", "self_critique")
    builder.add_conditional_edges("self_critique", lambda s: "refine_timeline" if s["refine"] else "finish",
                                  ["refine_timeline", "finish"])
    builder.add_edge("refine_timeline", "finish")
    builder.add_edge("finish", END)
    return builder.compile(checkpointer=checkpointer)


def run_research_graph(agent, record, model, *, checkpoint_db, thread_id=None, **options):
    """Return the existing orchestrator result plus a graph summary.

    A completed thread is replayed without new calls. An interrupted thread
    never blindly replays a provider call. Start a new explicitly authorized
    operation after reviewing the budget. Checkpoints are local private data.
    """
    path = Path(checkpoint_db)
    path.parent.mkdir(parents=True, exist_ok=True)
    fingerprint = hashlib.sha256(json.dumps(
        {"record": record, "model": model, "network": bool(options.get("enable_network")),
         "browser": bool(options.get("enable_browser")), "goal": options.get("research_goal"),
         **({"document_context": options['document_context']} if options.get('document_context') else {}),
         "limits": vars(agent.limits) if agent is not None else None},
        sort_keys=True, default=str, ensure_ascii=False).encode()).hexdigest()
    config = {"configurable": {"thread_id": thread_id or uuid.uuid4().hex}, "recursion_limit": 20}
    with SqliteSaver.from_conn_string(str(path)) as saver:
        graph = build_graph(record, agent, model, options=options, checkpointer=saver)
        snapshot = graph.get_state(config)
        if snapshot.values:
            if snapshot.values.get("fingerprint") != fingerprint:
                raise ValueError("checkpoint_input_mismatch")
            if snapshot.next or not snapshot.values.get("stopping_reason"):
                raise ValueError("interrupted_run_requires_review")
            state = snapshot.values
            cached = True
        else:
            state = graph.invoke({"fingerprint": fingerprint, "trace": []}, config)
            cached = False
    result = dict(state.get("agent_report") or {})
    result.setdefault("status", state.get("stopping_reason", "incomplete"))
    result.setdefault("result_state", state.get("result_state", "incomplete"))
    result.setdefault("canonical_record_modified", False)
    result.setdefault("research_evidence", [])
    result["graph"] = {"thread_id": config["configurable"]["thread_id"], "cached": cached,
                       "trace": state.get("trace", []), "timeline": state.get("timeline"),
                       "scope": state.get("scope"), "gaps": state.get("gaps", []),
                       "evidence_review": state.get("review"), "stopping_reason": state.get("stopping_reason")}
    return result
