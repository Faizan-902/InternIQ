"""Late-write rejection and closure isolation on real local SQLite storage."""

import asyncio
import sqlite3
from datetime import UTC
from uuid import uuid4

import pytest

from agent.checkpointer import HybridSqliteCheckpointer
from backend.workflows import WorkflowService
from tools.jobs import JobStore
from tools.quotas import RequestQuota
from tools.schemas import Listing, Preference, Profile
from tools.tracker import ApplicationTracker
from tools.workspace_lifecycle import WorkspaceClosed


def profile():
    return Profile(
        profile_id="synthetic",
        full_name="Synthetic Student",
        email="",
        skills=["Python"],
    )


def test_deleted_workspace_rejects_late_writes_and_preserves_other_workspace(tmp_path):
    tracker = ApplicationTracker(str(tmp_path / "closed.sqlite3"))
    tracker.save_profile(profile(), workspace_id="owner")
    tracker.save_profile(profile(), workspace_id="other")
    tracker.delete_workspace_with_receipt(workspace_id="owner")
    writes = [
        lambda: tracker.save_profile(profile(), workspace_id="owner"),
        lambda: tracker.save_preference(
            Preference(profile_id="synthetic"), workspace_id="owner"
        ),
        lambda: tracker.save_run(
            "late-run", "synthetic", "running", workspace_id="owner"
        ),
        lambda: tracker.save_feedback(
            "fixture", "good_match", "", workspace_id="owner"
        ),
        lambda: RequestQuota(tracker.backend).reserve("owner", "workflow_run", 10),
        lambda: JobStore(tracker.backend).create(
            "late-job", "owner", "synthetic", "owner:late-job", {}
        ),
    ]
    for write in writes:
        with pytest.raises(WorkspaceClosed, match="workspace_closed"):
            write()
    assert tracker.get_profile(workspace_id="owner") is None
    assert tracker.get_profile(workspace_id="other") is not None
    assert (
        tracker.backend.fetchone(
            "SELECT status FROM workspace_lifecycle WHERE workspace_id='owner'"
        )["status"]
        == "deleted"
    )
    tracker.delete_workspace_with_receipt(workspace_id="owner")
    assert tracker.get_profile(workspace_id="owner") is None


def test_deadline_is_fixed_and_expired_workspace_cannot_renew_by_writing(tmp_path):
    tracker = ApplicationTracker(str(tmp_path / "expiry.sqlite3"))
    tracker.save_profile(profile(), workspace_id="owner")
    first = tracker.backend.fetchone(
        "SELECT * FROM workspace_lifecycle WHERE workspace_id='owner'"
    )
    tracker.save_profile(profile(), workspace_id="owner")
    second = tracker.backend.fetchone(
        "SELECT * FROM workspace_lifecycle WHERE workspace_id='owner'"
    )
    assert first == second
    assert first["expires_at"] - first["created_at"] == 30 * 86400
    tracker.backend.execute(
        "UPDATE workspace_lifecycle SET expires_at=0 WHERE workspace_id='owner'"
    )
    with pytest.raises(WorkspaceClosed):
        tracker.save_profile(profile(), workspace_id="owner")
    assert (
        tracker.backend.fetchone(
            "SELECT expires_at FROM workspace_lifecycle WHERE workspace_id='owner'"
        )["expires_at"]
        == 0
    )


def test_preparation_insert_cannot_recreate_deleted_workspace(tmp_path):
    from tools.preparation_store import PreparationService

    tracker = ApplicationTracker(str(tmp_path / "preparation.sqlite3"))
    tracker.delete_workspace_with_receipt(workspace_id="owner")

    def forbidden_model():
        raise AssertionError("Closed scope must be rejected before hosted processing")

    service = PreparationService(tracker.backend, model_factory=forbidden_model)
    opportunity = Listing(
        listing_id="fixture",
        source_id="manual_csv",
        source_record_id="1",
        canonical_url="https://example.com/synthetic",
        title="Python intern",
        organization="Synthetic",
        description="Python",
    )
    with pytest.raises(WorkspaceClosed):
        service.create(
            "owner", "synthetic-request-key", profile(), opportunity, consent=True
        )
    assert (
        tracker.backend.fetchall(
            "SELECT * FROM preparation_sessions WHERE workspace_id='owner'"
        )
        == []
    )


def test_checkpoint_registry_and_new_namespaced_thread_are_revoked(tmp_path):
    saver = HybridSqliteCheckpointer(str(tmp_path / "checkpoints.sqlite3"))
    run_id = str(uuid4())
    try:
        saver.register_run(
            run_id=run_id,
            workspace_id="owner",
            thread_id="owner:" + run_id,
            profile_id="synthetic",
            status="awaiting_approval",
        )
        saver.delete_workspace("owner")
        with pytest.raises(sqlite3.IntegrityError, match="workspace_closed"):
            saver.register_run(
                run_id=str(uuid4()),
                workspace_id="owner",
                thread_id="owner:" + str(uuid4()),
                profile_id="synthetic",
                status="running",
            )
        with pytest.raises(sqlite3.IntegrityError, match="workspace_closed"):
            saver._sync_conn.execute(
                "INSERT INTO checkpoints(thread_id,checkpoint_ns,checkpoint_id,type,checkpoint,metadata) VALUES(?,?,?,?,?,?)",
                ("owner:" + str(uuid4()), "", "fixture", "json", b"{}", b"{}"),
            )
    finally:
        saver.close()


