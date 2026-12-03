"""The full workflow must pause before any tracker write and recheck on resume."""
from datetime import datetime, timedelta

from langgraph.types import Command
import pytest

from agent.pipeline import build_application_graph
from tools.schemas import Education, Listing, Preference, Profile
from tools.tracker import ApplicationTracker


@pytest.fixture
def workflow(tmp_path):
    tracker = ApplicationTracker(str(tmp_path / "pipeline.db"))
    app = build_application_graph(tracker)
    profile = Profile(
        profile_id="student", full_name="Student", email="student@example.edu",
        skills=["Python"], education=[Education(
            degree="B.Tech", branch="Computer Science", institution="University",
            graduation_year=2027, cgpa=8,
        )],
    )
    listing = Listing(
        listing_id="safe", source_id="csv", source_record_id="1",
        canonical_url="https://example.com/jobs/1", title="Python Intern",
        organization="Example", description="Build Python tools.",
        required_skills=["Python"], eligible_years=[2027],
        deadline=(datetime.utcnow().date() + timedelta(days=10)).isoformat(),
    )
    state = dict(run_id="run", profile=profile, preference=Preference(profile_id="student"),
                 listings=[listing])
    return app, tracker, state, {"configurable": {"thread_id": "run"}}


def resume(app, config, **changes):
    payload = dict(run_id="run", opportunity_id="safe", action="save_draft", user_decision="approve")
    payload.update(changes)
    return app.invoke(Command(resume=payload), config)


def test_exhausted_source_budget_prevents_generation_egress(workflow):
    from agent.limits import ExecutionBudget
    from agent.pipeline import ApplicationState, generate_node

    _, _, state, _ = workflow
    result = generate_node(ApplicationState(**state, ranked_listing_ids=["safe"],
        budget=ExecutionBudget(current_tool_calls=15)),
        source_verifier=lambda *a, **k: pytest.fail("Source call exceeded tool budget"))
    assert result["completion_status"] == "partial_budget_exhausted"


def test_review_needed_role_has_relevance_score_without_draft_or_tracker_write(workflow):
    _, tracker, state, _ = workflow
    listing = state["listings"][0].model_copy(update={"deadline": None})
    app = build_application_graph(tracker, draft_generator=lambda *a, **k: pytest.fail("Unknown eligibility reached generation"))
    result = app.invoke({**state, "run_id": "unknown-review", "listings": [listing]},
                        {"configurable": {"thread_id": "unknown-review"}})
    assert result["eligibility_map"]["safe"].verdict.value == "unknown"
    assert result["scores_map"]["safe"].total_score is not None
    assert result["review_ranked_listing_ids"] == ["safe"]
    assert result["ranked_listing_ids"] == []
    assert result["packets"] == {}
    assert tracker.get_events() == []


def test_review_scoring_still_excludes_expired_and_risky_roles(workflow):
    from agent.pipeline import ApplicationState, rank_node, vet_node
    _, _, state, _ = workflow
    base = state["listings"][0]
    listings = [base.model_copy(update={"listing_id": "unknown", "deadline": None}),
                base.model_copy(update={"listing_id": "expired", "deadline": "2020-01-01"}),
                base.model_copy(update={"listing_id": "fee", "description": "Pay a registration fee to apply.", "deadline": None})]
    typed = ApplicationState(**{**state, "listings": listings})
    typed = typed.model_copy(update=vet_node(typed))
    result = rank_node(typed)
    assert set(result["scores_map"]) == {"unknown"}
    assert result["ranked_listing_ids"] == []


def test_approval_time_refetch_cannot_exceed_tool_budget(workflow):
    from agent.limits import ExecutionBudget

    _, tracker, state, config = workflow
    calls = []
    def verify(*args, **kwargs):
        calls.append(True)
        return {"status": "manual_unverified", "reason": "Synthetic source contract"}
    app = build_application_graph(tracker, source_verifier=verify)
    paused = app.invoke({**state, "operation": "prepare_packet", "budget": ExecutionBudget(max_tool_calls=1)}, config)
    assert paused["__interrupt__"] and len(calls) == 1
    completed = resume(app, config)
    assert completed["completion_status"] == "partial_budget_exhausted"
    assert len(calls) == 1 and tracker.get_events() == []


