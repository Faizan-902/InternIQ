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


def test_execution_budget_token_budget_and_human_pause():
    """Verifies token budget consumption and human review pause accounting."""
    budget = ExecutionBudget(max_tokens=1000, timeout_seconds=10)
    assert budget.can_consume_tokens(500) is True
    budget.record_tokens(500)
    assert budget.current_tokens == 500
    assert budget.can_consume_tokens(501) is False
    with pytest.raises(RuntimeError, match="Token budget"):
        budget.record_tokens(501)
    assert budget.exhaustion_reason() == "token_budget_exceeded"

    # Human pause verification
    budget2 = ExecutionBudget(timeout_seconds=5)
    budget2.start_timer()
    budget2.record_human_pause(2.0)
    assert budget2.human_pause_seconds == 2.0


def test_pipeline_stops_on_timeout_without_tracker_event(tmp_path):
    """Verifies downstream vet/generate stops on timeout with no unapproved tracker event."""
    from agent.pipeline import ApplicationState, build_application_graph
    from tools.schemas import Education, Listing, Profile
    from tools.tracker import ApplicationTracker

    tracker = ApplicationTracker(db_path=str(tmp_path / "test_timeout.db"))
    profile = Profile(
        profile_id="p_tout",
        full_name="Timeout Test Student",
        email="student@example.edu",
        education=[Education(institution="Uni", degree="B.Tech", graduation_year=2026)],
        skills=["Python"],
    )
    pref = Preference(
        profile_id="p_tout",
        target_roles=["Software Engineer"],
        work_modes=[WorkMode.REMOTE],
    )
    listings = [
        Listing(
            listing_id=f"opp_{i}",
            source_id="csv",
            source_record_id=str(i),
            canonical_url=f"https://example.com/jobs/{i}",
            title="Software Engineer Intern",
            organization="TechCo",
            locations=["Remote"],
            work_mode=WorkMode.REMOTE,
            description="Python coding",
            required_skills=["Python"],
        )
        for i in range(10)
    ]
    # Expired budget before generation
    budget = ExecutionBudget(timeout_seconds=1, started_at=time.monotonic() - 10.0)
    app = build_application_graph(tracker=tracker)
    state_input = {
        "run_id": "run_tout_downstream",
        "profile": profile,
        "preference": pref,
        "listings": listings,
        "budget": budget,
    }
    result = app.invoke(state_input, config={"configurable": {"thread_id": "run_tout_thread"}})
    assert result["completion_status"] == "partial_budget_exhausted"
    # Crucially verify no tracker events were written
    events = tracker.get_events()
    assert len(events) == 0


def test_max_packets_not_restricted_by_per_draft_repair_attempts(tmp_path):
    """Per-draft repair limit (max_generation_attempts=2) must NOT cap total packets at 2."""
    from datetime import datetime, timedelta
    from agent.pipeline import build_application_graph
    from tools.schemas import Education, Listing, Profile
    from tools.tracker import ApplicationTracker

    tracker = ApplicationTracker(db_path=str(tmp_path / "packets5.db"))
    profile = Profile(
        profile_id="p_5",
        full_name="Five Packets Student",
        email="student@example.edu",
        education=[Education(institution="Uni", degree="B.Tech", graduation_year=2027)],
        skills=["Python"],
    )
    pref = Preference(
        profile_id="p_5",
        target_roles=["Software Engineer"],
        work_modes=[WorkMode.REMOTE],
    )
    deadline = (datetime.utcnow().date() + timedelta(days=10)).isoformat()
    listings = [
        Listing(
            listing_id=f"opp_five_{i}",
            source_id="csv",
            source_record_id=str(i),
            canonical_url=f"https://example.com/jobs/{i}",
            title="Software Engineer Intern",
            organization=f"TechCo {i}",
            locations=["Remote"],
            work_mode=WorkMode.REMOTE,
            description="Python coding",
            required_skills=["Python"],
            deadline=deadline,
        )
        for i in range(5)
    ]
    budget = ExecutionBudget(max_generation_attempts=2)
    app = build_application_graph(tracker=tracker)
    result = app.invoke(
        {
            "run_id": "run_5_packets",
            "profile": profile,
            "preference": pref,
            "listings": listings,
            "budget": budget,
            "max_packets": 5,
        },
        config={"configurable": {"thread_id": "thread_5_packets"}},
    )
    assert result["completion_status"] == "awaiting_approval"
    assert len(result["packets"]) == 5


