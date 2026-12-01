"""Streaming workflow runs with durable persistence, workspace isolation, and explicit resume."""

from __future__ import annotations

import asyncio
import hashlib
import json
import os
import re
from datetime import datetime
from threading import Lock
from typing import Any, Literal
from uuid import uuid4

from fastapi import APIRouter, HTTPException, Request
from fastapi.encoders import jsonable_encoder
from fastapi.responses import StreamingResponse
from langgraph.types import Command
from pydantic import BaseModel, Field

from agent.checkpointer import HybridSqliteCheckpointer
from agent.memory import AgentMemoryManager
from agent.pipeline import build_application_graph
from agent.verifier import ClaimVerifier
from tools.packet import build_application_packet
from tools.schemas import ApplicationDraft, Approval, Listing, Preference, Profile, ScoreBreakdown
from tools.tracker import ApplicationTracker

WORKSPACE_COOKIE = "interniq_workspace"
WORKSPACE_RE = re.compile(r"^[a-zA-Z0-9._:-]{1,128}$")


def extract_workspace_id(request: Request | None) -> str:
    """Resolve workspace identity from X-InternIQ-Workspace, X-Workspace-Id, or session cookie."""
    if request is None:
        return "default"
    raw = (
        request.headers.get("x-interniq-workspace")
        or request.headers.get("x-workspace-id")
        or ""
    ).strip()
    if raw:
        if not WORKSPACE_RE.match(raw):
            raise HTTPException(400, "Invalid workspace identifier")
        return raw
    token = request.cookies.get(WORKSPACE_COOKIE)
    if token and re.fullmatch(r"[a-f0-9]{64}", token):
        return hashlib.sha256(token.encode("utf-8")).hexdigest()
    return "default"


resolve_workspace_id = extract_workspace_id


class WorkflowRequest(BaseModel):
    profile: Profile
    preference: Preference
    listings: list[Listing] = Field(default_factory=list, max_length=200)
    csv_content: str | None = Field(None, max_length=512_000)
    source_config: dict[str, str | list[str]] = Field(default_factory=dict, max_length=4)
    max_packets: int = Field(5, ge=1, le=10)
    use_feedback_weights: bool = False


class DecisionRequest(Approval):
    action: Literal["save_draft", "update_tracker"]
    packet_version: int | None = None
    profile_id: str | None = None


class PacketEditRequest(BaseModel):
    opportunity_id: str
    tailored_bullets: list[str] = Field(default_factory=list, max_length=12)
    cover_letter: str = Field(min_length=1, max_length=16_000)
    profile_id: str | None = None


