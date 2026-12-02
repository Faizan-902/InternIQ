"""Real SSE execution and human approval through the optional Python API."""
from datetime import datetime, timedelta
import json
import pytest
from pydantic import ValidationError

from fastapi import FastAPI
from fastapi.testclient import TestClient

from backend.workflows import WorkflowRequest, WorkflowService
from tools.tracker import ApplicationTracker


@pytest.mark.parametrize("changes", [
    {"listings": []}, {"max_packets": 2}, {"csv_content": "title\nIntern"},
    {"source_config": {"lever": "another-board"}}, {"operation": "auto_submit"},
])
def test_selected_packet_contract_rejects_ambiguous_or_expanded_operations(changes):
    payload = {
        "profile": {"profile_id": "p", "full_name": "Student", "email": "", "skills": ["Python"]},
        "preference": {"profile_id": "p"}, "operation": "prepare_packet", "max_packets": 1,
        "listings": [{"listing_id": "one", "source_id": "csv", "source_record_id": "1",
            "canonical_url": "https://example.com/job", "title": "Python Intern", "organization": "Example", "description": "Build Python tools"}],
    }
    assert WorkflowRequest.model_validate(payload).operation == "prepare_packet"
    with pytest.raises(ValidationError):
        WorkflowRequest.model_validate({**payload, **changes})


def test_streamed_workflow_requires_and_records_real_approval(tmp_path):
    tracker = ApplicationTracker(str(tmp_path / "api.db"))
    service = WorkflowService(tracker)
    app = FastAPI()
    app.include_router(service.router)
    client = TestClient(app)
    listing = dict(
        listing_id="job", source_id="csv", source_record_id="1",
        canonical_url="https://example.com/job", title="Python Intern",
        organization="Example", description="Build Python tools",
        deadline=(datetime.utcnow().date() + timedelta(days=10)).isoformat(),
        required_skills=["Python"],
    )
    response = client.post("/api/agent/run", json={
        "profile": {"profile_id": "p", "full_name": "Student", "email": "", "skills": ["Python"]},
        "preference": {"profile_id": "p"}, "listings": [listing],
    })
    assert response.status_code == 200
    events = [json.loads(line[6:]) for line in response.text.splitlines() if line.startswith("data: ")]
    assert not any(event["type"] == "error" for event in events)
    review = events[-1]
    assert review["type"] == "approval_required"
    assert review["review"]["packets"]["job"]["claims_audit_summary"]["is_fully_grounded"]
    assert not tracker.get_events()
    run_id = review["runId"]
    decision = dict(run_id=run_id, opportunity_id="job", user_decision="approve", action="save_draft")
    wrong = client.post(f"/api/agent/runs/{run_id}/resume", json={**decision, "run_id": "other"})
    assert wrong.status_code == 409
    resumed = client.post(f"/api/agent/runs/{run_id}/resume", json=decision)
    assert resumed.status_code == 200
    assert '"recorded"' in resumed.text
    assert len(tracker.get_events()) == 1
    assert client.post(f"/api/agent/runs/{run_id}/resume", json=decision).status_code == 409
    assert client.delete(f"/api/agent/runs/{run_id}").status_code == 200
    assert run_id not in service.runs


