"""Streaming workflow runs with explicit, resumable student decisions."""
import asyncio
import json
from datetime import datetime
from threading import Lock
from typing import Literal
from uuid import uuid4

from fastapi import APIRouter, HTTPException
from fastapi.encoders import jsonable_encoder
from fastapi.responses import StreamingResponse
from langgraph.types import Command
from pydantic import BaseModel, Field

from agent.pipeline import build_application_graph
from tools.schemas import Approval, Listing, Preference, Profile
from tools.tracker import ApplicationTracker


class WorkflowRequest(BaseModel):
    profile: Profile
    preference: Preference
    listings: list[Listing] = Field(default_factory=list, max_length=200)
    csv_content: str | None = Field(None, max_length=512_000)
    source_config: dict[str, str | list[str]] = Field(default_factory=dict, max_length=2)
    max_packets: int = Field(5, ge=1, le=10)


class DecisionRequest(Approval):
    action: Literal["save_draft", "update_tracker"]


class WorkflowService:
    def __init__(self, tracker: ApplicationTracker):
        self.tracker = tracker
        self.graph = build_application_graph(tracker)
        self.runs: dict[str, dict] = {}
        self.router = APIRouter()

        @self.router.post("/api/agent/run")
        async def start(payload: WorkflowRequest):
            if payload.profile.profile_id != payload.preference.profile_id:
                raise HTTPException(422, "Profile and preferences must belong to the same student")
            if len(self.runs) >= 128:
                raise HTTPException(429, "Run capacity reached. Delete completed runs before starting another.")
            run_id = str(uuid4())
            config = {"configurable": {"thread_id": run_id}, "recursion_limit": 40}
            self.runs[run_id] = {"config": config, "lock": Lock(), "status": "running"}
            return self.stream(run_id, {"run_id": run_id, **payload.model_dump()})

        @self.router.post("/api/agent/runs/{run_id}/resume")
        async def resume(run_id: str, payload: DecisionRequest):
            run = self.runs.get(run_id)
            if run is None:
                raise HTTPException(404, "Run not found")
            if payload.run_id != run_id:
                raise HTTPException(409, "Approval belongs to a different run")
            if run["status"] != "awaiting_approval":
                raise HTTPException(409, "Run is not awaiting a decision")
            if not run["lock"].acquire(blocking=False):
                raise HTTPException(409, "A decision is already being processed")
            run["status"] = "resuming"
            payload.decided_at = datetime.utcnow()
            return self.stream(run_id, Command(resume=payload.model_dump()), lock_acquired=True)

        @self.router.delete("/api/agent/runs/{run_id}")
        async def delete_run(run_id: str):
            run = self.runs.get(run_id)
            if run is None:
                raise HTTPException(404, "Run not found")
            if run["status"] in {"running", "resuming"}:
                raise HTTPException(409, "Wait for the active operation to finish")
            await self.graph.checkpointer.adelete_thread(run_id)
            del self.runs[run_id]
            return {"status": "deleted"}

    def stream(self, run_id, input_state, *, lock_acquired=False):
        run = self.runs[run_id]

        async def events():
            try:
                async for update in self.graph.astream(input_state, run["config"], stream_mode="updates"):
                    if "__interrupt__" in update:
                        run["status"] = "awaiting_approval"
                        event = {"type": "approval_required", "runId": run_id, "review": update["__interrupt__"][0].value}
                    else:
                        node, result = next(iter(update.items()))
                        event = {"type": "progress", "runId": run_id, "step": node, **result}
                    yield f"data: {json.dumps(jsonable_encoder(event))}\n\n"
                if run["status"] != "awaiting_approval":
                    run["status"] = "complete"
                    yield f'data: {json.dumps({"type": "complete", "runId": run_id})}\n\n'
            except asyncio.CancelledError:
                run["status"] = "disconnected"
                raise
            except Exception:
                run["status"] = "failed"
                yield f'data: {json.dumps({"type": "error", "runId": run_id, "message": "Workflow failed. Review the input and start another run."})}\n\n'
            finally:
                if lock_acquired:
                    run["lock"].release()

        return StreamingResponse(events(), media_type="text/event-stream", headers={
            "Cache-Control": "no-cache", "X-Accel-Buffering": "no",
        })