class WorkflowService:
    def __init__(
        self,
        tracker: ApplicationTracker,
        checkpoint_db_path: str | None = None,
        memory_manager: AgentMemoryManager | None = None,
        auth_dependency: Any = None,
    ):
        self.tracker = tracker
        ckpt_path = checkpoint_db_path or (
            f"{tracker.db_path}.checkpoints.db" if tracker.db_path != ":memory:" else ":memory:"
        )
        if getattr(getattr(tracker, "backend", None), "dialect", None) == "postgres":
            self.checkpointer = tracker.create_checkpointer()
        else:
            self.checkpointer = HybridSqliteCheckpointer(ckpt_path) if ckpt_path != ":memory:" else None
        self.memory_manager = memory_manager or AgentMemoryManager(
            tracker=tracker,
            faiss_index_path=(
                f"{tracker.db_path}.faiss.bin" if tracker.db_path != ":memory:" else None
            ),
        )
        self.graph = build_application_graph(
            tracker,
            checkpointer=self.checkpointer,
            memory_manager=self.memory_manager,
        )
        self.runs: dict[str, dict[str, Any]] = {}
        self._runs_lock = Lock()
        deps = [auth_dependency] if auth_dependency is not None else []
        self.router = APIRouter(dependencies=deps)

        @self.router.post("/api/agent/run")
        async def start(payload: WorkflowRequest, request: Request):
            workspace_id = extract_workspace_id(request)
            if payload.profile.profile_id != payload.preference.profile_id:
                raise HTTPException(422, "Profile and preferences must belong to the same student")
            if len(self.runs) >= 256:
                raise HTTPException(429, "Run capacity reached. Delete completed runs before starting another.")

            run_id = str(uuid4())
            thread_id = f"{workspace_id}:{run_id}"
            config = {"configurable": {"thread_id": thread_id}, "recursion_limit": 40}
            self.tracker.save_profile(payload.profile, workspace_id=workspace_id)
            self.tracker.save_preference(payload.preference, workspace_id=workspace_id)
            self.tracker.save_run(
                run_id,
                payload.profile.profile_id,
                "running",
                goal=", ".join(payload.preference.target_roles),
                workspace_id=workspace_id,
            )
            run_meta = {
                "config": config,
                "lock": Lock(),
                "status": "running",
                "workspace_id": workspace_id,
                "profile_id": payload.profile.profile_id,
                "thread_id": thread_id,
            }
            with self._runs_lock:
                self.runs[run_id] = run_meta
            if hasattr(self.checkpointer, "aregister_run"):
                await self.checkpointer.aregister_run(
                    run_id=run_id,
                    workspace_id=workspace_id,
                    thread_id=thread_id,
                    profile_id=payload.profile.profile_id,
                    status="running",
                )
            return self.stream(
                run_id,
                {"run_id": run_id, "workspace_id": workspace_id, **payload.model_dump()},
            )

        @self.router.get("/api/agent/runs/{run_id}")
        async def get_run_status(run_id: str, request: Request):
            workspace_id = extract_workspace_id(request)
            run = await self._resolve_run(run_id, workspace_id)
            snapshot = await self.graph.aget_state(run["config"])
            values = dict(snapshot.values or {}) if snapshot else {}
            drafts_map = values.get("drafts_map", {}) or {}
            versions = {
                opp_id: (d.version if hasattr(d, "version") else d.get("version", 1))
                for opp_id, d in drafts_map.items()
            }
            return {
                "runId": run_id,
                "workspaceId": workspace_id,
                "status": run["status"],
                "completionStatus": values.get("completion_status"),
                "packets": jsonable_encoder(values.get("packets", {})),
                "packetVersions": versions,
                "rankedListingIds": values.get("ranked_listing_ids", []),
                "rankingWeightsVersion": values.get("ranking_weights_version", "v1.0-default"),
                "recordedEventId": values.get("recorded_event_id"),
            }

        @self.router.post("/api/agent/runs/{run_id}/edit")
        async def edit_packet(run_id: str, payload: PacketEditRequest, request: Request):
            workspace_id = extract_workspace_id(request)
            run = await self._resolve_run(run_id, workspace_id)
            if run["status"] != "awaiting_approval":
                raise HTTPException(409, "Run is not awaiting review")

            snapshot = await self.graph.aget_state(run["config"])
            values = dict(snapshot.values or {})
            raw_profile = values.get("profile")
            profile = (
                raw_profile
                if isinstance(raw_profile, Profile)
                else (Profile.model_validate(raw_profile) if raw_profile is not None else None)
            )
            if payload.profile_id and profile and profile.profile_id != payload.profile_id:
                raise HTTPException(409, "Decision belongs to a different student profile")

            drafts_map = dict(values.get("drafts_map", {}) or {})
            packets = dict(values.get("packets", {}) or {})
            listings = [
                item if isinstance(item, Listing) else Listing.model_validate(item)
                for item in (values.get("listings", []) or [])
            ]
            scores_map = dict(values.get("scores_map", {}) or {})

            if payload.opportunity_id not in drafts_map:
                raise HTTPException(404, "Opportunity draft not found in this run")
            listing = next((l for l in listings if l.listing_id == payload.opportunity_id), None)
            if listing is None or profile is None:
                raise HTTPException(404, "Opportunity or profile unavailable in paused run")

            raw_draft = drafts_map[payload.opportunity_id]
            prev_draft = (
                raw_draft
                if isinstance(raw_draft, ApplicationDraft)
                else ApplicationDraft.model_validate(raw_draft)
            )
            edited = prev_draft.model_copy(
                deep=True,
                update={
                    "tailored_resume_bullets": [b.strip() for b in payload.tailored_bullets if b.strip()],
                    "cover_letter": payload.cover_letter,
                    "version": prev_draft.version + 1,
                    "approved_at": None,
                },
            )
            ClaimVerifier(profile, listing).audit_draft(edited)
            drafts_map[payload.opportunity_id] = edited
            raw_score = scores_map.get(payload.opportunity_id)
            score = (
                raw_score
                if isinstance(raw_score, ScoreBreakdown)
                else (ScoreBreakdown.model_validate(raw_score) if raw_score is not None else None)
            )
            if score is not None:
                packets[payload.opportunity_id] = build_application_packet(listing, profile, edited, score)
            await self.graph.aupdate_state(
                run["config"],
                {"drafts_map": drafts_map, "packets": packets},
            )
            return {
                "runId": run_id,
                "opportunityId": payload.opportunity_id,
                "version": edited.version,
                "tailoredBullets": edited.tailored_resume_bullets,
                "coverLetter": edited.cover_letter,
                "profileFactsVerified": edited.is_fully_grounded,
                "unsupportedClaimCount": edited.unsupported_claim_count,
                "approved": False,
                "audit": [
                    f"[{c.status.value}] {c.claim_text}"
                    for c in edited.claims
                    if c.status.value != "supported"
                ],
                "packet": jsonable_encoder(packets.get(payload.opportunity_id)),
            }

        @self.router.post("/api/agent/runs/{run_id}/resume")
        async def resume(run_id: str, payload: DecisionRequest, request: Request):
            workspace_id = extract_workspace_id(request)
            run = await self._resolve_run(run_id, workspace_id)
            if payload.run_id != run_id:
                raise HTTPException(409, "Approval belongs to a different run")
            if run["status"] != "awaiting_approval":
                raise HTTPException(409, "Run is not awaiting a decision")

            snapshot = await self.graph.aget_state(run["config"])
            values = dict(snapshot.values or {}) if snapshot else {}
            raw_profile = values.get("profile")
            profile_id_val = (
                raw_profile.profile_id
                if isinstance(raw_profile, Profile)
                else (raw_profile.get("profile_id") if isinstance(raw_profile, dict) else None)
            )
            if payload.profile_id and profile_id_val and profile_id_val != payload.profile_id:
                raise HTTPException(409, "Decision belongs to a different student profile")

            drafts_map = values.get("drafts_map", {}) or {}
            draft = drafts_map.get(payload.opportunity_id)
            if payload.packet_version is not None and draft is not None:
                current_version = draft.version if hasattr(draft, "version") else draft.get("version", 1)
                if payload.packet_version != current_version:
                    raise HTTPException(409, "Stale packet version. Reload or re-verify before confirming.")

            if not run["lock"].acquire(blocking=False):
                raise HTTPException(409, "A decision is already being processed")

            run["status"] = "resuming"
            if run.get("profile_id"):
                self.tracker.save_run(
                    run_id,
                    run["profile_id"],
                    "resuming",
                    workspace_id=run["workspace_id"],
                )
            if hasattr(self.checkpointer, "aupdate_run_status"):
                await self.checkpointer.aupdate_run_status(run_id, "resuming")
            payload.decided_at = datetime.utcnow()
            approval_data = Approval(
                run_id=payload.run_id,
                opportunity_id=payload.opportunity_id,
                user_decision=payload.user_decision,
                action=payload.action,
                edited_fields=payload.edited_fields,
                decided_at=payload.decided_at,
            ).model_dump()
            return self.stream(run_id, Command(resume=approval_data), lock_acquired=True)

        @self.router.delete("/api/agent/runs/{run_id}")
        async def delete_run(run_id: str, request: Request):
            workspace_id = extract_workspace_id(request)
            run = await self._resolve_run(run_id, workspace_id)
            if run["status"] in {"running", "resuming"}:
                raise HTTPException(409, "Wait for the active operation to finish")
            if hasattr(self.checkpointer, "adelete_run_records"):
                await self.checkpointer.adelete_run_records(run_id)
            elif self.graph.checkpointer is not None:
                await self.graph.checkpointer.adelete_thread(run["thread_id"])
            self.tracker.delete_run(run_id, workspace_id=workspace_id)
            with self._runs_lock:
                self.runs.pop(run_id, None)
            return {"status": "deleted"}

    async def _resolve_run(self, run_id: str, workspace_id: str) -> dict[str, Any]:
        with self._runs_lock:
            run = self.runs.get(run_id)
        if run is not None:
            if run["workspace_id"] != workspace_id:
                raise HTTPException(404, "Run not found")
            return run

        stored = (
            await self.checkpointer.aget_run(run_id)
            if hasattr(self.checkpointer, "aget_run")
            else self.tracker.get_run(run_id, workspace_id=workspace_id)
        )
        if stored is None or stored.get("workspace_id", workspace_id) != workspace_id:
            raise HTTPException(404, "Run not found")

        thread_id = stored.get("thread_id") or f"{workspace_id}:{run_id}"
        config = {"configurable": {"thread_id": thread_id}, "recursion_limit": 40}
        snapshot = await self.graph.aget_state(config)
        if not snapshot or not snapshot.values:
            raise HTTPException(404, "Run checkpoint no longer exists")

        status = stored["status"]
        if snapshot.next and status in {"running", "resuming"}:
            status = "awaiting_approval"

        reconstructed = {
            "config": config,
            "lock": Lock(),
            "status": status,
            "workspace_id": stored.get("workspace_id", workspace_id),
            "profile_id": stored.get("profile_id"),
            "thread_id": thread_id,
        }
        with self._runs_lock:
            self.runs.setdefault(run_id, reconstructed)
            return self.runs[run_id]

    async def purge_workspace(self, workspace_id: str) -> list[str]:
        """Deletes all runs, checkpoints, and scoped FAISS vectors for workspace_id."""
        scopes_to_purge: set[str] = {workspace_id}
        with self._runs_lock:
            for run_id, run in list(self.runs.items()):
                if run.get("workspace_id") == workspace_id:
                    if run.get("status") in {"running", "resuming"}:
                        raise HTTPException(409, "Wait for active workflow operations to finish before deletion")
                    if run.get("profile_id"):
                        scopes_to_purge.add(run["profile_id"])

        stored_profile = self.tracker.get_profile(workspace_id=workspace_id)
        if stored_profile and stored_profile.profile_id:
            scopes_to_purge.add(stored_profile.profile_id)
        for stored_run in self.tracker.list_runs(workspace_id=workspace_id):
            if stored_run.get("profile_id"):
                scopes_to_purge.add(stored_run["profile_id"])
        if hasattr(self.checkpointer, "list_workspace_runs"):
            for ckpt_run in self.checkpointer.list_workspace_runs(workspace_id):
                if ckpt_run.get("profile_id"):
                    scopes_to_purge.add(ckpt_run["profile_id"])

        deleted_runs: list[str] = []
        if hasattr(self.checkpointer, "adelete_workspace"):
            deleted_runs = await self.checkpointer.adelete_workspace(workspace_id)
        elif self.graph.checkpointer is not None:
            for stored in self.tracker.list_runs(workspace_id=workspace_id):
                rid = stored["run_id"]
                await self.graph.checkpointer.adelete_thread(f"{workspace_id}:{rid}")
                self.tracker.delete_run(rid, workspace_id=workspace_id)
                deleted_runs.append(rid)

        with self._runs_lock:
            for run_id, run in list(self.runs.items()):
                if run.get("workspace_id") == workspace_id:
                    if not hasattr(self.checkpointer, "adelete_workspace") and self.graph.checkpointer is not None:
                        await self.graph.checkpointer.adelete_thread(run["thread_id"])
                    self.runs.pop(run_id, None)
                    if run_id not in deleted_runs:
                        deleted_runs.append(run_id)

        for scope in scopes_to_purge:
            self.memory_manager.delete_vector_scope(scope)
        return deleted_runs

    def stream(self, run_id: str, input_state: Any, *, lock_acquired: bool = False):
        run = self.runs[run_id]
        ws_id = run["workspace_id"]
        profile_id = run.get("profile_id")
        timeout_sec = float(os.getenv("REQUEST_TIMEOUT_SECONDS", "30"))

        async def events():
            try:
                async with asyncio.timeout(max(5.0, timeout_sec)):
                    async for update in self.graph.astream(input_state, run["config"], stream_mode="updates"):
                        if "__interrupt__" in update:
                            run["status"] = "awaiting_approval"
                            if profile_id:
                                self.tracker.save_run(run_id, profile_id, "awaiting_approval", workspace_id=ws_id)
                            if hasattr(self.checkpointer, "aupdate_run_status"):
                                await self.checkpointer.aupdate_run_status(run_id, "awaiting_approval")
                            event = {
                                "type": "approval_required",
                                "runId": run_id,
                                "review": update["__interrupt__"][0].value,
                            }
                        else:
                            node, result = next(iter(update.items()))
                            event = {"type": "progress", "runId": run_id, "step": node, **result}
                        yield f"data: {json.dumps(jsonable_encoder(event))}\n\n"
                    if run["status"] != "awaiting_approval":
                        run["status"] = "complete"
                        if profile_id:
                            self.tracker.save_run(run_id, profile_id, "complete", workspace_id=ws_id)
                        if hasattr(self.checkpointer, "aupdate_run_status"):
                            await self.checkpointer.aupdate_run_status(run_id, "complete")
                        yield f'data: {json.dumps({"type": "complete", "runId": run_id})}\n\n'
            except TimeoutError:
                run["status"] = "timed_out"
                if profile_id:
                    self.tracker.save_run(run_id, profile_id, "timed_out", workspace_id=ws_id)
                if hasattr(self.checkpointer, "aupdate_run_status"):
                    await self.checkpointer.aupdate_run_status(run_id, "timed_out")
                yield f'data: {json.dumps({"type": "error", "runId": run_id, "message": "Workflow timed out safely within budget."})}\n\n'
            except asyncio.CancelledError:
                run["status"] = "disconnected"
                if profile_id:
                    self.tracker.save_run(run_id, profile_id, "disconnected", workspace_id=ws_id)
                if hasattr(self.checkpointer, "aupdate_run_status"):
                    await self.checkpointer.aupdate_run_status(run_id, "disconnected")
                raise
            except Exception:
                run["status"] = "failed"
                if profile_id:
                    self.tracker.save_run(run_id, profile_id, "failed", workspace_id=ws_id)
                if hasattr(self.checkpointer, "aupdate_run_status"):
                    await self.checkpointer.aupdate_run_status(run_id, "failed")
                yield f'data: {json.dumps({"type": "error", "runId": run_id, "message": "Workflow failed. Review the input and start another run."})}\n\n'
            finally:
                if lock_acquired:
                    run["lock"].release()

        return StreamingResponse(
            events(),
            media_type="text/event-stream",
            headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
        )
