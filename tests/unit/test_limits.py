"""
Unit Tests for ExecutionBudget & Graceful Partial Exhaustion
Owner: Samriddhi Raj (Team HumanBot)
Domain: Agent Core & Interface
"""

import time

import pytest

from agent.graph import InternIQAgentState, act_node, build_search_loop_graph, route_after_observe
from agent.limits import ExecutionBudget
from agent.planner import ObservationEvaluation
from tools.schemas import Preference, WorkMode


def test_execution_budget_timer_and_timeout(monkeypatch):
    """Verifies start_timer, elapsed_seconds, and is_timed_out enforcement."""
    now = [100.0]
    monkeypatch.setattr(time, "monotonic", lambda: now[0])

    budget = ExecutionBudget(timeout_seconds=30)
    assert budget.elapsed_seconds() == 0.0
    assert budget.is_timed_out() is False
    assert budget.can_replan() is True
    assert budget.can_call_tool() is True
    assert budget.can_generate() is True

    budget.start_timer()
    now[0] = 115.0
    assert budget.elapsed_seconds() == 15.0
    assert budget.is_timed_out() is False

    now[0] = 130.0
    assert budget.is_timed_out() is True
    assert budget.can_replan() is False
    assert budget.can_call_tool() is False
    assert budget.can_generate() is False
    assert budget.exhaustion_reason() == "timeout_exceeded"


def test_execution_budget_generation_and_tool_caps():
    """Verifies generation attempt and tool call circuit breakers."""
    budget = ExecutionBudget(max_tool_calls=2, max_generation_attempts=2)

    assert budget.can_call_tool() is True
    budget.record_tool_call()
    budget.record_tool_call()
    assert budget.can_call_tool() is False
    assert budget.exhaustion_reason() == "tool_call_limit_reached"
    with pytest.raises(RuntimeError):
        budget.record_tool_call()

    budget2 = ExecutionBudget(max_generation_attempts=1)
    assert budget2.can_generate() is True
    budget2.record_generation_attempt()
    assert budget2.can_generate() is False
    assert budget2.exhaustion_reason() == "generation_limit_reached"
    with pytest.raises(RuntimeError):
        budget2.record_generation_attempt()


def test_act_node_stops_gracefully_when_tool_budget_exhausted():
    """Verifies act_node does not raise RuntimeError and returns partial_budget_exhausted."""
    pref = Preference(
        profile_id="p_budget",
        target_roles=["ML Intern"],
        work_modes=[WorkMode.REMOTE],
    )
    budget = ExecutionBudget(max_tool_calls=1, current_tool_calls=1)
    state = InternIQAgentState(
        run_id="run_budget_exhausted",
        preference=pref,
        budget=budget,
        current_plan={"target_sources": ["manual_csv"], "attempt": 1},
        csv_content="title,organization,description\nML Intern,Acme,Build models\n",
    )

    update = act_node(state)
    assert update["completion_status"] == "partial_budget_exhausted"
    assert "skipped:" in update["source_status"]["manual_csv"]
    assert any("Execution budget reached" in err for err in update["errors"])


def test_compiled_graph_stops_gracefully_on_timeout():
    """Verifies timed-out budget stops at END with partial_budget_exhausted without raising."""
    pref = Preference(
        profile_id="p_timeout",
        target_roles=["ML Intern"],
        work_modes=[WorkMode.REMOTE],
    )
    expired_budget = ExecutionBudget(timeout_seconds=1, started_at=time.monotonic() - 10.0)
    result = build_search_loop_graph().invoke({
        "run_id": "run_timeout",
        "preference": pref,
        "budget": expired_budget,
        "csv_content": "title,organization,description\n",
    })
    assert result["completion_status"] == "partial_budget_exhausted"
    assert result["iteration"] == 1
    assert result["budget"].current_replan_count == 0


def test_route_after_observe_blocks_replan_when_partial_budget_exhausted():
    eval_insuff = ObservationEvaluation(
        is_sufficient=False,
        total_observations=0,
        relevant_observations=0,
        reasons=["none"],
        diagnosis="empty",
        recommend_replan=True,
    )
    state = InternIQAgentState(
        run_id="r_partial",
        evaluation=eval_insuff,
        completion_status="partial_budget_exhausted",
        iteration=1,
    )
    assert route_after_observe(state) == "exhausted"
