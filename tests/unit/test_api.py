"""
Unit & Integration Tests for InternIQ FastAPI Backend API Routes
Owner: Mohd Faizan Khan (Team HumanBot)
Verification of Section 2 & Phase 5 Master Specification
"""

import io
import pytest
from fastapi.testclient import TestClient

from backend.main import app

client = TestClient(app)


@pytest.fixture(autouse=True)
def isolated_tracker(tmp_path, monkeypatch):
    import backend.main as backend
    from tools.tracker import ApplicationTracker
    monkeypatch.setattr(backend, "tracker", ApplicationTracker(str(tmp_path / "api.db")))



def test_api_health():
    """Database liveness alone is not workflow readiness without a worker."""
    res = client.get("/api/health")
    assert res.status_code == 200
    data = res.json()
    assert data["status"] == "degraded"
    assert data["worker_alive"] is False
    assert data["database"] == "sqlite_ready"
    assert data["agent_runtime"] == "langgraph_active"
    assert client.get("/api/live").json() == {"status": "alive", "readiness_verified": False}


def test_feedback_confirmation_ownership_export_and_deletion():
    import backend.main as backend
    from tools.schemas import Listing
    owner = {"X-InternIQ-Workspace": "feedback-owner"}
    other = {"X-InternIQ-Workspace": "feedback-other"}
    listing = Listing(listing_id="feedback-role", source_id="csv", source_record_id="1",
                      canonical_url="https://example.com/role", title="Python Intern",
                      organization="Synthetic Employer", description="Synthetic test")
    backend.tracker.save_opportunity(listing, workspace_id="feedback-owner")
    payload = {"opportunityId": listing.listing_id, "label": "good_match", "reason": "skills", "confirmed": True}
    assert client.post("/api/feedback", headers=owner, json={**payload, "confirmed": False}).status_code == 422
    assert client.post("/api/feedback", headers=other, json=payload).status_code == 404
    response = client.post("/api/feedback", headers=owner, json=payload)
    assert response.status_code == 200
    assert client.get("/api/feedback", headers=owner, params={"opportunity_id": listing.listing_id}).json() == response.json()
    assert client.get("/api/feedback", headers=other, params={"opportunity_id": listing.listing_id}).status_code == 404
    assert client.post("/api/feedback", headers=owner, json={**payload, "label": "system override"}).status_code == 422
    assert client.post("/api/feedback", headers=owner, json={**payload, "reason": "x" * 501}).status_code == 422
    assert len(backend.tracker.export_all_user_data("feedback-owner")["feedback"]) == 1
    backend.tracker.delete_workspace_with_receipt("feedback-owner")
    assert backend.tracker.get_feedback("feedback-owner") == []
    assert backend.tracker.get_events(workspace_id="feedback-other") == []


def test_feedback_shared_quota_does_not_write_after_limit():
    import backend.main as backend
    from tools.schemas import Listing
    listing = Listing(listing_id="quota-role", source_id="csv", source_record_id="2",
                      canonical_url="https://example.com/quota", title="Python Intern",
                      organization="Synthetic Employer", description="Synthetic test")
    backend.tracker.save_opportunity(listing, workspace_id="feedback-quota")
    headers = {"X-InternIQ-Workspace": "feedback-quota"}
    payload = {"opportunityId": listing.listing_id, "label": "irrelevant", "reason": None, "confirmed": True}
    for _ in range(30):
        assert client.post("/api/feedback", headers=headers, json=payload).status_code == 200
    assert client.post("/api/feedback", headers=headers, json=payload).status_code == 429
    assert len(backend.tracker.get_feedback("feedback-quota")) == 30


