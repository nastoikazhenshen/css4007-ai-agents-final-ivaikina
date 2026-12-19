"""Real LangGraph execution, mocked provider and local SQLite only."""
from copy import deepcopy
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal

import pytest
from agent.research_graph import run_research_graph
from agent.orchestrator import BoundedOrchestrator, AgentLimits
from agent.openai_provider import Budget
from agent.openrouter_client import FREE_MODELS, ProviderError
from tests.test_week15_guardrails import record, FakeModel, call, answer


def test_graph_parallel_analysis_native_call_and_cached_replay(tmp_path):
    item = record()
    before = deepcopy(item)
    model = FakeModel(call("inspect_tender"), answer())
    agent = BoundedOrchestrator(model)
    opts = dict(checkpoint_db=tmp_path/"graph.sqlite", thread_id="fixture", enable_network=False)
    result = run_research_graph(agent, item, FREE_MODELS[0], **opts)
    assert result["status"] == "completed"
    assert result["executed_tool_calls"] == 1
    assert item == before and not result["canonical_record_modified"]
    names = [x["node"] for x in result["graph"]["trace"]]
    assert set(("validate","scope","timeline","plan","research","verify","self_critique","finish")) <= set(names)
    assert names.index("plan") > max(names.index("scope"), names.index("timeline"))
    cached = run_research_graph(agent, item, FREE_MODELS[0], **opts)
    assert cached["graph"]["cached"] and len(model.observed) == 2
    changed = deepcopy(item)
    changed["project"]["title"] += " revised"
    with pytest.raises(ValueError, match="checkpoint_input_mismatch"):
        run_research_graph(agent, changed, FREE_MODELS[0], **opts)


def test_invalid_input_stops_before_agent(tmp_path):
    model = FakeModel()
    result = run_research_graph(BoundedOrchestrator(model), {}, FREE_MODELS[0], checkpoint_db=tmp_path/"graph.sqlite")
    assert result["status"] == "invalid_input"
    assert not model.observed
    assert [x["node"] for x in result["graph"]["trace"]] == ["validate"]


def test_no_model_means_no_provider_and_no_active_promotion(tmp_path):
    result = run_research_graph(None, record(), None, checkpoint_db=tmp_path/"graph.sqlite")
    assert result["status"] == "model_not_requested"
    assert result["graph"]["timeline"]["current_status_verified"] is False
    assert not result["canonical_record_modified"]


def test_graph_preserves_execution_limit(tmp_path):
    model = FakeModel(call("inspect_tender"))
    result = run_research_graph(BoundedOrchestrator(model, limits=AgentLimits(max_actions=1)), record(),
                                FREE_MODELS[0], checkpoint_db=tmp_path/"graph.sqlite")
    assert result["status"] == "action_limit" and len(model.observed) == 1


def test_shared_budget_atomic_reservation_from_parallel_workers(tmp_path):
    budget = Budget(tmp_path/"budget.sqlite", limit="1")
    def reserve():
        try:
            budget.reserve(Decimal(".30"))
            return True
        except ProviderError:
            return False
    try:
        with ThreadPoolExecutor(max_workers=6) as pool:
            assert sum(pool.map(lambda _: reserve(), range(6))) == 3
    finally:
        budget.db.close()


def test_future_project_is_researched_but_never_promoted(tmp_path):
    from collectors.planning.models import project
    item = project({"country_code":"US","source_id":"us_caiso_plan"}, "New transmission line",
                   "https://www.caiso.com/documents/plan.pdf", "Planned transmission line")
    before = deepcopy(item)
    model = FakeModel(call("inspect_tender"), answer())
    result = run_research_graph(BoundedOrchestrator(model), item, FREE_MODELS[0],
                                checkpoint_db=tmp_path/"plan.sqlite")
    assert result["status"] == "completed"
    assert result["validated_central_decision"] == "planned_projects"
    assert item == before and not result["canonical_record_modified"]