def test_durable_checkpoint_restart_recovery_and_workspace_purge(tmp_path):
    """Paused runs survive backend restart and deleted workspaces cannot resume or recover old checkpoints."""
    db_path = str(tmp_path / "durable.db")
    listing = dict(
        listing_id="job_dur", source_id="csv", source_record_id="1",
        canonical_url="https://example.com/job", title="Python Intern",
        organization="DurableCorp", description="Build Python tools",
        deadline=(datetime.utcnow().date() + timedelta(days=10)).isoformat(),
        required_skills=["Python"],
    )

    # Instance 1: start run in workspace ws_alice and pause at approval
    tracker1 = ApplicationTracker(db_path)
    service1 = WorkflowService(tracker1)
    app1 = FastAPI()
    app1.include_router(service1.router)
    client1 = TestClient(app1)

    start_res = client1.post(
        "/api/agent/run",
        headers={"X-InternIQ-Workspace": "ws_alice"},
        json={
            "profile": {"profile_id": "p_alice", "full_name": "Alice", "email": "a@example.edu", "skills": ["Python"]},
            "preference": {"profile_id": "p_alice"},
            "listings": [listing],
        },
    )
    events = [json.loads(line[6:]) for line in start_res.text.splitlines() if line.startswith("data: ")]
    run_id = events[-1]["runId"]

    # Simulate process restart: brand new Tracker + WorkflowService reading same SQLite file
    tracker2 = ApplicationTracker(db_path)
    service2 = WorkflowService(tracker2)
    app2 = FastAPI()
    app2.include_router(service2.router)
    client2 = TestClient(app2)

    # Cross-workspace access blocked
    assert client2.get(f"/api/agent/runs/{run_id}", headers={"X-InternIQ-Workspace": "ws_bob"}).status_code == 404
    status_res = client2.get(f"/api/agent/runs/{run_id}", headers={"X-InternIQ-Workspace": "ws_alice"})
    assert status_res.status_code == 200
    assert status_res.json()["status"] == "awaiting_approval"

    # Edit draft with unsupported claim -> verified False; version incremented to 2
    edit_bad = client2.post(
        f"/api/agent/runs/{run_id}/edit",
        headers={"X-InternIQ-Workspace": "ws_alice"},
        json={
            "opportunity_id": "job_dur",
            "tailored_bullets": ["I invented 999 satellites."],
            "cover_letter": "Dear Hiring Team at DurableCorp,\n\nI built Python scripts.\n\nSincerely,\nAlice",
            "profile_id": "p_alice",
        },
    )
    assert edit_bad.status_code == 200
    assert edit_bad.json()["version"] == 2
    assert edit_bad.json()["profileFactsVerified"] is False

    # Stale packet_version (1) is rejected with 409
    stale_res = client2.post(
        f"/api/agent/runs/{run_id}/resume",
        headers={"X-InternIQ-Workspace": "ws_alice"},
        json=dict(
            run_id=run_id,
            opportunity_id="job_dur",
            user_decision="approve",
            action="save_draft",
            packet_version=1,
            profile_id="p_alice",
        ),
    )
    assert stale_res.status_code == 409

    # Fix draft back to grounded facts -> version 3
    edit_good = client2.post(
        f"/api/agent/runs/{run_id}/edit",
        headers={"X-InternIQ-Workspace": "ws_alice"},
        json={
            "opportunity_id": "job_dur",
            "tailored_bullets": ["My skills include Python."],
            "cover_letter": "Dear Hiring Team at DurableCorp,\n\nMy skills include Python.\n\nSincerely,\nAlice",
            "profile_id": "p_alice",
        },
    )
    assert edit_good.status_code == 200
    assert edit_good.json()["version"] == 3
    assert edit_good.json()["profileFactsVerified"] is True

    # Resume cleanly across restart
    resumed = client2.post(
        f"/api/agent/runs/{run_id}/resume",
        headers={"X-InternIQ-Workspace": "ws_alice"},
        json=dict(
            run_id=run_id,
            opportunity_id="job_dur",
            user_decision="approve",
            action="update_tracker",
            packet_version=3,
            profile_id="p_alice",
        ),
    )
    assert resumed.status_code == 200
    assert '"recorded"' in resumed.text
    assert len(tracker2.get_events(workspace_id="ws_alice")) == 1

    # Now purge workspace and verify old run checkpoints AND FAISS vectors cannot be read or resumed
    import asyncio
    dim = service2.memory_manager.listing_index.dimension
    assert len(service2.memory_manager.listing_index.search([1.0] * dim, top_k=5, user_scope="ws_alice")) == 1
    assert service2.memory_manager.listing_index.count() >= 1
    asyncio.run(service2.purge_workspace("ws_alice"))
    assert service2.memory_manager.listing_index.count() == 0
    assert service2.memory_manager.vector_index.count() == 0
    assert client2.get(f"/api/agent/runs/{run_id}", headers={"X-InternIQ-Workspace": "ws_alice"}).status_code == 404
    assert (
        client2.post(
            f"/api/agent/runs/{run_id}/resume",
            headers={"X-InternIQ-Workspace": "ws_alice"},
            json=dict(run_id=run_id, opportunity_id="job_dur", user_decision="approve", action="save_draft"),
        ).status_code
        == 404
    )