def test_feedback_on_owned_discovery_does_not_require_packet_approval(monkeypatch):
    from types import SimpleNamespace
    from fastapi import HTTPException
    import backend.main as backend

    async def resolve(run_id, workspace_id):
        if run_id != "discovery-run" or workspace_id != "discovery-owner":
            raise HTTPException(404, "Run unavailable")
        return {"config": {"configurable": {"thread_id": run_id}}}

    async def snapshot(config):
        return SimpleNamespace(values={"listings": [{"listing_id": "discovered-role"}]})

    monkeypatch.setattr(backend.workflow_service, "_resolve_run", resolve)
    monkeypatch.setattr(backend.workflow_service, "graph", SimpleNamespace(aget_state=snapshot))
    headers = {"X-InternIQ-Workspace": "discovery-owner"}
    payload = {"opportunityId": "discovered-role", "runId": "discovery-run", "label": "poor_match", "confirmed": True}
    assert client.post("/api/feedback", headers=headers, json=payload).status_code == 200
    result = client.get("/api/feedback", headers=headers, params={"opportunity_id": "discovered-role", "run_id": "discovery-run"})
    assert result.json()["label"] == "poor_match"
    assert backend.tracker.get_events(workspace_id="discovery-owner") == []
    assert client.post("/api/feedback", headers={"X-InternIQ-Workspace": "other"}, json=payload).status_code == 404


def test_trusted_session_deadline_requires_auth_and_cannot_be_extended(monkeypatch):
    import time
    import backend.main as backend

    monkeypatch.setenv("ENV", "production")
    monkeypatch.setenv("INTERNIQ_BACKEND_API_KEY", "synthetic-private-service-key")
    scope = "synthetic-deadline-owner"
    headers = {"X-InternIQ-Workspace": scope, "X-InternIQ-Service-Key": "wrong",
               "X-InternIQ-Workspace-Expires-At": "1"}
    assert client.get("/api/tracker/events", headers=headers).status_code == 401
    assert backend.tracker.backend.fetchone("SELECT * FROM workspace_lifecycle WHERE workspace_id=?", (scope,)) is None
    headers["X-InternIQ-Service-Key"] = "synthetic-private-service-key"
    deadline = int(time.time()) + 3600
    headers["X-InternIQ-Workspace-Expires-At"] = str(deadline)
    assert client.get("/api/tracker/events", headers=headers).status_code == 200
    headers["X-InternIQ-Workspace-Expires-At"] = str(deadline + 3600)
    assert client.get("/api/tracker/events", headers=headers).status_code == 200
    row = backend.tracker.backend.fetchone("SELECT expires_at FROM workspace_lifecycle WHERE workspace_id=?", (scope,))
    assert row["expires_at"] == deadline
    headers["X-InternIQ-Workspace-Expires-At"] = "1"
    assert client.get("/api/tracker/events", headers=headers).status_code == 410
    headers.pop("X-InternIQ-Workspace-Expires-At")
    assert client.get("/api/tracker/events", headers=headers).status_code == 400


def test_api_opportunities():
    """Verifies that opportunities endpoint returns populated and vetted listing objects."""
    res = client.get("/api/opportunities")
    assert res.status_code == 200
    opps = res.json()
    assert isinstance(opps, list)
    assert len(opps) > 0
    
    first = opps[0]
    assert "id" in first
    assert "company" in first
    assert "role" in first
    assert "matchScore" in first
    assert "eligible" in first
    assert "breakdown" in first


def test_api_sources_ingest_safe_url(monkeypatch):
    """Verifies that safe external employer URLs pass ingest validation."""
    # The HTTP path is synthetic; its DNS evidence must be deterministic offline.
    import socket

    def synthetic_dns(host, port, *args, **kwargs):
        if host != 'careers.google.com':
            raise socket.gaierror("Unexpected synthetic DNS target")
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", port))]

    monkeypatch.setattr("tools.fetchers.url_safety.socket.getaddrinfo", synthetic_dns)

    payload = {"url": "https://careers.google.com/jobs/results/?q=software"}
    res = client.post("/api/sources/ingest", json=payload)
    assert res.status_code == 200
    data = res.json()
    assert data["status"] == "success"


def test_api_sources_ingest_blocked_ssrf():
    """Verifies that internal / local IP addresses (SSRF attempts) are blocked by guardrails."""
    payload = {"url": "http://127.0.0.1:8080/admin"}
    res = client.post("/api/sources/ingest", json=payload)
    assert res.status_code == 400
    assert "rejected by security guardrail" in res.json()["detail"].lower()


def test_api_profile_upload_invalid_format():
    """Verifies that files with unapproved extensions (.exe, .sh) are rejected with 400."""
    fake_file = io.BytesIO(b"echo 'malicious'")
    res = client.post(
        "/api/profile/upload",
        files={"file": ("exploit.exe", fake_file, "application/octet-stream")}
    )
    assert res.status_code == 400
    assert "invalid format" in res.json()["detail"].lower()


