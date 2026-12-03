"""Runtime observations are distinct from flags, liveness and hosted acceptance."""

import time

import pytest
from fastapi.testclient import TestClient
from langgraph.checkpoint.memory import InMemorySaver

import backend.main as backend
from agent.checkpointer import HybridSqliteCheckpointer
from tools.jobs import JobStore
from tools.tracker import ApplicationTracker


@pytest.fixture
def runtime(tmp_path, monkeypatch):
    tracker = ApplicationTracker(str(tmp_path / "runtime.db"))
    checkpoint = HybridSqliteCheckpointer(str(tmp_path / "checkpoints.db"))
    monkeypatch.setattr(backend, "tracker", tracker)
    monkeypatch.setattr(backend.workflow_service, "embedding_model_ready", True)
    monkeypatch.setattr(backend.workflow_service, "checkpointer", checkpoint)
    for name in ("ENV", "INTERNIQ_RUNTIME_MODE"):
        monkeypatch.setenv(name, "production")
    monkeypatch.setenv("INTERNIQ_INLINE_WORKER", "0")
    monkeypatch.setenv("INTERNIQ_BACKEND_API_KEY", "synthetic-service-key-123456789012345")
    monkeypatch.setenv("LLM_PROVIDER", "openai")
    monkeypatch.setenv("LLM_MODEL", "synthetic-model")
    monkeypatch.setenv("OPENAI_API_KEY", "synthetic-provider-key-not-real")
    store = JobStore(tracker.backend)
    yield TestClient(backend.app), store
    checkpoint.close()


def test_inline_flag_and_writer_lease_are_not_worker_heartbeat(runtime, monkeypatch):
    client, store = runtime
    monkeypatch.setenv("INTERNIQ_INLINE_WORKER", "1")
    assert store.acquire_worker("writer")
    response = client.get("/api/health?strict=true")
    assert response.status_code == 503
    assert response.json()["worker_alive"] is False
    assert client.get("/api/live").json()["status"] == "alive"


def test_idle_worker_is_observed_without_holding_writer_lease(runtime):
    client, store = runtime
    store.pulse_worker("idle")
    assert store.backend.fetchone("SELECT * FROM workflow_worker_lease WHERE lease_name='graph_writer'") is None
    response = client.get("/api/health?strict=true")
    assert response.status_code == 200
    assert response.json()["worker_alive"] is True
    assert response.json()["hosted_model_access_verified"] is False
    assert response.json()["model_provider"]["readiness_scope"] == "configuration_only"
    store.retire_worker("idle")
    assert client.get("/api/health?strict=true").status_code == 503


@pytest.mark.parametrize("offset", [-25, 100])
def test_stale_or_far_future_heartbeat_cannot_claim_readiness(runtime, offset):
    client, store = runtime
    store.pulse_worker("unreliable-clock", now=time.time() + offset)
    assert client.get("/api/health?strict=true").status_code == 503


def test_ephemeral_checkpoint_does_not_inherit_tracker_durability(runtime, monkeypatch):
    client, store = runtime
    store.pulse_worker("idle")
    monkeypatch.setattr(backend.workflow_service, "checkpointer", InMemorySaver())
    response = client.get("/api/health?strict=true")
    assert response.status_code == 503
    assert response.json()["checkpointer"] == "in_memory"


def test_retiring_one_worker_preserves_other_worker_observation(runtime):
    client, store = runtime
    store.pulse_worker("one")
    store.pulse_worker("two")
    store.retire_worker("one")
    assert client.get("/api/health?strict=true").status_code == 200