def test_human_pause_excluded_from_execution_timeout(monkeypatch, tmp_path):
    """Human review pause duration does not consume automated timeout budget."""
    from datetime import datetime, timedelta
    from langgraph.types import Command
    from agent.pipeline import build_application_graph
    from tools.schemas import Approval, Education, Listing, Profile, UserDecision
    from tools.tracker import ApplicationTracker

    now = [1000.0]
    monkeypatch.setattr(time, "monotonic", lambda: now[0])

    tracker = ApplicationTracker(db_path=str(tmp_path / "pause_budget.db"))
    profile = Profile(
        profile_id="p_pause",
        full_name="Pause Student",
        email="pause@example.edu",
        education=[Education(institution="Uni", degree="B.Tech", graduation_year=2027)],
        skills=["Python"],
    )
    pref = Preference(
        profile_id="p_pause",
        target_roles=["Software Engineer"],
        work_modes=[WorkMode.REMOTE],
    )
    listing = Listing(
        listing_id="opp_pause_1",
        source_id="csv",
        source_record_id="1",
        canonical_url="https://example.com/jobs/1",
        title="Software Engineer Intern",
        organization="PauseCo",
        locations=["Remote"],
        work_mode=WorkMode.REMOTE,
        description="Python coding",
        required_skills=["Python"],
        deadline=(datetime.utcnow().date() + timedelta(days=10)).isoformat(),
    )
    budget = ExecutionBudget(timeout_seconds=10)
    app = build_application_graph(tracker=tracker)
    config = {"configurable": {"thread_id": "thread_pause_budget"}}

    paused = app.invoke(
        {
            "run_id": "run_pause_1",
            "profile": profile,
            "preference": pref,
            "listings": [listing],
            "budget": budget,
        },
        config=config,
    )
    assert "__interrupt__" in paused
    assert paused["budget"].paused_at is not None

    # Simulate student taking 120 seconds (far exceeding 10s automated timeout)
    now[0] += 120.0
    assert paused["budget"].is_timed_out() is False

    resumed = app.invoke(
        Command(
            resume=Approval(
                run_id="run_pause_1",
                opportunity_id="opp_pause_1",
                user_decision=UserDecision.APPROVE,
                action="save_draft",
            ).model_dump()
        ),
        config=config,
    )
    assert resumed["completion_status"] == "recorded"
    assert resumed["budget"].human_pause_seconds >= 120.0
    assert resumed["budget"].is_timed_out() is False


def test_token_accounting_stops_safely_in_generate_node(tmp_path):
    """Token budget exhaustion stops draft generation safely with partial status."""
    from datetime import datetime, timedelta
    from agent.pipeline import build_application_graph
    from tools.docgen import generate_application_draft
    from tools.schemas import Education, Listing, Profile
    from tools.tracker import ApplicationTracker

    tracker = ApplicationTracker(db_path=str(tmp_path / "tok_budget.db"))
    profile = Profile(
        profile_id="p_tok",
        full_name="Token Student",
        email="tok@example.edu",
        education=[Education(institution="Uni", degree="B.Tech", graduation_year=2027)],
        skills=["Python"],
    )
    pref = Preference(
        profile_id="p_tok",
        target_roles=["Software Engineer"],
        work_modes=[WorkMode.REMOTE],
    )
    deadline = (datetime.utcnow().date() + timedelta(days=10)).isoformat()
    listings = [
        Listing(
            listing_id=f"opp_tok_{i}",
            source_id="csv",
            source_record_id=str(i),
            canonical_url=f"https://example.com/jobs/{i}",
            title="Software Engineer Intern",
            organization=f"TokCo {i}",
            locations=["Remote"],
            work_mode=WorkMode.REMOTE,
            description="Python coding",
            required_skills=["Python"],
            deadline=deadline,
        )
        for i in range(3)
    ]

    def fake_gen(listing, prof, max_regeneration_attempts=2):
        draft = generate_application_draft(listing, prof, max_regeneration_attempts=max_regeneration_attempts)
        draft.generation_metadata = {"input_tokens": 300, "output_tokens": 300}
        return draft

    # Cap at 700 tokens -> 1st draft uses 600 tokens, 2nd draft uses 600 (1200 > 700) -> halts safely!
    budget = ExecutionBudget(max_tokens=700)
    app = build_application_graph(tracker=tracker, draft_generator=fake_gen)
    result = app.invoke(
        {
            "run_id": "run_tok",
            "profile": profile,
            "preference": pref,
            "listings": listings,
            "budget": budget,
            "max_packets": 3,
        },
        config={"configurable": {"thread_id": "thread_tok"}},
    )
    assert len(result["packets"]) == 1
    assert any("Token budget exceeded" in err for err in result["errors"])
    assert len(tracker.get_events()) == 0


def test_vet_node_caps_large_candidate_batches():
    """Verifies max_candidate_batch caps oversized listing batches safely."""
    from agent.pipeline import ApplicationState, vet_node
    from tools.schemas import Education, Listing, Profile

    profile = Profile(
        profile_id="p_batch",
        full_name="Batch Student",
        email="batch@example.edu",
        education=[Education(institution="Uni", degree="B.Tech", graduation_year=2027)],
        skills=["Python"],
    )
    pref = Preference(profile_id="p_batch", target_roles=["Engineer"], work_modes=[WorkMode.REMOTE])
    listings = [
        Listing(
            listing_id=f"opp_b_{i}",
            source_id="csv",
            source_record_id=str(i),
            canonical_url=f"https://example.com/jobs/{i}",
            title="Engineer Intern",
            organization="BigCo",
            description="Python",
        )
        for i in range(25)
    ]
    state = ApplicationState(
        run_id="run_batch",
        profile=profile,
        preference=pref,
        listings=listings,
        budget=ExecutionBudget(max_candidate_batch=10),
    )
    update = vet_node(state)
    assert len(update["eligibility_map"]) == 10
    assert any("Candidate batch capped at 10 of 25" in err for err in update["errors"])