def test_api_draft_flow():
    import backend.main as backend
    from tools.schemas import Profile
    backend.tracker.save_profile(Profile(
        profile_id="default", full_name="Test Student", email="student@example.edu",
        skills=["Python"],
    ), workspace_id="default")
    opp_id = "opp-google-sde"
    response = client.get(f"/api/drafts/{opp_id}")
    assert response.status_code == 200
    draft = response.json()
    assert draft["profileFactsVerified"]
    assert "100% test coverage" not in str(draft)
    assert "Test Student" in draft["coverLetter"]
    payload = {
        "tailoredBullets": draft["tailoredBullets"],
        "coverLetter": draft["coverLetter"],
        "approved": True,
    }
    assert client.put(f"/api/drafts/{opp_id}", json=payload).json()["approved"]
    assert client.get(f"/api/drafts/{opp_id}").json()["approved"]
    payload["tailoredBullets"] = ["I led 100 Kubernetes clusters."]
    assert client.put(f"/api/drafts/{opp_id}", json=payload).status_code == 422
    # Rejected changes leave the previously approved version intact.
    assert client.get(f"/api/drafts/{opp_id}").json()["tailoredBullets"] == draft["tailoredBullets"]
    payload["approved"] = False
    saved = client.put(f"/api/drafts/{opp_id}", json=payload)
    assert saved.status_code == 200
    assert not saved.json()["profileFactsVerified"]
    assert saved.json()["unsupportedClaimCount"] == 1
    assert client.get(f"/api/drafts/{opp_id}").json()["tailoredBullets"] == payload["tailoredBullets"]


def test_api_draft_requires_profile_and_known_listing():
    assert client.get("/api/drafts/opp-google-sde").status_code == 409
    assert client.get("/api/drafts/does-not-exist").status_code == 404


def test_api_parse_failure_cannot_fabricate_profile(monkeypatch):
    import backend.main as backend
    def fail(*args):
        raise ValueError("Invalid PDF")
    monkeypatch.setattr(backend, "parse_profile", fail)
    response = client.post("/api/profile/upload", files={"file": ("broken.pdf", b"broken", "application/pdf")})
    assert response.status_code == 422
    assert "skills" not in response.json()


@pytest.mark.parametrize("reason,expected", [("model_rate_limited", "model_rate_limited"),
                                           ("synthetic private provider response must not be logged", "model_failure")])
def test_resume_model_failure_is_classified_without_private_body(monkeypatch, caplog, reason, expected):
    import backend.main as backend
    from tools.llm import ModelFailure

    def fail(*args, **kwargs):
        raise ModelFailure(reason)

    monkeypatch.setenv("LLM_PROVIDER", "gemini")
    monkeypatch.setattr("tools.resume_intelligence.extract_profile_ai", fail)
    response = client.post("/api/profile/upload", files={"file": ("synthetic.docx", b"synthetic", "application/octet-stream")}, data={"hosted_processing_consent": "true"})
    assert response.status_code == 503
    assert response.json()["error_code"] == expected
    assert backend.tracker.get_profile() is None
    assert "resume_extraction_failed" in [getattr(record, "event_code", "") for record in caplog.records]
    if expected == "model_failure":
        assert reason not in response.text and reason not in caplog.text



def test_api_tracker_flow():
    """Verifies tracker event retrieval and event recording."""
    res = client.get("/api/tracker/events")
    assert res.status_code == 200
    items = res.json()
    assert isinstance(items, list)

    new_event = {
        "opportunityId": "opp-test-123",
        "company": "TestCorp",
        "role": "AI Engineer Intern",
        "status": "Applied",
        "notes": "Submitted application test",
        "confirmed": True,
        "idempotencyKey": "test-submit"
    }
    post_res = client.post("/api/tracker/events", json=new_event)
    assert post_res.status_code == 200
    data = post_res.json()
    assert data["company"] == "TestCorp"
    assert data["status"] == "Applied"
    assert client.post("/api/tracker/events", json=new_event).json()["id"] == data["id"]
    assert len(client.get("/api/tracker/events").json()) == 1
    assert client.post("/api/tracker/events", json={**new_event, "confirmed": False}).status_code == 422


def test_api_dpdp_wipe():
    """Verifies DPDP compliance endpoint wipes profile data."""
    res = client.delete("/api/profile/data")
    assert res.status_code == 200
    data = res.json()
    assert data["status"] == "deleted"


