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
def test_unreviewable_listings_never_reach_approval(workflow, change):
    app, tracker, state, config = workflow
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
    assert default_res["faiss_matches"][0]["metadata"]["user_scope"] == "student_fb"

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
    assert opted_res["ranking_weights_version"] == "v1.0-feedback-1"
    assert opted_res["ranking_weights_used"]["skills"] > 0.35
