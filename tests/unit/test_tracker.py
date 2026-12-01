"""
Unit Tests for Application Tracker and SQLite Persistence Module
Owner: Sadiqua Parween (Team HumanBot)
Specification: Technical Report Section 7, Table 6, FR-10, FR-11
"""

from datetime import datetime

import pytest

from tools.schemas import (
    ApplicationDraft,
    ClaimAudit,
    ClaimStatus,
    Education,
    EvidenceFact,
    Listing,
    Profile,
    Project,
    TrackerEvent,
    TrackerEventType,
    WorkMode,
)
from tools.tracker import ApplicationTracker


@pytest.fixture
def tracker_db(tmp_path):
    db_file = str(tmp_path / "test_interniq.db")
    return ApplicationTracker(db_path=db_file)


def test_tracker_event_confirmation_gate(tracker_db):
    """FR-11: Pauses before consequential state change; unconfirmed events raise ValueError."""
    unconfirmed = TrackerEvent(
        event_id="evt_01",
        opportunity_id="opp_1",
        event_type=TrackerEventType.APPLIED,
        event_time=datetime.utcnow(),
        user_confirmed=False,
        idempotency_key="idemp_01",
    )
    with pytest.raises(ValueError, match="requires explicit student confirmation"):
        tracker_db.record_event(unconfirmed)

    confirmed = TrackerEvent(
        event_id="evt_01",
        opportunity_id="opp_1",
        event_type=TrackerEventType.APPLIED,
        event_time=datetime.utcnow(),
        user_confirmed=True,
        idempotency_key="idemp_01",
        notes="Applied manually on company portal",
    )
    assert tracker_db.record_event(confirmed)

    events = tracker_db.get_events(opportunity_id="opp_1")
    assert len(events) == 1
    assert events[0]["event_type"] == "applied"
    assert events[0]["notes"] == "Applied manually on company portal"


def test_profile_persistence(tracker_db):
    """FR-02 & Table 6: Profile saving and retrieval."""
    profile = Profile(
        profile_id="prof_test_01",
        full_name="Sadiqua Parween",
        email="falaksadiqua786@gmail.com",
        phone="+91 9876543210",
        education=[
            Education(
                degree="B.Tech Computer Science",
                institution="S-VYASA University",
                graduation_year=2026,
                cgpa=8.9,
            )
        ],
        skills=["Python", "Machine Learning"],
        projects=[
            Project(
                title="InternIQ",
                description="Agentic internship assistant",
                skills_used=["Python"],
            )
        ],
        confirmed_facts=[
            EvidenceFact(
                fact_id="fact_1",
                fact_type="skill",
                text="Proficient in Python",
                source_doc="resume.txt",
                confidence=1.0,
                confirmed_by_user=True,
            )
        ],
    )

    assert tracker_db.save_profile(profile)
    retrieved = tracker_db.get_profile("prof_test_01")
    assert retrieved is not None
    assert retrieved.full_name == "Sadiqua Parween"
    assert retrieved.email == "falaksadiqua786@gmail.com"
    assert len(retrieved.education) == 1
    assert retrieved.education[0].graduation_year == 2026
    assert len(retrieved.confirmed_facts) == 1
    assert retrieved.confirmed_facts[0].fact_id == "fact_1"


def test_opportunity_snapshot_persistence(tracker_db):
    """Table 6: Opportunity snapshot caching and query."""
    listing = Listing(
        listing_id="opp_test_01",
        source_id="greenhouse",
        source_record_id="gh_999",
        canonical_url="https://boards.greenhouse.io/corp/jobs/999",
        title="ML Engineer Intern",
        organization="AI Corp",
        description="Deep learning research.",
        work_mode=WorkMode.REMOTE,
        locations=["Bengaluru"],
        eligible_years=[2026],
        required_skills=["Python", "PyTorch"],
    )

    assert tracker_db.save_opportunity(listing)
    retrieved = tracker_db.get_opportunity("opp_test_01")
    assert retrieved is not None
    assert retrieved.title == "ML Engineer Intern"
    assert retrieved.organization == "AI Corp"
    assert retrieved.work_mode == WorkMode.REMOTE

    all_opps = tracker_db.list_opportunities(source_id="greenhouse")
    assert len(all_opps) == 1


def test_draft_persistence(tracker_db):
    """Table 6: Application draft saving and retrieval."""
    draft = ApplicationDraft(
        draft_id="draft_01",
        opportunity_id="opp_test_01",
        profile_id="prof_01",
        version=1,
        tailored_resume_bullets=["Developed ML model using PyTorch."],
        cover_letter="Dear Hiring Team, ...",
        claims=[
            ClaimAudit(
                claim_id="c1",
                claim_text="Experienced in PyTorch",
                claim_type="skill",
                status=ClaimStatus.SUPPORTED,
                supporting_fact_ids=["fact_pytorch"],
            )
        ],
        is_fully_grounded=True,
    )

    assert tracker_db.save_draft(draft)
    retrieved = tracker_db.get_draft("draft_01")
    assert retrieved is not None
    assert retrieved.tailored_resume_bullets == ["Developed ML model using PyTorch."]
    assert retrieved.is_fully_grounded is True