def test_rejection_resumes_graph_without_tracker_event(tmp_path):
    """Rejecting a paused run resumes cleanly and writes zero tracker events."""
    tracker = ApplicationTracker(str(tmp_path / "reject.db"))
    service = WorkflowService(tracker)
    app = FastAPI()
    app.include_router(service.router)
    client = TestClient(app)

    listing = dict(
        listing_id="job_rej", source_id="csv", source_record_id="1",
        canonical_url="https://example.com/job", title="Python Intern",
        organization="RejectCorp", description="Build Python tools",
        deadline=(datetime.utcnow().date() + timedelta(days=10)).isoformat(),
        required_skills=["Python"],
    )
    res = client.post(
        "/api/agent/run",
        headers={"X-InternIQ-Workspace": "ws_rej"},
        json={
            "profile": {"profile_id": "p_rej", "full_name": "Rej", "email": "", "skills": ["Python"]},
            "preference": {"profile_id": "p_rej"},
            "listings": [listing],
        },
    )
    events = [json.loads(line[6:]) for line in res.text.splitlines() if line.startswith("data: ")]
    run_id = events[-1]["runId"]

    reject_res = client.post(
        f"/api/agent/runs/{run_id}/resume",
        headers={"X-InternIQ-Workspace": "ws_rej"},
        json=dict(run_id=run_id, opportunity_id="job_rej", user_decision="reject", action="save_draft"),
    )
    assert reject_res.status_code == 200
    assert '"review_closed"' in reject_res.text
    assert len(tracker.get_events(workspace_id="ws_rej")) == 0


def test_workflow_survives_backend_restart_and_isolates_workspaces(tmp_path):
    db_file = str(tmp_path / "durable_ws.db")
    tracker1 = ApplicationTracker(db_file)
    service1 = WorkflowService(tracker1)
    app1 = FastAPI()
    app1.include_router(service1.router)
    client1 = TestClient(app1)

    listing = dict(
        listing_id="job_durable",
        source_id="csv",
        source_record_id="1",
        canonical_url="https://example.com/job",
        title="Python Intern",
        organization="Example",
        description="Build Python tools",
        deadline=(datetime.utcnow().date() + timedelta(days=10)).isoformat(),
        required_skills=["Python"],
    )
    run_res = client1.post(
        "/api/agent/run",
        headers={"X-Workspace-Id": "ws_student_1"},
        json={
            "profile": {"profile_id": "p1", "full_name": "Student One", "email": "", "skills": ["Python"]},
            "preference": {"profile_id": "p1"},
            "listings": [listing],
        },
    )
    assert run_res.status_code == 200
    events = [json.loads(line[6:]) for line in run_res.text.splitlines() if line.startswith("data: ")]
    run_id = events[-1]["runId"]

    # Simulate complete backend restart (fresh Tracker + fresh WorkflowService with empty in-memory dict)
    tracker2 = ApplicationTracker(db_file)
    service2 = WorkflowService(tracker2)
    app2 = FastAPI()
    app2.include_router(service2.router)
    client2 = TestClient(app2)

    # Another workspace cannot hijack or resume student 1's run
    wrong_ws = client2.post(
        f"/api/agent/runs/{run_id}/resume",
        headers={"X-Workspace-Id": "ws_student_2"},
        json={"run_id": run_id, "opportunity_id": "job_durable", "user_decision": "approve", "action": "update_tracker"},
    )
    assert wrong_ws.status_code == 404

    # Student 1 resumes cleanly after backend restart and persists event to student 1's workspace
    resumed = client2.post(
        f"/api/agent/runs/{run_id}/resume",
        headers={"X-Workspace-Id": "ws_student_1"},
        json={"run_id": run_id, "opportunity_id": "job_durable", "user_decision": "approve", "action": "update_tracker"},
    )
    assert resumed.status_code == 200
    assert '"recorded"' in resumed.text
    assert len(tracker2.get_events(workspace_id="ws_student_1")) == 1
    assert len(tracker2.get_events(workspace_id="ws_student_2")) == 0


