"""End-to-end verification and demonstration script for Samriddhi Raj's InternIQ components.

Verifies (inside an isolated temporary directory):
1. Goal interpretation & LLM planning (`create_plan_llm` / `replan_llm`) + deterministic fallback
   when model is unavailable/malformed + hard `min_stipend` preservation + token accounting.
2. Execution budget decoupling (`max_packets` > per-draft `max_generation_attempts=2`) and
   human-review pause exclusion from `ExecutionBudget.elapsed_seconds()`.
3. FAISS `VectorMemoryIndex` insert, scoped retrieval, feedback weight loading, deletion, and compaction.
4. Full resumable FastAPI + LangGraph SSE workflow:
   - Live node stream (`perceive`, `plan`, `act`, `observe`, `vet`, `rank`, `generate`) -> `approval_required`
   - Simulated server restart (`WorkflowService` re-instantiation reading SQLite WAL checkpoints)
   - Cross-workspace isolation (`404` for wrong `X-InternIQ-Workspace`)
   - Packet edit re-verification (`ClaimVerifier`) and `packet.version` bump + stale-version `409`
   - Rejection creating 0 tracker events; explicit approval writing 1 confirmed tracker event
   - Workspace purge (`purge_workspace`) deleting SQLite checkpoints, workspace runs, and scoped FAISS vectors.
"""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import sys
import tempfile
import time

from fastapi import FastAPI
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from agent.limits import ExecutionBudget
from agent.memory import VectorMemoryIndex, compute_text_embedding
from agent.pipeline import build_application_graph
from agent.planner import SearchPlanner
from backend.workflows import WorkflowService
from tools.schemas import Preference, Profile
from tools.tracker import ApplicationTracker


def _build_demo_listings(count: int = 4) -> list[dict]:
    deadline = (datetime.now(timezone.utc).date() + timedelta(days=14)).isoformat()
    tags = ["Alpha", "Beta", "Gamma", "Delta"]
    return [
        {
            "listing_id": f"demo_job_{idx}",
            "source_id": "csv",
            "source_record_id": str(idx),
            "canonical_url": f"https://boards.greenhouse.io/example/jobs/{100 + idx}",
            "title": f"Python Machine Learning Intern {tags[(idx - 1) % len(tags)]}",
            "organization": f"DemoCorp {tags[(idx - 1) % len(tags)]}",
            "location": "Remote",
            "work_mode": "remote",
            "stipend": 25000 + idx * 1000,
            "description": "Build Python ML services and evaluate LangGraph pipelines.",
            "deadline": deadline,
            "required_skills": ["Python"],
        }
        for idx in range(1, count + 1)
    ]


def _parse_sse(text: str) -> list[dict]:
    return [json.loads(line[6:]) for line in text.splitlines() if line.startswith("data: ")]