def test_api_service_auth_and_production_fail_closed(monkeypatch):
    """Protected routes reject unauthenticated access when key is set or in production."""
    monkeypatch.setenv("INTERNIQ_BACKEND_API_KEY", "super-secret-token")
    monkeypatch.setenv("ENV", "production")

    # Health check stays accessible
    assert client.get("/api/health").status_code == 200
    assert client.get("/api/health").json()["auth_configured"] is True

    # Missing or invalid service keys rejected
    assert client.get("/api/opportunities").status_code == 401
    assert client.get("/api/opportunities", headers={"X-InternIQ-Service-Key": "wrong"}).status_code == 401
    assert client.get("/api/opportunities", headers={"X-InternIQ-Service-Key": "super-secret-token", "X-InternIQ-Workspace": "synthetic-owner"}).status_code == 200
    assert client.get("/api/opportunities", headers={"Authorization": "Bearer super-secret-token", "X-InternIQ-Workspace": "synthetic-owner"}).status_code == 200

    # Production without configured key fails closed (503)
    monkeypatch.delenv("INTERNIQ_BACKEND_API_KEY")
    assert client.get("/api/opportunities").status_code == 503


def test_api_workspace_isolation_and_restart_survival(tmp_path, monkeypatch):
    """Students in separate workspaces never share profiles/drafts/events, and data survives restarts."""
    import backend.main as backend
    from tools.schemas import Profile
    from tools.tracker import ApplicationTracker

    db_file = str(tmp_path / "persistent.db")
    monkeypatch.setattr(backend, "tracker", ApplicationTracker(db_file))

    backend.tracker.save_profile(
        Profile(profile_id="prof_a", full_name="Alice Student", email="alice@edu.test", skills=["Python"]),
        workspace_id="ws_alice",
    )
    backend.tracker.save_profile(
        Profile(profile_id="prof_b", full_name="Bob Student", email="bob@edu.test", skills=["Java"]),
        workspace_id="ws_bob",
    )

    draft_a = client.get("/api/drafts/opp-google-sde", headers={"X-Workspace-Id": "ws_alice"}).json()
    draft_b = client.get("/api/drafts/opp-google-sde", headers={"X-Workspace-Id": "ws_bob"}).json()
    assert "Alice Student" in draft_a["coverLetter"]
    assert "Bob Student" in draft_b["coverLetter"]
    assert "Bob Student" not in draft_a["coverLetter"]

    # Approve Alice's draft; Bob's remains unapproved
    put_a = client.put(
        "/api/drafts/opp-google-sde",
        headers={"X-Workspace-Id": "ws_alice"},
        json={"tailoredBullets": draft_a["tailoredBullets"], "coverLetter": draft_a["coverLetter"], "approved": True},
    )
    assert put_a.status_code == 200 and put_a.json()["approved"] is True
    assert client.get("/api/drafts/opp-google-sde", headers={"X-Workspace-Id": "ws_bob"}).json()["approved"] is False

    # Simulate backend restart by replacing tracker with a fresh ApplicationTracker pointing to same DB
    monkeypatch.setattr(backend, "tracker", ApplicationTracker(db_file))
    restored_a = client.get("/api/drafts/opp-google-sde", headers={"X-Workspace-Id": "ws_alice"}).json()
    assert restored_a["approved"] is True
    assert "Alice Student" in restored_a["coverLetter"]

    # Deleting Alice's workspace leaves Bob's intact
    assert client.delete("/api/profile/data", headers={"X-Workspace-Id": "ws_alice"}).status_code == 200
    assert client.get("/api/drafts/opp-google-sde", headers={"X-Workspace-Id": "ws_alice"}).status_code == 409
    assert "Bob Student" in client.get("/api/drafts/opp-google-sde", headers={"X-Workspace-Id": "ws_bob"}).json()["coverLetter"]