def test_vector_cleanup_failure_leaves_workspace_closed_and_retryable(
    tmp_path, monkeypatch
):
    tracker = ApplicationTracker(str(tmp_path / "retry.sqlite3"))
    tracker.save_profile(profile(), workspace_id="owner")
    service = WorkflowService(tracker)
    original = service.memory_manager.delete_vector_scope

    def fail(*args):
        raise OSError("Synthetic managed-file failure")

    monkeypatch.setattr(service.memory_manager, "delete_vector_scope", fail)

    async def scenario():
        try:
            with pytest.raises(OSError):
                await service.purge_workspace("owner")
            with pytest.raises(WorkspaceClosed):
                tracker.save_profile(profile(), workspace_id="owner")
            assert service.jobs.acquire_worker("other-worker")
            service.jobs.release_worker("other-worker")
            monkeypatch.setattr(service.memory_manager, "delete_vector_scope", original)
            await service.purge_workspace("owner")
            tracker.delete_workspace_with_receipt(workspace_id="owner")
            assert tracker.get_profile(workspace_id="owner") is None
        finally:
            await service.close()
            if hasattr(service.checkpointer, "aclose"):
                await service.checkpointer.aclose()

    asyncio.run(scenario())


def test_expiry_maintenance_removes_relational_records_and_semantic_memory(tmp_path):
    tracker = ApplicationTracker(str(tmp_path / "retention.sqlite3"))
    service = WorkflowService(tracker)
    tracker.save_profile(profile(), workspace_id="expired")
    tracker.save_profile(profile(), workspace_id="active")
    fixture = Listing(
        listing_id="fixture",
        source_id="manual_csv",
        source_record_id="1",
        canonical_url="https://example.com/synthetic",
        title="Python intern",
        organization="Synthetic",
        description="Python",
    )
    service.memory_manager.index_listings([fixture], "expired")
    tracker.backend.execute(
        "UPDATE workspace_lifecycle SET expires_at=0 WHERE workspace_id='expired'"
    )

    async def scenario():
        try:
            assert await service.purge_expired_workspaces() == 1
            assert tracker.get_profile(workspace_id="expired") is None
            assert tracker.get_profile(workspace_id="active") is not None
            assert service.memory_manager.listing_index.count() == 0
            assert await service.purge_expired_workspaces() == 0
        finally:
            await service.close()
            if hasattr(service.checkpointer, "aclose"):
                await service.checkpointer.aclose()

    asyncio.run(scenario())


def test_legacy_backfill_uses_available_timestamp_without_extending_existing_scope(
    tmp_path,
):
    from datetime import datetime

    from tools.workspace_lifecycle import backfill_legacy_deadlines

    tracker = ApplicationTracker(str(tmp_path / "legacy.sqlite3"))
    tracker.save_profile(profile(), workspace_id="legacy")
    tracker.backend.execute(
        "UPDATE profiles SET updated_at='2020-01-01T00:00:00' WHERE workspace_id='legacy'"
    )
    tracker.backend.execute(
        "DELETE FROM workspace_lifecycle WHERE workspace_id='legacy'"
    )
    result = backfill_legacy_deadlines(tracker.backend)
    assert result["registered_scopes"] == 1
    row = tracker.backend.fetchone(
        "SELECT * FROM workspace_lifecycle WHERE workspace_id='legacy'"
    )
    assert row["created_at"] == datetime(2020, 1, 1, tzinfo=UTC).timestamp()
    assert row["expires_at"] == row["created_at"] + 30 * 86400
    assert backfill_legacy_deadlines(tracker.backend)["registered_scopes"] == 0


def test_late_vector_writer_cannot_recreate_erased_scope(tmp_path):
    import threading
    from concurrent.futures import ThreadPoolExecutor

    from agent.memory import (
        LISTING_EMBEDDING_IDENTITY,
        AgentMemoryManager,
        compute_text_embedding,
    )
    from tools.workspace_lifecycle import close_workspace

    path = str(tmp_path / "vectors.bin")
    tracker = ApplicationTracker(str(tmp_path / "vector-race.sqlite3"))
    api = AgentMemoryManager(tracker=tracker, faiss_index_path=path)
    worker = AgentMemoryManager(tracker=tracker, faiss_index_path=path)
    vector = compute_text_embedding("Python internship")
    ready, resume = threading.Event(), threading.Event()
    original_guard = worker.listing_index.write_guard

    def delayed_guard(scope):
        ready.set()
        assert resume.wait(timeout=10)
        original_guard(scope)

    worker.listing_index.write_guard = delayed_guard
    with ThreadPoolExecutor(max_workers=2) as pool:
        future = pool.submit(
            worker.listing_index.insert,
            "late",
            vector,
            {"listing_id": "late", "embedding_identity": LISTING_EMBEDDING_IDENTITY},
            "owner",
        )
        assert ready.wait(timeout=10)
        close_workspace(tracker.backend, "owner")
        deletion = pool.submit(api.delete_vector_scope, "owner")
        resume.set()
        with pytest.raises(WorkspaceClosed):
            future.result(timeout=10)
        assert deletion.result(timeout=10) == 0
    assert api.listing_index.count() == worker.listing_index.count() == 0


def test_guard_installation_batches_postgres_network_operations():
    from contextlib import contextmanager

    from tools.workspace_lifecycle import (
        install_checkpoint_guards,
        install_workspace_guards,
    )

    class BatchBackend:
        dialect = "postgres"

        def __init__(self):
            self.batches = []

        @contextmanager
        def transaction(self):
            statements = []
            self.batches.append(statements)
            class Connection:
                def execute(self, sql):
                    statements.append(sql)
            yield Connection()

    backend = BatchBackend()
    install_workspace_guards(backend, ("profiles", "drafts"))
    install_checkpoint_guards(backend, ("lg_checkpoints", "lg_checkpoint_writes"))
    assert [len(batch) for batch in backend.batches] == [5, 5]
    assert all("CREATE OR REPLACE TRIGGER" in batch[-1] for batch in backend.batches)
