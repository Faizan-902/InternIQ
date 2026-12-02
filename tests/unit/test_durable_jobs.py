"""Durable queue/real LangGraph protocol tests with synthetic offline fixtures."""

import asyncio
import json
import time
from datetime import date, timedelta
from uuid import uuid4

import pytest

from backend.workflows import WorkflowService
from tools.jobs import JobStore, LeaseLost
from tools.persistence import SQLiteBackend
from tools.tracker import ApplicationTracker


def payload(run_id, workspace="owner"):
    return {
        "run_id": run_id,
        "workspace_id": workspace,
        "profile": {
            "profile_id": "student",
            "full_name": "Synthetic Student",
            "email": "",
            "skills": ["Python"],
        },
        "preference": {"profile_id": "student", "target_roles": ["Python Intern"]},
        "listings": [
            {
                "listing_id": f"fixture-{i}",
                "source_id": "manual_csv",
                "source_record_id": str(i),
                "canonical_url": f"https://example.com/synthetic-fixture/{i}",
                "title": "Python Intern",
                "organization": "SyntheticCorp",
                "description": f"Python development synthetic project {i}",
                "required_skills": ["Python"],
                "deadline": (date.today() + timedelta(days=10)).isoformat(),
            }
            for i in range(5)
        ],
    }


def enqueue(service, workspace="owner"):
    run_id = str(uuid4())
    thread_id = workspace + ":" + run_id
    service.jobs.create(
        run_id, workspace, "student", thread_id, payload(run_id, workspace)
    )
    return run_id


async def wait_status(service, run_id, target):
    async def wait():
        while service.jobs.get(run_id, "owner")["status"] != target:
            await asyncio.sleep(0.03)

    await asyncio.wait_for(wait(), 20)


async def close_service(service):
    await service.close()
    if hasattr(service.checkpointer, "aclose"):
        await service.checkpointer.aclose()


def test_subscriber_disconnect_does_not_cancel_graph_and_events_are_replayable(
    tmp_path,
):
    service = WorkflowService(
        ApplicationTracker(str(tmp_path / "disconnected.sqlite3"))
    )

    async def scenario():
        try:
            run_id = enqueue(service)
            await service._resolve_run(run_id, "owner")
            service.ensure_worker()
            response = service.stream(run_id)
            first = await response.body_iterator.__anext__()
            assert "queued" in first
            await response.body_iterator.aclose()
            await wait_status(service, run_id, "awaiting_approval")
            assert service.tracker.get_events(workspace_id="owner") == []
            rows = service.jobs.events(run_id, "owner")
            events = [json.loads(row["event_json"]) for row in rows]
            assert events[-1]["type"] == "approval_required"
            assert any(event.get("step") == "rank" for event in events)
            assert service.jobs.events(run_id, "other-owner") == []
            cursor = rows[2]["sequence"]
            replay = service.jobs.events(run_id, "owner", cursor)
            assert replay and all(row["sequence"] > cursor for row in replay)
        finally:
            await close_service(service)

    asyncio.run(scenario())


def test_worker_restarts_from_committed_node_without_repeating_plan(tmp_path):
    path = str(tmp_path / "recovery.sqlite3")
    first = WorkflowService(ApplicationTracker(path))

    class PausedAfterPlan:
        def __init__(self, graph):
            self.graph = graph
            self.halted = asyncio.Event()

        def __getattr__(self, name):
            return getattr(self.graph, name)

        async def astream(self, *args, **kwargs):
            async for event in self.graph.astream(*args, **kwargs):
                if "act" in event:
                    self.halted.set()
                    await asyncio.Event().wait()
                yield event

    first.graph = PausedAfterPlan(first.graph)
    second = None

    async def scenario():
        nonlocal second
        try:
            run_id = enqueue(first)
            first.ensure_worker()

            await asyncio.wait_for(first.graph.halted.wait(), 20)
            checkpoint = await first.graph.aget_state(
                {"configurable": {"thread_id": "owner:" + run_id}}
            )
            assert checkpoint.values.get("current_plan") is not None
            await close_service(first)
            second = WorkflowService(ApplicationTracker(path))
            second.ensure_worker()
            await wait_status(second, run_id, "awaiting_approval")
            events = [
                json.loads(row["event_json"])
                for row in second.jobs.events(run_id, "owner")
            ]
            assert sum(event.get("step") == "plan" for event in events) == 1
            assert any(
                event["type"] == "worker_started" and event.get("recovered")
                for event in events
            )
            assert second.tracker.get_events(workspace_id="owner") == []
        finally:
            if second:
                await close_service(second)
            await close_service(first)

    asyncio.run(scenario())


def test_database_leases_exclude_other_writers_and_expired_owner_cannot_publish(
    tmp_path,
):
    path = str(tmp_path / "leases.sqlite3")
    first = JobStore(SQLiteBackend(path))
    second = JobStore(SQLiteBackend(path))
    run_id = str(uuid4())
    first.create(run_id, "owner", "student", "owner:" + run_id, payload(run_id))
    now = time.time()
    assert first.acquire_worker("writer-a", now=now)
    assert not second.acquire_worker("writer-b", now=now)
    row = first.claim("writer-a", now=now)
    assert row and row["attempts"] == 1
    first.append(row, {"type": "progress", "step": "perceive"})
    assert second.acquire_worker("writer-b", now=now + 61)
    recovered = second.claim("writer-b", now=now + 61)
    assert recovered and recovered["attempts"] == 2
    with pytest.raises(LeaseLost):
        first.append(row, {"type": "complete"})
    assert not first.finish(row, "complete")
    second.append(recovered, {"type": "progress", "step": "plan"})
    assert [r["sequence"] for r in second.events(run_id, "owner")] == [1, 2, 3]