def test_feedback_and_export(tracker_db):
    fb_id = tracker_db.save_feedback("opp_test_01", "good_match", "Aligned with my skills")
    assert fb_id.startswith("fb_")

    data = tracker_db.export_all_user_data()
    assert "exported_at" in data
    assert len(data["feedback"]) == 1
    assert data["feedback"][0]["label"] == "good_match"


def test_dpdp_full_deletion(tracker_db):
    """Section 7.2 & Table 10: Complete user data deletion."""
    event = TrackerEvent(
        event_id="evt_01",
        opportunity_id="opp_1",
        event_type=TrackerEventType.SAVED,
        event_time=datetime.utcnow(),
        user_confirmed=True,
        idempotency_key="idemp_01",
    )
    tracker_db.record_event(event)
    tracker_db.save_feedback("opp_1", "saved")

    deleted = tracker_db.delete_all_user_data()
    assert deleted == 1
    assert len(tracker_db.get_events()) == 0
    exported = tracker_db.export_all_user_data()
    assert len(exported["feedback"]) == 0
    assert len(exported["audit_log"]) == 0


def test_preferences_runs_approvals_and_neon_adapter(tmp_path):
    import json
    import httpx
    from tools.persistence import NeonPostgresBackend
    from tools.schemas import Approval, Preference, UserDecision

    tracker = ApplicationTracker(str(tmp_path / "ws.db"))
    pref = Preference(
        profile_id="p_ws1",
        target_roles=["Backend Intern"],
        domains=["AI"],
        locations=["Remote"],
        work_modes=[WorkMode.REMOTE],
        min_stipend=25000.0,
    )
    assert tracker.save_preference(pref, workspace_id="ws_1")
    loaded_pref = tracker.get_preference("p_ws1", workspace_id="ws_1")
    assert loaded_pref is not None and loaded_pref.target_roles == ["Backend Intern"]
    assert tracker.get_preference("p_ws1", workspace_id="ws_2") is None

    assert tracker.save_run("run_1", "p_ws1", "awaiting_approval", goal="Backend", workspace_id="ws_1")
    assert tracker.get_run("run_1", workspace_id="ws_1")["status"] == "awaiting_approval"
    assert tracker.get_run("run_1", workspace_id="ws_2") is None

    apr_id = tracker.save_approval(
        Approval(run_id="run_1", opportunity_id="opp_1", action="save_draft", user_decision=UserDecision.APPROVE, approval_token="tok_1"),
        workspace_id="ws_1",
    )
    assert apr_id.startswith("apr_")
    assert len(tracker.get_approvals(run_id="run_1", workspace_id="ws_1")) == 1
    assert len(tracker.get_approvals(run_id="run_1", workspace_id="ws_2")) == 0

    # Verify NeonPostgresBackend issues parameterized SQL over HTTPS to Neon /sql endpoint
    captured_requests = []
    def mock_neon_sql(request):
        body = json.loads(request.content.decode("utf-8"))
        captured_requests.append((str(request.url), dict(request.headers), body))
        if "information_schema.columns" in str(body):
            return httpx.Response(200, json={"rows": [], "rowCount": 0})
        return httpx.Response(200, json={"rows": [{"profile_id": "p_neon"}], "rowCount": 1})

    mock_client = httpx.Client(transport=httpx.MockTransport(mock_neon_sql))
    neon_backend = NeonPostgresBackend(
        "postgresql://user:pass@ep-cool-pooler.ap-southeast-1.aws.neon.tech/neondb",
        client=mock_client,
    )
    neon_tracker = ApplicationTracker(backend=neon_backend, workspace_id="ws_neon")
    assert neon_tracker.save_preference(pref)
    assert any(url == "https://ep-cool-pooler.ap-southeast-1.aws.neon.tech/sql" for url, _, _ in captured_requests)
    assert any("$1" in json.dumps(body) for _, _, body in captured_requests)


