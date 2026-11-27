"""
Unit & AppTest Verification for InternIQ Streamlit Interface
Owner: Samriddhi Raj (Team HumanBot)
Domain: Agent Core & Interface
"""

import json
from datetime import datetime, timedelta
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from agent.memory import AgentMemoryManager
from app.ui import (
    audit_edited_draft,
    build_preference_from_inputs,
    build_profile_from_inputs,
    export_user_workspace,
    ingest_sources,
    parse_uploaded_resume,
    run_agent_workflow,
    submit_approval_decision,
    wipe_user_workspace,
)
from tools.schemas import Listing, UserDecision, WorkMode
from tools.tracker import ApplicationTracker


@pytest.fixture
def ui_workspace(tmp_path):
    db_path = str(tmp_path / "ui_test.db")
    tracker = ApplicationTracker(db_path=db_path)
    memory = AgentMemoryManager(tracker=tracker)
    profile = build_profile_from_inputs(
        profile_id="prof_ui_1",
        full_name="Samriddhi Raj",
        email="samriddhi@example.edu",
        degree="B.Tech",
        institution="S-VYASA University",
        branch="Computer Science",
        graduation_year=2027,
        cgpa=9.0,
        skills=["Python", "LangGraph", "SQL"],
    )
    preference = build_preference_from_inputs(
        profile_id="prof_ui_1",
        target_roles=["Python Intern"],
        domains=["AI"],
        locations=["Remote"],
        work_modes=[WorkMode.REMOTE],
        min_stipend=20000.0,
        max_drafts=3,
    )
    return tracker, memory, profile, preference


def test_parse_uploaded_resume_txt():
    text = (
        b"Samriddhi Raj\n"
        b"samriddhi@example.edu\n"
        b"Education: B.Tech Computer Science, 2027, CGPA 9.0\n"
        b"Skills: Python, SQL, Machine Learning\n"
    )
    prof = parse_uploaded_resume(text, "resume.txt", profile_id="p_txt")
    assert prof.profile_id == "p_txt"
    assert "Python" in prof.skills
    assert len(prof.confirmed_facts) > 0


def test_ingest_sources_csv_and_ssrf_block():
    csv_data = (
        "title,company,url,description,location,work_mode,deadline,required_skills,eligible_years\n"
        "Python Intern,Acme,https://example.com/1,Build Python APIs,Remote,remote,2026-12-31,Python,2027\n"
    )
    listings, msgs = ingest_sources(csv_text=csv_data, use_sample_corpus=False)
    assert len(listings) == 1
    assert listings[0].organization == "Acme"
    assert any("Imported 1 listings" in m for m in msgs)

    with pytest.raises(ValueError):
        ingest_sources(source_url="http://127.0.0.1:8000/secret", use_sample_corpus=False)


def test_ui_workflow_pause_reject_and_approve(ui_workspace):
    tracker, memory, profile, preference = ui_workspace
    future_deadline = (datetime.utcnow().date() + timedelta(days=10)).isoformat()
    listing = Listing(
        listing_id="ui_opp_1",
        source_id="manual_csv",
        source_record_id="1",
        canonical_url="https://example.com/jobs/1",
        title="Python Intern",
        organization="Example Labs",
        description="Build Python and LangGraph workflows.",
        locations=["Remote"],
        work_mode=WorkMode.REMOTE,
        deadline=future_deadline,
        eligible_years=[2027],
        required_skills=["Python"],
    )

    # 1. Rejection writes zero tracker events
    app1, cfg1, res1 = run_agent_workflow(
        profile=profile,
        preference=preference,
        listings=[listing],
        tracker=tracker,
        memory=memory,
        thread_id="ui-reject-run",
    )
    assert res1["completion_status"] == "awaiting_approval"
    assert "ui_opp_1" in res1["packets"]
    rejected = submit_approval_decision(
        app1, cfg1, "ui-reject-run", "ui_opp_1", "save_draft", UserDecision.REJECT
    )
    assert rejected["completion_status"] == "review_closed"
    assert tracker.get_events() == []

    # 2. Explicit approval records confirmed event in SQLite
    app2, cfg2, res2 = run_agent_workflow(
        profile=profile,
        preference=preference,
        listings=[listing],
        tracker=tracker,
        memory=memory,
        thread_id="ui-approve-run",
    )
    approved = submit_approval_decision(
        app2, cfg2, "ui-approve-run", "ui_opp_1", "update_tracker", UserDecision.APPROVE
    )
    assert approved["completion_status"] == "recorded"
    events = tracker.get_events()
    assert len(events) == 1
    assert events[0]["event_type"] == "applied"
    assert memory.get_past_application_ids() == ["ui_opp_1"]


def test_audit_edited_draft_catches_unsupported_claims(ui_workspace):
    tracker, memory, profile, preference = ui_workspace
    future_deadline = (datetime.utcnow().date() + timedelta(days=10)).isoformat()
    listing = Listing(
        listing_id="ui_opp_edit",
        source_id="manual_csv",
        source_record_id="1",
        canonical_url="https://example.com/jobs/2",
        title="Python Intern",
        organization="Example Labs",
        description="Build Python tools.",
        locations=["Remote"],
        work_mode=WorkMode.REMOTE,
        deadline=future_deadline,
        eligible_years=[2027],
        required_skills=["Python"],
    )
    _, _, res = run_agent_workflow(
        profile=profile,
        preference=preference,
        listings=[listing],
        tracker=tracker,
        memory=memory,
        thread_id="ui-edit-run",
    )
    draft = res["drafts_map"]["ui_opp_edit"]

    bad_audit = audit_edited_draft(
        listing,
        profile,
        draft,
        bullets=["Led 500 Kubernetes clusters at NASA."],
        cover_letter=draft.cover_letter,
    )
    assert bad_audit.is_fully_grounded is False
    assert bad_audit.unsupported_claim_count >= 1


def test_export_and_wipe_user_workspace(ui_workspace):
    tracker, memory, profile, preference = ui_workspace
    memory.set_profile(profile, persist=True)
    memory.set_preference(preference)

    exported = json.loads(export_user_workspace(tracker))
    assert len(exported["profiles"]) == 1

    wipe_user_workspace(memory)
    assert memory.get_profile() is None
    assert tracker.get_profile("prof_ui_1") is None


def test_streamlit_apptest_renders_cleanly(tmp_path, monkeypatch):
    """Renders app/ui.py inside Streamlit's AppTest harness with isolated DB."""
    monkeypatch.setenv("INTERNIQ_DB_PATH", str(tmp_path / "apptest.db"))
    ui_path = Path(__file__).resolve().parents[2] / "app" / "ui.py"
    at = AppTest.from_file(str(ui_path), default_timeout=15)
    at.run()
    assert not at.exception
    assert any("InternIQ" in title.value for title in at.title)
