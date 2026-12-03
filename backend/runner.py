"""Persistent LangGraph worker; subscribers do not own execution.

https://docs.langchain.com/oss/python/langgraph/interrupts
https://docs.langchain.com/oss/python/langgraph/persistence
Recovery can replay unfinished nodes, so graph side effects remain idempotent.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import time
from uuid import uuid4

from fastapi.encoders import jsonable_encoder
from langgraph.types import Command

from agent.limits import ExecutionBudget
from tools.jobs import JobStore, LeaseLost

logger = logging.getLogger("interniq.worker")


class DurableRunner:
    def __init__(self, service):
        self.service = service
        self.jobs: JobStore = service.jobs
        self.owner = uuid4().hex
        self.task = None

    def start(self):
        if self.task is None or self.task.done():
            self.task = asyncio.create_task(self.serve())

    async def close(self):
        if self.task and not self.task.done():
            self.task.cancel()
            await asyncio.gather(self.task, return_exceptions=True)
        self.task = None

    async def _status(self, row, status):
        run = self.service.runs.get(row["run_id"])
        if run:
            run["status"] = status
        self.service.tracker.save_run(
            row["run_id"], row["profile_id"], status, workspace_id=row["workspace_id"]
        )
        if hasattr(self.service.checkpointer, "aupdate_run_status"):
            await self.service.checkpointer.aupdate_run_status(row["run_id"], status)
        run = self.service.runs.get(row["run_id"])
        if run:
            run["status"] = status

    async def serve(self):
        last_pulse = float('-inf')
        try:
            while True:
                try:
                    if time.monotonic() - last_pulse >= 5:
                        await asyncio.to_thread(self.jobs.pulse_worker, self.owner)
                        last_pulse = time.monotonic()
                    if not await asyncio.to_thread(
                        self.jobs.acquire_worker, self.owner
                    ):
                        await asyncio.sleep(0.5)
                        continue
                    row = await asyncio.to_thread(self.jobs.claim, self.owner)
                    if row is None:
                        await asyncio.to_thread(self.jobs.release_worker, self.owner)
                        await asyncio.sleep(0.3)
                        continue
                    await self.execute(row)
                except asyncio.CancelledError:
                    raise
                except Exception:  # noqa: BLE001 - retry store access without leaking private SQL parameters
                    logger.warning(
                        "Workflow storage unavailable; retrying",
                        extra={"event_code": "worker_storage_unavailable"},
                    )
                    await asyncio.sleep(1)

        finally:
            await asyncio.to_thread(self.jobs.release_worker, self.owner)
            await asyncio.to_thread(self.jobs.retire_worker, self.owner)

    async def execute(self, row):
        parent = asyncio.current_task()
        lease_lost = False
        last_tick = time.monotonic()

        async def account_time():
            nonlocal last_tick
            current = time.monotonic()
            delta = max(0, current - last_tick)
            changed = await asyncio.to_thread(
                self.jobs.backend.execute,
                """UPDATE workflow_jobs SET automated_seconds=automated_seconds+?
                WHERE run_id=? AND workspace_id=? AND generation=? AND lease_token=?""",
                (
                    delta,
                    row["run_id"],
                    row["workspace_id"],
                    row["generation"],
                    row["lease_token"],
                ),
            )
            if not changed:
                raise LeaseLost("Workflow accounting ownership lost")
            last_tick = current

        async def heartbeat():
            nonlocal lease_lost
            while True:
                await asyncio.sleep(5)
                try:
                    await asyncio.to_thread(self.jobs.heartbeat, row, self.owner)
                    await asyncio.to_thread(self.jobs.pulse_worker, self.owner)
                    await account_time()
                except Exception:  # noqa: BLE001 - cancel owned graph; never log private inputs
                    lease_lost = True
                    parent.cancel()
                    return

        beat = asyncio.create_task(heartbeat())
        try:
            await self._status(row, "running")
            if int(row["attempts"]) > 3:
                self.jobs.append(
                    row,
                    {
                        "type": "error",
                        "message": "Worker recovery limit reached. No application was submitted.",
                    },
                )
                await account_time()
                if self.jobs.finish(row, "retry_exhausted"):
                    await self._status(row, "retry_exhausted")
                return
            timeout = min(
                max(float(os.getenv("REQUEST_TIMEOUT_SECONDS", "120")), 5), 600
            )
            remaining = timeout - float(row.get("automated_seconds", 0))
            if remaining <= 0:
                raise TimeoutError
            config = {
                "configurable": {"thread_id": row["thread_id"]},
                "recursion_limit": 40,
            }
            snapshot = await self.service.graph.aget_state(config)
            values = dict(snapshot.values or {}) if snapshot else {}
            interrupted = any(
                getattr(task, "interrupts", ())
                for task in (snapshot.tasks if snapshot else ())
            )
            budget_update = {}
            if values.get("budget") and (
                int(row["attempts"]) > 1 or row["mode"] == "resume"
            ):
                budget = ExecutionBudget.model_validate(values["budget"]).model_copy(
                    update={
                        "started_at": time.monotonic(),
                        "paused_at": None,
                        "human_pause_seconds": 0.0,
                        "carried_seconds": float(row.get("automated_seconds", 0)),
                    }
                )
                budget_update = {"budget": budget}
            stored_input = json.loads(row["input_json"])
            if row["mode"] == "resume" and (interrupted or "approve" in snapshot.next):
                graph_input = Command(resume=stored_input, update=budget_update)
            elif values:
                graph_input = Command(update=budget_update) if budget_update else None
            else:
                graph_input = stored_input
            self.jobs.append(
                row,
                {
                    "type": "worker_started",
                    "attempt": row["attempts"],
                    "recovered": bool(values),
                    "operation": row["mode"],
                },
            )
            paused = False
            async with asyncio.timeout(remaining):
                async for update in self.service.graph.astream(
                    graph_input, config, stream_mode="updates", durability="sync"
                ):
                    if "__interrupt__" in update:
                        paused = True
                        event = {
                            "type": "approval_required",
                            "review": update["__interrupt__"][0].value,
                        }
                    else:
                        node, result = next(iter(update.items()))
                        event = {"type": "progress", "step": node, **result}
                        if str(result.get("completion_status", "")).startswith(
                            "failed_"
                        ):
                            self.jobs.append(
                                row,
                                {
                                    "type": "error",
                                    "message": "AI workflow unavailable or invalid; no completed run was recorded.",
                                },
                            )
                            await account_time()
                            if self.jobs.finish(row, str(result["completion_status"])):
                                await self._status(
                                    row, str(result["completion_status"])
                                )
                            return
                    self.jobs.append(row, jsonable_encoder(event))
                await account_time()
                if paused:
                    if self.jobs.finish(row, "awaiting_approval"):
                        await self._status(row, "awaiting_approval")
                else:
                    final = await self.service.graph.aget_state(config)
                    status = (
                        (final.values or {}).get("completion_status") if final else None
                    )
                    self.jobs.append(
                        row, {"type": "complete", "completionStatus": status}
                    )
                    if self.jobs.finish(row, "complete"):
                        await self._status(row, "complete")
            logger.info(
                "Workflow operation ended",
                extra={
                    "event_code": "workflow_operation_finished",
                    "run_id": row["run_id"],
                },
            )
        except asyncio.CancelledError:
            # Cancellation releases only our lease. Durable input/checkpoints survive.
            try:
                await account_time()
                self.jobs.requeue(row)
            except Exception:  # noqa: BLE001 - expired lease is recovered by another worker
                logger.warning(
                    "Worker stopped before lease release",
                    extra={"event_code": "worker_stop_pending_recovery"},
                )
            if not lease_lost:
                raise
        except TimeoutError:
            try:
                self.jobs.append(
                    row,
                    {
                        "type": "error",
                        "message": "Workflow timed out within its execution budget.",
                    },
                )
                await account_time()
                if self.jobs.finish(row, "timed_out"):
                    await self._status(row, "timed_out")
            except LeaseLost:
                pass
        except LeaseLost:
            logger.warning(
                "Workflow lease lost",
                extra={"event_code": "workflow_lease_lost", "run_id": row["run_id"]},
            )
        except Exception:  # noqa: BLE001 - provider/checkpoint failures must not expose PII
            try:
                self.jobs.append(
                    row,
                    {
                        "type": "error",
                        "message": "Workflow failed. Its last durable checkpoint is retained for inspection.",
                    },
                )
                await account_time()
                if self.jobs.finish(row, "failed"):
                    await self._status(row, "failed")
            except Exception:  # noqa: BLE001 - leave lease for bounded recovery on storage outage
                logger.warning(
                    "Worker failure pending lease recovery",
                    extra={"event_code": "worker_failure_pending_recovery"},
                )
            logger.warning(
                "Workflow operation failed",
                extra={"event_code": "workflow_failed", "run_id": row["run_id"]},
            )
        finally:
            beat.cancel()
            await asyncio.gather(beat, return_exceptions=True)