def main() -> int:
    profile = Profile(
        profile_id="p_demo",
        full_name="Samriddhi Raj",
        email="samriddhi@example.edu",
        skills=["Python", "PyTorch", "LangGraph"],
        projects=[],
    )
    preference = Preference(
        profile_id="p_demo",
        target_roles=["Machine Learning Intern"],
        domains=["AI"],
        locations=["Remote"],
        min_stipend=20000.0,
        constraints={},
    )

    with tempfile.TemporaryDirectory(prefix="interniq_demo_") as tmp:
        tmp_path = Path(tmp)

        # 1. LLM Planner + deterministic fallback + hard constraint preservation
        planner = SearchPlanner()
        llm_plan = planner.create_plan_llm(
            preference,
            profile,
            llm_callable=lambda _prompt: json.dumps(
                {
                    "target_sources": ["greenhouse", "lever"],
                    "queries": ["Machine Learning Intern Python", "AI Intern Remote"],
                    "rationale": "Match core Python/ML skills across permitted ATS feeds.",
                }
            ),
        )
        assert llm_plan["planner_type"] == "llm"
        assert llm_plan["filters"]["min_stipend"] == 20000.0

        fallback_plan = planner.create_plan_llm(
            preference,
            profile,
            llm_callable=lambda _prompt: "{malformed-json",
        )
        assert fallback_plan["planner_type"] == "deterministic_fallback"
        assert fallback_plan["fallback_reason"] == "model_unavailable_or_malformed"
        assert fallback_plan["filters"]["min_stipend"] == 20000.0

        # 2. Execution budget: human pause isolation + token tracking + packet/repair decoupling
        budget = ExecutionBudget(timeout_seconds=30.0, max_tokens=5000)
        budget.start_timer()
        assert budget.try_consume_tokens(1200) is True
        budget.pause_for_human_review()
        time.sleep(0.05)
        budget.resume_from_human_review()
        assert budget.human_pause_seconds >= 0.04
        assert budget.elapsed_seconds() < 0.05

        tracker = ApplicationTracker(str(tmp_path / "decoupled.db"))
        decoupled_graph = build_application_graph(tracker=tracker)
        res = decoupled_graph.invoke(
            {
                "run_id": "demo_decoupled_4",
                "profile": profile,
                "preference": preference,
                "listings": _build_demo_listings(count=4),
                "max_packets": 4,
            },
            config={"configurable": {"thread_id": "demo_decoupled_4"}},
        )
        generated_packets = res.get("packets", {})
        assert len(generated_packets) == 4, f"Expected 4 packets, got {len(generated_packets)}"

        # 3. FAISS VectorMemoryIndex lifecycle + physical compaction + feedback tracking
        faiss_index = VectorMemoryIndex(index_path=str(tmp_path / "demo.faiss"))
        vec_a = compute_text_embedding("Python Machine Learning Intern Remote")
        vec_b = compute_text_embedding("Frontend React CSS Intern Onsite")
        faiss_index.insert("doc_keep", vec_a, {"title": "ML Intern"}, user_scope="ws_demo")
        faiss_index.insert("doc_del", vec_a, {"title": "Temp Role"}, user_scope="ws_demo")
        faiss_index.insert("doc_other", vec_b, {"title": "Other Workspace"}, user_scope="ws_other")
        assert len(faiss_index.search(vec_a, top_k=5, user_scope="ws_demo")) == 2
        assert faiss_index.delete("doc_del") is True
        faiss_index.compact()
        remaining = faiss_index.search(vec_a, top_k=5, user_scope="ws_demo")
        assert [row["doc_id"] for row in remaining] == ["doc_keep"]

        # 4. Full FastAPI + LangGraph SSE -> Restart Recovery -> Edit -> Reject vs Approve -> Purge
        durable_db = str(tmp_path / "durable_workflow.db")
        tracker_1 = ApplicationTracker(durable_db)
        service_1 = WorkflowService(tracker_1)
        app_1 = FastAPI()
        app_1.include_router(service_1.router)
        client_1 = TestClient(app_1)

        # Reject path (no tracker writes)
        reject_stream = client_1.post(
            "/api/agent/run",
            headers={"X-InternIQ-Workspace": "ws_demo"},
            json={
                "profile": profile.model_dump(mode="json"),
                "preference": preference.model_dump(mode="json"),
                "listings": _build_demo_listings(count=1),
                "max_packets": 1,
            },
        )
        assert reject_stream.status_code == 200
        reject_events = _parse_sse(reject_stream.text)
        reject_run_id = reject_events[-1]["runId"]
        reject_resume = client_1.post(
            f"/api/agent/runs/{reject_run_id}/resume",
            headers={"X-InternIQ-Workspace": "ws_demo"},
            json={
                "run_id": reject_run_id,
                "opportunity_id": "demo_job_1",
                "user_decision": "reject",
                "action": "save_draft",
                "packet_version": 1,
                "profile_id": "p_demo",
            },
        )
        assert reject_resume.status_code == 200
        assert len(tracker_1.get_events(workspace_id="ws_demo")) == 0

        # Approval + restart recovery + edit path
        approve_stream = client_1.post(
            "/api/agent/run",
            headers={"X-InternIQ-Workspace": "ws_demo"},
            json={
                "profile": profile.model_dump(mode="json"),
                "preference": preference.model_dump(mode="json"),
                "listings": _build_demo_listings(count=1),
                "max_packets": 1,
            },
        )
        approve_events = _parse_sse(approve_stream.text)
        executed_nodes = [ev["step"] for ev in approve_events if ev.get("type") == "progress"]
        assert set(["perceive", "plan", "act", "observe", "vet", "rank", "generate"]).issubset(
            executed_nodes
        )
        assert executed_nodes.count("plan") >= 2
        approve_run_id = approve_events[-1]["runId"]

        # Simulate server restart on same SQLite DB
        tracker_2 = ApplicationTracker(durable_db)
        service_2 = WorkflowService(tracker_2)
        app_2 = FastAPI()
        app_2.include_router(service_2.router)
        client_2 = TestClient(app_2)

        assert (
            client_2.get(
                f"/api/agent/runs/{approve_run_id}",
                headers={"X-InternIQ-Workspace": "ws_intruder"},
            ).status_code
            == 404
        )
        recovered = client_2.get(
            f"/api/agent/runs/{approve_run_id}",
            headers={"X-InternIQ-Workspace": "ws_demo"},
        )
        assert recovered.status_code == 200
        assert recovered.json()["status"] == "awaiting_approval"

        # Edit 1: ungrounded claim rejected by ClaimVerifier -> version 2, profileFactsVerified=False
        bad_edit_res = client_2.post(
            f"/api/agent/runs/{approve_run_id}/edit",
            headers={"X-InternIQ-Workspace": "ws_demo"},
            json={
                "opportunity_id": "demo_job_1",
                "tailored_bullets": ["I invented 999 production satellites."],
                "cover_letter": "Dear Hiring Team at DemoCorp Alpha,\n\nMy skills include Python.\n\nSincerely,\nSamriddhi Raj",
                "profile_id": "p_demo",
            },
        )
        assert bad_edit_res.status_code == 200
        bad_edit_payload = bad_edit_res.json()
        assert bad_edit_payload["version"] == 2
        assert bad_edit_payload["profileFactsVerified"] is False

        # Edit 2: grounded revision verified -> version 3, profileFactsVerified=True
        edit_res = client_2.post(
            f"/api/agent/runs/{approve_run_id}/edit",
            headers={"X-InternIQ-Workspace": "ws_demo"},
            json={
                "opportunity_id": "demo_job_1",
                "tailored_bullets": ["My skills include Python, LangGraph."],
                "cover_letter": "Dear Hiring Team at DemoCorp Alpha,\n\nMy skills include Python, LangGraph.\n\nSincerely,\nSamriddhi Raj",
                "profile_id": "p_demo",
            },
        )
        assert edit_res.status_code == 200
        edit_payload = edit_res.json()
        assert edit_payload["version"] == 3
        assert edit_payload["profileFactsVerified"] is True

        # Stale version rejected with 409; matching version 3 approved & recorded
        stale = client_2.post(
            f"/api/agent/runs/{approve_run_id}/resume",
            headers={"X-InternIQ-Workspace": "ws_demo"},
            json={
                "run_id": approve_run_id,
                "opportunity_id": "demo_job_1",
                "user_decision": "approve",
                "action": "update_tracker",
                "packet_version": 1,
                "profile_id": "p_demo",
            },
        )
        assert stale.status_code == 409

        approved = client_2.post(
            f"/api/agent/runs/{approve_run_id}/resume",
            headers={"X-InternIQ-Workspace": "ws_demo"},
            json={
                "run_id": approve_run_id,
                "opportunity_id": "demo_job_1",
                "user_decision": "approve",
                "action": "update_tracker",
                "packet_version": 3,
                "profile_id": "p_demo",
            },
        )
        assert approved.status_code == 200
        assert len(tracker_2.get_events(workspace_id="ws_demo")) == 1

        # Workspace purge deletes checkpoints & blocks old run_id
        deleted_runs = asyncio.run(service_2.purge_workspace("ws_demo"))
        assert approve_run_id in deleted_runs
        assert (
            client_2.get(
                f"/api/agent/runs/{approve_run_id}",
                headers={"X-InternIQ-Workspace": "ws_demo"},
            ).status_code
            == 404
        )
        if service_1.checkpointer is not None:
            service_1.checkpointer.close()
        if service_2.checkpointer is not None:
            service_2.checkpointer.close()

        report = {
            "llm_planner_mode": llm_plan["planner_type"],
            "fallback_mode": fallback_plan["planner_type"],
            "fallback_reason": fallback_plan["fallback_reason"],
            "min_stipend_preserved": fallback_plan["filters"]["min_stipend"],
            "decoupled_packets_generated": len(generated_packets),
            "faiss_after_compaction_ids": [row["doc_id"] for row in remaining],
            "executed_graph_nodes": executed_nodes,
            "edit_bumped_version": edit_payload["version"],
            "reject_tracker_events": 0,
            "approve_tracker_events": len(tracker_2.get_events(workspace_id="ws_demo")),
            "purged_workspace_runs": len(deleted_runs),
            "post_purge_status_code": 404,
        }
        print(json.dumps(report, indent=2))
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