def test_pause_then_record_and_replay(workflow):
    app, tracker, state, config = workflow
    paused = app.invoke(state, config)
    assert paused["__interrupt__"]
    assert paused["drafts_map"]["safe"].is_fully_grounded
    assert tracker.get_events() == []
    completed = resume(app, config)
    assert completed["completion_status"] == "recorded"
    assert len(tracker.get_events()) == 1
    assert tracker.get_draft(completed["drafts_map"]["safe"].draft_id)
    # Resuming an already completed thread cannot create another event.
    app.invoke(Command(resume={}), config)
    assert len(tracker.get_events()) == 1


def test_selected_packet_uses_graph_review_without_running_discovery(workflow, monkeypatch):
    app, tracker, state, config = workflow
    # Patch the planner dependency, not graph internals: any accidental search fails.
    monkeypatch.setattr("agent.graph.SearchPlanner.create_plan_llm", lambda *a, **k: pytest.fail("Unexpected discovery"))
    state["operation"] = "prepare_packet"
    updates = list(app.stream(state, config, stream_mode="updates"))
    nodes = [next(iter(update)) for update in updates]
    assert nodes == ["perceive", "vet", "rank", "generate", "__interrupt__"]
    assert not tracker.get_events()
    result = resume(app, config)
    assert result["completion_status"] == "recorded"
    assert len(tracker.get_events()) == 1


@pytest.mark.parametrize("change", [{"listings": []}, {"csv_content": "title\nAnother Intern"}, {"source_config": {"lever": "other"}}])
def test_selected_packet_rejects_discovery_inputs(workflow, change):
    app, tracker, state, config = workflow
    state.update(operation="prepare_packet", **change)
    assert app.invoke(state, config)["completion_status"] == "failed_validation"
    assert not tracker.get_events()


@pytest.mark.parametrize("failure", ["changed", "unknown", "missing_baseline"])
def test_source_change_or_unavailable_refetch_never_records_approval(workflow, failure):
    from tools.source_freshness import SourceFreshness

    _, tracker, state, config = workflow
    calls = []
    def verifier(listing, *, expected_digest=None):
        calls.append(expected_digest)
        return SourceFreshness(status="matched" if len(calls) == 1 else failure,
            digest="a" * 64, reason="Synthetic source verification outcome")
    app = build_application_graph(tracker, source_verifier=verifier)
    state["operation"] = "prepare_packet"
    paused = app.invoke(state, config)
    assert paused["__interrupt__"]
    assert paused["packets"]["safe"]["source_verification"]["status"] == "matched"
    if failure == "missing_baseline":
        app.update_state(config, {"source_verification": {}})
    result = resume(app, config)
    assert result["completion_status"] == "source_refresh_required"
    assert not tracker.get_events()
    assert len(calls) == (1 if failure == "missing_baseline" else 2)
    if len(calls) == 2:
        assert calls[-1] == "a" * 64


def test_matching_source_is_refetched_after_pause_and_records_once(workflow):
    from tools.source_freshness import SourceFreshness

    _, tracker, state, config = workflow
    calls = []
    def verifier(listing, *, expected_digest=None):
        calls.append(expected_digest)
        return SourceFreshness(status="matched", digest="a" * 64, reason="Synthetic source unchanged")
    app = build_application_graph(tracker, source_verifier=verifier)
    state["operation"] = "prepare_packet"
    app.invoke(state, config)
    result = resume(app, config)
    assert result["completion_status"] == "recorded"
    assert calls == [None, "a" * 64]
    assert len(tracker.get_events()) == 1


def test_unverified_source_blocks_generation(workflow):
    from tools.source_freshness import SourceFreshness

    _, tracker, state, config = workflow
    app = build_application_graph(tracker, source_verifier=lambda listing: SourceFreshness(status="unknown", reason="Source unavailable"))
    state["operation"] = "prepare_packet"
    result = app.invoke(state, config)
    assert result["completion_status"] == "no_reviewable_matches"
    assert not result["packets"] and not tracker.get_events()
    assert result["eligibility_map"]["safe"].verdict.value == "unknown"


def test_rejecting_a_packet_never_refetches_or_records(workflow):
    from tools.source_freshness import SourceFreshness

    _, tracker, state, config = workflow
    calls = []
    def verifier(listing, *, expected_digest=None):
        calls.append(expected_digest)
        return SourceFreshness(status="matched", digest="a" * 64, reason="Synthetic source unchanged")
    app = build_application_graph(tracker, source_verifier=verifier)
    state["operation"] = "prepare_packet"
    app.invoke(state, config)
    result = resume(app, config, user_decision="reject")
    assert result["completion_status"] == "review_closed"
    assert calls == [None] and not tracker.get_events()