def test_durable_review_lock_serializes_edit_and_resume_and_export_deletion(tmp_path):
    tracker = ApplicationTracker(str(tmp_path / "review.sqlite3"))
    jobs = JobStore(tracker.backend)
    run_id = str(uuid4())
    jobs.create(run_id, "owner", "student", "owner:" + run_id, payload(run_id))
    tracker.backend.execute(
        "UPDATE workflow_jobs SET status='awaiting_approval' WHERE run_id=?", (run_id,)
    )
    token = jobs.lock_review(run_id, "owner")
    assert token and jobs.lock_review(run_id, "owner") is None
    assert not jobs.enqueue_resume(
        run_id, "other-owner", token, {"user_decision": "approve"}
    )
    assert jobs.enqueue_resume(run_id, "owner", token, {"user_decision": "approve"})
    assert not jobs.enqueue_resume(run_id, "owner", token, {"user_decision": "reject"})
    assert jobs.get(run_id, "owner")["generation"] == 2
    exported = tracker.export_all_user_data(workspace_id="owner")
    assert len(exported["workflow_jobs"]) == len(exported["workflow_events"]) == 1
    tracker.delete_workspace_with_receipt(workspace_id="owner")
    assert jobs.get(run_id, "owner") is None and jobs.events(run_id, "owner") == []


def test_expired_review_lock_recovers_without_unlocking_live_editor(tmp_path):
    jobs = JobStore(SQLiteBackend(str(tmp_path / "stale-review.sqlite3")))
    run_id = str(uuid4())
    jobs.create(run_id, "owner", "student", "owner:" + run_id, payload(run_id),
                initial_status="awaiting_approval")
    old_token = jobs.lock_review(run_id, "owner")
    assert jobs.get(run_id, "owner")["status"] == "editing"
    jobs.backend.execute("UPDATE workflow_jobs SET lease_until=? WHERE run_id=?",
                         (time.time() - 1, run_id))
    assert jobs.get(run_id, "other-owner") is None
    assert jobs.get(run_id, "owner")["status"] == "awaiting_approval"
    new_token = jobs.lock_review(run_id, "owner")
    assert new_token and new_token != old_token
    jobs.unlock_review(run_id, "owner", old_token)
    assert jobs.get(run_id, "owner")["status"] == "editing"
    assert not jobs.enqueue_resume(run_id, "owner", old_token, {})
    assert jobs.enqueue_resume(run_id, "owner", new_token, {"user_decision": "reject"})


def test_expired_worker_cannot_finish_before_replacement_claims(tmp_path):
    jobs = JobStore(SQLiteBackend(str(tmp_path / "expired-worker.sqlite3")))
    run_id = str(uuid4())
    jobs.create(run_id, "owner", "student", "owner:" + run_id, payload(run_id))
    assert jobs.acquire_worker("worker")
    row = jobs.claim("worker")
    jobs.backend.execute("UPDATE workflow_jobs SET lease_until=? WHERE run_id=?",
                         (time.time() - 1, run_id))
    assert not jobs.finish(row, "complete")
    with pytest.raises(LeaseLost):
        jobs.append(row, {"type": "complete"})
    assert jobs.get(run_id, "owner")["status"] == "running"


def test_expired_job_is_not_resurrected_by_review_recovery(tmp_path):
    jobs = JobStore(SQLiteBackend(str(tmp_path / "expired-job.sqlite3")))
    run_id = str(uuid4())
    jobs.create(run_id, "owner", "student", "owner:" + run_id, payload(run_id),
                initial_status="awaiting_approval")
    jobs.lock_review(run_id, "owner")
    jobs.backend.execute("UPDATE workflow_jobs SET lease_until=0,expires_at=? WHERE run_id=?",
                         (time.time() - 1, run_id))
    assert jobs.get(run_id, "owner") is None
    assert jobs.get(run_id, "owner", include_expired=True)["status"] == "editing"
    assert jobs.lock_review(run_id, "owner") is None


def test_repeated_recovery_stops_before_fourth_graph_execution(tmp_path):
    service = WorkflowService(ApplicationTracker(str(tmp_path / "attempt-cap.sqlite3")))

    class MustNotExecute:
        async def aget_state(self, *args, **kwargs):
            raise AssertionError("Fourth attempt must stop before accessing the graph")

    service.graph = MustNotExecute()

    async def scenario():
        try:
            run_id = enqueue(service)
            service.jobs.backend.execute(
                "UPDATE workflow_jobs SET attempts=3 WHERE run_id=?", (run_id,)
            )
            service.ensure_worker()
            await wait_status(service, run_id, "retry_exhausted")
            assert service.tracker.get_events(workspace_id="owner") == []
            events = [json.loads(row["event_json"]) for row in service.jobs.events(run_id, "owner")]
            assert events[-1]["type"] == "error"
        finally:
            await close_service(service)

    asyncio.run(scenario())


def test_recovered_budget_keeps_automated_time_and_excludes_human_pause(monkeypatch):
    from agent.limits import ExecutionBudget

    monkeypatch.setattr("agent.limits.time.monotonic", lambda: 102.0)
    budget = ExecutionBudget(timeout_seconds=10, carried_seconds=9, started_at=100)
    assert budget.elapsed_seconds() == 11
    assert budget.is_timed_out()
    paused = ExecutionBudget(timeout_seconds=30, carried_seconds=5, started_at=100, paused_at=101)
    assert paused.elapsed_seconds() == 6