def test_truthful_health_readiness_ops_metrics_and_container_manifest(monkeypatch):
    from pathlib import Path

    import yaml

    # Production without model credentials reports degraded health and 503 under strict readiness
    monkeypatch.setenv("ENV", "production")
    monkeypatch.setenv("INTERNIQ_BACKEND_API_KEY", "ops-secret-token")
    monkeypatch.setenv("LLM_PROVIDER", "vercel")
    for env_key in ("AI_GATEWAY_API_KEY", "VERCEL_OIDC_TOKEN", "LLM_MODEL"):
        monkeypatch.delenv(env_key, raising=False)

    non_strict = client.get("/api/health")
    assert non_strict.status_code == 200
    assert non_strict.json()["status"] == "degraded"
    assert non_strict.json()["ready"] is False
    assert non_strict.json()["model_ready"] is False

    strict = client.get("/api/health?strict=true")
    assert strict.status_code == 503
    assert strict.json()["status"] == "degraded"

    # When hosted preset credentials & model are set, readiness reflects configured AI state
    monkeypatch.setenv("LLM_PROVIDER", "gemini")
    monkeypatch.setenv("GEMINI_API_KEY", "synthetic-gemini-key")
    monkeypatch.setenv("LLM_MODEL", "gemini-2.5-flash")
    monkeypatch.setenv("INTERNIQ_INLINE_WORKER", "1")
    configured_health = client.get("/api/health")
    assert configured_health.json()["model_ready"] is True
    assert configured_health.json()["model_provider"]["endpoint_host"] == "generativelanguage.googleapis.com"

    # Operational telemetry endpoint requires service auth and exposes PII-free metrics
    assert client.get("/api/ops/metrics").status_code == 401
    metrics = client.get(
        "/api/ops/metrics",
        headers={"X-InternIQ-Service-Key": "ops-secret-token"},
    )
    assert metrics.status_code == 200
    body = metrics.json()
    assert body["http_requests_total"] >= 1
    assert "jobs_by_status" in body
    assert "worker_lease_ttl_seconds" in body

    # Verify Linux container packaging parity (API + separate worker sharing /data)
    root = Path(__file__).resolve().parents[2]
    compose = yaml.safe_load((root / "docker-compose.production.yml").read_text(encoding="utf-8"))
    assert "backend" in compose["services"] and "worker" in compose["services"]
    assert compose["services"]["worker"]["command"] == ["python", "-m", "backend.worker"]
    dockerfile = (root / "backend" / "Dockerfile").read_text(encoding="utf-8")
    assert "INTERNIQ_INLINE_WORKER=0" in dockerfile
    assert "HEALTHCHECK" in dockerfile
    assert "requirements.linux-" in dockerfile and "--require-hashes" in dockerfile
    assert "USER interniq" in dockerfile


def test_resume_recovers_verified_document_text_after_model_failure(monkeypatch):
    from docx import Document
    from tools.llm import ModelFailure

    def fail(*args, **kwargs):
        raise ModelFailure("resume_evidence_mismatch")

    monkeypatch.setenv("LLM_PROVIDER", "gemini")
    monkeypatch.setattr("tools.resume_intelligence.extract_profile_ai", fail)
    document = Document()
    document.add_paragraph("Synthetic Student")
    document.add_paragraph("Skills: Python, SQL")
    content = io.BytesIO()
    document.save(content)
    response = client.post("/api/profile/upload",
        files={"file": ("synthetic.docx", content.getvalue(), "application/octet-stream")},
        data={"hosted_processing_consent": "true"})
    assert response.status_code == 200
    body = response.json()
    assert "Python" in body["skills"]
    assert body["profileConfirmed"] is False
    assert body["extractionMetadata"]["backend"] == "document_text_rules"
    assert body["extractionWarnings"]


def test_resume_upload_without_consent_uses_document_parser(monkeypatch):
    from docx import Document

    def unexpected_hosted_extraction(*args, **kwargs):
        pytest.fail("Upload without consent must never invoke the hosted model")

    monkeypatch.setenv("LLM_PROVIDER", "gemini")
    monkeypatch.setattr("tools.resume_intelligence.extract_profile_ai", unexpected_hosted_extraction)
    document = Document()
    document.add_paragraph("Synthetic Student")
    document.add_paragraph("Skills: Python, SQL")
    content = io.BytesIO()
    document.save(content)
    response = client.post("/api/profile/upload",
        files={"file": ("synthetic.docx", content.getvalue(), "application/octet-stream")})
    assert response.status_code == 200
    body = response.json()
    assert "Python" in body["skills"]
    assert body["profileConfirmed"] is False
    assert body["extractionMetadata"]["backend"] == "document_text_rules"