def test_role_specific_ats_packet_matrix_and_claim_audit(tmp_path):
    """P05: Role-specific ATS drafting, ungrounded edit block, reject=0, save_draft, and update_tracker."""
    tracker = ApplicationTracker(str(tmp_path / "matrix.db"))
    service = WorkflowService(tracker)
    app = FastAPI()
    app.include_router(service.router)

    deadline = (datetime.utcnow().date() + timedelta(days=15)).isoformat()
    ml_listing = {
        "listing_id": "gh_ml_1",
        "source_id": "greenhouse",
        "source_record_id": "101",
        "canonical_url": "https://boards.greenhouse.io/example/jobs/101",
        "title": "Machine Learning Intern",
        "organization": "AlphaAI",
        "description": "Build PyTorch and Python models.",
        "deadline": deadline,
        "required_skills": ["Python", "PyTorch"],
    }
    be_listing = {
        "listing_id": "lv_be_1",
        "source_id": "lever",
        "source_record_id": "202",
        "canonical_url": "https://jobs.lever.co/example/202",
        "title": "Backend API Intern",
        "organization": "BetaCloud",
        "description": "Build FastAPI and PostgreSQL services.",
        "deadline": deadline,
        "required_skills": ["Python", "SQL"],
    }
    profile = {
        "profile_id": "p_matrix",
        "full_name": "Samriddhi Raj",
        "email": "sam@example.edu",
        "skills": ["Python", "PyTorch", "SQL"],
        "confirmed_by_user": True,
    }
    pref = {"profile_id": "p_matrix", "target_roles": ["Machine Learning Intern", "Backend API Intern"]}

    with TestClient(app) as client:
        # 1. Start multi-role ATS run
        run_res = client.post(
            "/api/agent/run",
            headers={"X-InternIQ-Workspace": "ws_matrix"},
            json={"profile": profile, "preference": pref, "listings": [ml_listing, be_listing], "max_packets": 2},
        )
        assert run_res.status_code == 200
        events = [json.loads(line[6:]) for line in run_res.text.splitlines() if line.startswith("data: ")]
        review = events[-1]
        assert review["type"] == "approval_required"
        packets = review["review"]["packets"]
        assert set(packets.keys()) == {"gh_ml_1", "lv_be_1"}
        assert "AlphaAI" in packets["gh_ml_1"]["cover_letter"]
        assert "BetaCloud" in packets["lv_be_1"]["cover_letter"]
        assert packets["gh_ml_1"]["cover_letter"] != packets["lv_be_1"]["cover_letter"]
        run_id = review["runId"]

        # 2. Ungrounded claim edit bumps version -> 2 and fails verification; approval blocked (approval_expired)
        bad_edit = client.post(
            f"/api/agent/runs/{run_id}/edit",
            headers={"X-InternIQ-Workspace": "ws_matrix"},
            json={
                "opportunity_id": "gh_ml_1",
                "tailored_bullets": ["Led 42 production deployments across 99 regions."],
                "cover_letter": packets["gh_ml_1"]["cover_letter"],
                "profile_id": "p_matrix",
            },
        )
        assert bad_edit.status_code == 200 and bad_edit.json()["profileFactsVerified"] is False
        assert bad_edit.json()["version"] == 2

        # 3. Stale version rejected cleanly
        stale = client.post(
            f"/api/agent/runs/{run_id}/resume",
            headers={"X-InternIQ-Workspace": "ws_matrix"},
            json={"run_id": run_id, "opportunity_id": "gh_ml_1", "user_decision": "approve", "action": "save_draft", "packet_version": 1, "profile_id": "p_matrix"},
        )
        assert stale.status_code == 409

        # 4. Reject leaves zero tracker events
        rejected = client.post(
            f"/api/agent/runs/{run_id}/resume",
            headers={"X-InternIQ-Workspace": "ws_matrix"},
            json={"run_id": run_id, "opportunity_id": "gh_ml_1", "user_decision": "reject", "action": "save_draft", "packet_version": 2, "profile_id": "p_matrix"},
        )
        assert rejected.status_code == 200
        assert len(tracker.get_events(workspace_id="ws_matrix")) == 0

        # 5. Selected-packet prepare_packet -> repair -> approve update_tracker records Applied event
        prep_res = client.post(
            "/api/agent/run",
            headers={"X-InternIQ-Workspace": "ws_matrix"},
            json={"operation": "prepare_packet", "profile": profile, "preference": {"profile_id": "p_matrix"}, "listings": [be_listing], "max_packets": 1},
        )
        prep_events = [json.loads(line[6:]) for line in prep_res.text.splitlines() if line.startswith("data: ")]
        prep_run = prep_events[-1]["runId"]
        good_edit = client.post(
            f"/api/agent/runs/{prep_run}/edit",
            headers={"X-InternIQ-Workspace": "ws_matrix"},
            json={
                "opportunity_id": "lv_be_1",
                "tailored_bullets": ["My skills include Python, SQL."],
                "cover_letter": "Dear Hiring Team at BetaCloud,\n\nMy skills include Python, SQL.\n\nSincerely,\nSamriddhi Raj",
                "profile_id": "p_matrix",
            },
        )
        assert good_edit.status_code == 200 and good_edit.json()["profileFactsVerified"] is True
        approved = client.post(
            f"/api/agent/runs/{prep_run}/resume",
            headers={"X-InternIQ-Workspace": "ws_matrix"},
            json={"run_id": prep_run, "opportunity_id": "lv_be_1", "user_decision": "approve", "action": "update_tracker", "packet_version": 2, "profile_id": "p_matrix"},
        )
        assert approved.status_code == 200 and '"recorded"' in approved.text
        events_saved = tracker.get_events(workspace_id="ws_matrix")
        assert len(events_saved) == 1 and events_saved[0]["event_type"] == "applied"