def test_production_source_gate_has_no_opt_in_requirement(workflow, monkeypatch):
    from tools.source_freshness import SourceFreshness

    _, tracker, state, config = workflow
    calls = []
    monkeypatch.setattr("agent.pipeline.production_mode", lambda: True)
    def unavailable(listing):
        calls.append(listing.listing_id)
        return SourceFreshness(status="unknown", reason="Source unavailable")
    monkeypatch.setattr("agent.pipeline.check_source_freshness", unavailable)
    app = build_application_graph(tracker)
    state["operation"] = "prepare_packet"
    result = app.invoke(state, config)
    assert result["completion_status"] == "no_reviewable_matches"
    assert calls == ["safe"] and not tracker.get_events()


@pytest.mark.parametrize("expires", ["before_refetch", "during_refetch"])
def test_approval_budget_expiry_never_records_after_a_source_lookup(workflow, monkeypatch, expires):
    from tools.source_freshness import SourceFreshness

    _, tracker, state, config = workflow
    elapsed = {"expired": False}
    calls = []
    monkeypatch.setattr("agent.limits.ExecutionBudget.is_timed_out", lambda self: elapsed["expired"])
    def verifier(listing, *, expected_digest=None):
        calls.append(expected_digest)
        if expected_digest:
            elapsed["expired"] = True
        return SourceFreshness(status="matched", digest="a" * 64, reason="Synthetic source unchanged")
    app = build_application_graph(tracker, source_verifier=verifier)
    state["operation"] = "prepare_packet"
    app.invoke(state, config)
    elapsed["expired"] = expires == "before_refetch"
    result = resume(app, config)
    assert result["completion_status"] == "partial_budget_exhausted"
    assert not tracker.get_events()
    assert len(calls) == (1 if expires == "before_refetch" else 2)


def test_approval_bound_to_packet_rejects_changed_text_at_same_version(workflow):
    from tools.packet_identity import packet_fingerprint

    app, tracker, state, config = workflow
    paused = app.invoke(state, config)
    original = paused["drafts_map"]["safe"]
    fingerprint = packet_fingerprint(original)
    changed = original.model_copy(deep=True)
    changed.cover_letter += "\nA later edit after the approval was queued."
    assert changed.version == original.version
    assert packet_fingerprint(changed) != fingerprint
    app.update_state(config, {"drafts_map": {"safe": changed}})
    result = resume(app, config, packet_fingerprint=fingerprint)
    assert result["completion_status"] == "revision_required"
    assert tracker.get_events() == []


def test_content_bound_approval_records_unchanged_packet(workflow):
    from tools.packet_identity import packet_fingerprint

    app, tracker, state, config = workflow
    paused = app.invoke(state, config)
    result = resume(app, config, packet_fingerprint=packet_fingerprint(paused["drafts_map"]["safe"]))
    assert result["completion_status"] == "recorded"
    assert len(tracker.get_events()) == 1


@pytest.mark.parametrize("changes", [
    {"user_decision": "reject"},
    {"user_decision": "cancel"},
    {"user_decision": "edit"},
    {"run_id": "other"},
    {"opportunity_id": "other"},
    {"action": "auto_submit"},
    {"edited_fields": {"cover_letter": "I won an award."}},
])
def test_invalid_or_unapproved_decisions_do_not_write(workflow, changes):
    app, tracker, state, config = workflow
    app.invoke(state, config)
    result = resume(app, config, **changes)
    assert result["completion_status"] != "recorded"
    assert not tracker.get_events()


@pytest.mark.parametrize("change", [
    {"deadline": (datetime.utcnow().date() - timedelta(days=1)).isoformat()},
    {"deadline": None},
    {"description": "Must pay INR 1500 registration fee."},
])
@pytest.mark.parametrize("operation", ["discover", "prepare_packet"])
def test_unreviewable_listings_never_reach_approval(workflow, change, operation):
    app, tracker, state, config = workflow
    state["operation"] = operation
    state["listings"] = [state["listings"][0].model_copy(update=change)]
    result = app.invoke(state, config)
    assert result["completion_status"] == "no_reviewable_matches"
    assert not result.get("__interrupt__")
    assert not tracker.get_events()


def test_expired_after_pause_cannot_be_recorded(workflow):
    app, tracker, state, config = workflow
    app.invoke(state, config)
    stale = state["listings"][0].model_copy(update={"deadline": "2001-01-01"})
    app.update_state(config, {"listings": [stale]})
    result = resume(app, config)
    assert result["completion_status"] == "approval_expired"
    assert not tracker.get_events()