def test_authoritative_idempotency_conflict_and_transactional_writes(tmp_path):
    from tools.schemas import Approval, UserDecision

    tracker = ApplicationTracker(str(tmp_path / "auth.db"))
    evt = TrackerEvent(
        event_id="evt_auth_1",
        opportunity_id="opp_1",
        event_type=TrackerEventType.APPLIED,
        event_time=datetime.utcnow(),
        user_confirmed=True,
        idempotency_key="key_1",
    )
    approval = Approval(
        run_id="run_1",
        opportunity_id="opp_1",
        action="update_tracker",
        user_decision=UserDecision.APPROVE,
        approval_token="tok_auth",
    )
    draft = ApplicationDraft(
        draft_id="d_1",
        opportunity_id="opp_1",
        profile_id="p_1",
        version=1,
        tailored_resume_bullets=["Built Python API"],
        cover_letter="Dear Hiring Team,",
        is_fully_grounded=True,
    )

    assert tracker.record_authoritative_event(
        event=evt, workspace_id="ws_owner", approval=approval, draft=draft
    )
    # Exact replay succeeds idempotently
    assert tracker.record_authoritative_event(
        event=evt, workspace_id="ws_owner", approval=approval, draft=draft
    )
    assert len(tracker.get_events(workspace_id="ws_owner")) == 1

    # Cross-workspace reuse of idempotency key is forbidden
    with pytest.raises(PermissionError, match="another workspace"):
        tracker.record_authoritative_event(event=evt, workspace_id="ws_other")

    # Reusing same idempotency key for a different status/opportunity raises conflict
    conflicting = TrackerEvent(
        event_id="evt_auth_2",
        opportunity_id="opp_1",
        event_type=TrackerEventType.INTERVIEW,
        event_time=datetime.utcnow(),
        user_confirmed=True,
        idempotency_key="key_1",
    )
    with pytest.raises(ValueError, match="conflict"):
        tracker.record_authoritative_event(event=conflicting, workspace_id="ws_owner")

    # Ungrounded draft cannot be recorded with approval
    ungrounded_draft = draft.model_copy(update={"is_fully_grounded": False})
    evt2 = evt.model_copy(update={"event_id": "evt_auth_3", "idempotency_key": "key_2"})
    with pytest.raises(ValueError, match="fully grounded"):
        tracker.record_authoritative_event(
            event=evt2, workspace_id="ws_owner", approval=approval, draft=ungrounded_draft
        )
    assert len(tracker.get_events(workspace_id="ws_owner")) == 1


def test_complete_workspace_export_and_deletion_receipt(tmp_path):
    from tools.schemas import Approval, Preference, UserDecision

    tracker = ApplicationTracker(str(tmp_path / "full_lifecycle.db"))
    ws = "ws_full"
    tracker.save_profile(Profile(profile_id="p_full", full_name="Sadiqua", email="s@edu.test", skills=["Python"]), workspace_id=ws)
    tracker.save_preference(Preference(profile_id="p_full", target_roles=["Backend Intern"]), workspace_id=ws)
    tracker.save_opportunity(
        Listing(
            listing_id="opp_dl",
            source_id="csv",
            source_record_id="1",
            canonical_url="https://example.com/1",
            title="Backend Intern",
            organization="Corp",
            description="Python",
            deadline="2026-12-20",
        ),
        workspace_id=ws,
    )
    tracker.save_run("run_full", "p_full", "awaiting_approval", workspace_id=ws)
    tracker.create_checkpointer().delete_thread("run_full")
    tracker.save_feedback("opp_dl", "good_match", workspace_id=ws)
    tracker.record_authoritative_event(
        event=TrackerEvent(
            event_id="evt_full",
            opportunity_id="opp_dl",
            event_type=TrackerEventType.APPLIED,
            event_time=datetime.utcnow(),
            user_confirmed=True,
            idempotency_key="k_full",
        ),
        workspace_id=ws,
        approval=Approval(
            run_id="run_full",
            opportunity_id="opp_dl",
            action="update_tracker",
            user_decision=UserDecision.APPROVE,
        ),
    )

    exported = tracker.export_all_user_data(workspace_id=ws)
    assert len(exported["profiles"]) == 1
    assert len(exported["preferences"]) == 1
    assert len(exported["opportunities"]) == 1
    assert len(exported["runs"]) == 1
    assert len(exported["approvals"]) == 1
    assert len(exported["tracker_events"]) == 1
    assert len(exported["feedback"]) == 1
    assert len(exported["deadline_reminders"]) == 1
    assert "provider-managed database backups" in exported["export_notice"]

    receipt = tracker.delete_workspace_with_receipt(workspace_id=ws)
    assert receipt["deleted_counts"]["profiles"] == 1
    assert receipt["deleted_counts"]["preferences"] == 1
    assert receipt["deleted_counts"]["opportunities"] == 1
    assert receipt["deleted_counts"]["runs"] == 1
    assert receipt["deleted_counts"]["approvals"] == 1
    assert receipt["deleted_counts"]["tracker_events"] == 1
    assert receipt["deleted_counts"]["feedback"] == 1
    assert "already downloaded to your device" in receipt["limits"]
    assert "provider-managed backups" in receipt["limits"]

    after_export = tracker.export_all_user_data(workspace_id=ws)
    for key in ("profiles", "preferences", "opportunities", "runs", "drafts", "approvals", "tracker_events", "feedback", "audit_log"):
        assert after_export[key] == []


def test_create_persistence_backend_reads_standard_database_url(monkeypatch):
    from tools.persistence import NeonPostgresBackend, create_persistence_backend

    monkeypatch.delenv("INTERNIQ_DATABASE_URL", raising=False)
    monkeypatch.setenv("DATABASE_URL", "postgresql://user:pass@ep-cool.aws.neon.tech/interniq")
    backend = create_persistence_backend(db_path=":memory:")
    assert isinstance(backend, NeonPostgresBackend)
    assert backend.endpoint == "https://ep-cool.aws.neon.tech/sql"
