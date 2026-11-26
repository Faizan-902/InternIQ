"""Real SSE execution and human approval through the optional Python API."""
from datetime import datetime, timedelta
import json

from fastapi import FastAPI
from fastapi.testclient import TestClient

from backend.workflows import WorkflowService
from tools.tracker import ApplicationTracker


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