def test_cross_profile_preferences_fail_validation(workflow):
    app, tracker, state, config = workflow
    state["preference"] = Preference(profile_id="other")
    assert app.invoke(state, config)["completion_status"] == "failed_validation"
    assert not tracker.get_events()


def test_memory_integration_excludes_already_applied_and_records_episode(tmp_path):
    from agent.memory import AgentMemoryManager
    from tools.schemas import TrackerEvent, TrackerEventType

    tracker = ApplicationTracker(str(tmp_path / "mem_pipe.db"))
    memory = AgentMemoryManager(tracker=tracker)
    tracker.record_event(
        TrackerEvent(
            event_id="evt_applied",
            opportunity_id="safe",
            event_type=TrackerEventType.APPLIED,
            event_time=datetime.utcnow(),
            user_confirmed=True,
            idempotency_key="applied-safe",
        )
    )
    app = build_application_graph(tracker, memory_manager=memory)
    profile = Profile(
        profile_id="student", full_name="Student", email="student@example.edu",
        skills=["Python"], education=[Education(
            degree="B.Tech", branch="Computer Science", institution="University",
            graduation_year=2027, cgpa=8,
        )],
    )
    listing = Listing(
        listing_id="safe", source_id="csv", source_record_id="1",
        canonical_url="https://example.com/jobs/1", title="Python Intern",
        organization="Example", description="Build Python tools.",
        required_skills=["Python"], eligible_years=[2027],
        deadline=(datetime.utcnow().date() + timedelta(days=10)).isoformat(),
    )
    result = app.invoke(
        {"run_id": "run-applied", "profile": profile, "preference": Preference(profile_id="student"), "listings": [listing]},
        {"configurable": {"thread_id": "run-applied"}},
    )
    assert result["applied_listing_ids"] == ["safe"]
    assert result["ranked_listing_ids"] == []
    assert result["completion_status"] == "no_reviewable_matches"
    assert tracker.get_profile("student") is not None


def test_workflow_invokes_faiss_and_opted_in_feedback_weights(tmp_path):
    """Verifies main workflow indexes listings in FAISS and applies opted-in feedback weights."""
    from agent.memory import AgentMemoryManager

    tracker = ApplicationTracker(str(tmp_path / "fb_pipe.db"))
    memory = AgentMemoryManager(tracker=tracker, faiss_index_path=str(tmp_path / "faiss.bin"))
    memory.record_feedback("prev_1", "good_match", "Strong matching skills required")

    app = build_application_graph(tracker, memory_manager=memory)
    profile = Profile(
        profile_id="student_fb",
        full_name="Feedback Student",
        email="fb@example.edu",
        skills=["Python"],
        education=[Education(
            degree="B.Tech", branch="Computer Science", institution="University",
            graduation_year=2027, cgpa=8.5,
        )],
    )
    listing = Listing(
        listing_id="opp_fb_1",
        source_id="csv",
        source_record_id="1",
        canonical_url="https://example.com/jobs/1",
        title="Python Intern",
        organization="Example",
        description="Build Python tools.",
        required_skills=["Python"],
        eligible_years=[2027],
        deadline=(datetime.utcnow().date() + timedelta(days=10)).isoformat(),
    )

    # 1. Without explicit opt-in, default weights are preserved
    default_res = app.invoke(
        {
            "run_id": "run-default-weights",
            "profile": profile,
            "preference": Preference(profile_id="student_fb"),
            "listings": [listing],
        },
        {"configurable": {"thread_id": "thread-default-weights"}},
    )
    assert default_res["ranking_weights_version"] == "ranker_v2"
    assert default_res["ranking_weights_used"]["preference_fit"] == 0.20
    assert default_res["ranking_weights_used"]["deadline"] == 0.10
    assert default_res["ranking_weights_used"]["skills"] == 0.35
    assert len(default_res["faiss_matches"]) == 1
    assert default_res["faiss_matches"][0]["doc_id"] == "opp_fb_1"
    assert default_res["faiss_matches"][0]["metadata"]["user_scope"] == "default"

    # 2. With explicit opt-in, persisted feedback alters ranking weights & records version
    opted_res = app.invoke(
        {
            "run_id": "run-opted-weights",
            "profile": profile,
            "preference": Preference(profile_id="student_fb"),
            "listings": [listing],
            "use_feedback_weights": True,
        },
        {"configurable": {"thread_id": "thread-opted-weights"}},
    )
    assert opted_res["ranking_weights_version"].startswith("ranker_v2-feedback-v2-1-")
    assert opted_res["ranking_weights_used"]["skills"] > 0.35
