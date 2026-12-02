"""Reproducible P05 verification script exercising role-specific ATS packet lifecycle."""

from __future__ import annotations

import json
import sys
import tempfile
from datetime import UTC, datetime, timedelta
from pathlib import Path

from fastapi import FastAPI
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.workflows import WorkflowService
from tools.tracker import ApplicationTracker


def main() -> int:
    deadline = (datetime.now(UTC).date() + timedelta(days=15)).isoformat()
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
        "description": "Build FastAPI and SQL services.",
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
    pref = {
        "profile_id": "p_matrix",
        "target_roles": ["Machine Learning Intern", "Backend API Intern"],
    }

    with tempfile.TemporaryDirectory(prefix="interniq_p05_") as tmp:
        tracker = ApplicationTracker(str(Path(tmp) / "p05.db"))
        service = WorkflowService(tracker)
        app = FastAPI()
        app.include_router(service.router)
        try:
            with TestClient(app) as client:
                run_res = client.post(
                    "/api/agent/run",
                    headers={"X-InternIQ-Workspace": "ws_p05"},
                    json={
                        "profile": profile,
                        "preference": pref,
                        "listings": [ml_listing, be_listing],
                        "max_packets": 2,
                    },
                )
                events = [
                    json.loads(line[6:])
                    for line in run_res.text.splitlines()
                    if line.startswith("data: ")
                ]
                review = events[-1]
                run_id = review["runId"]
                packets = review["review"]["packets"]

                bad_edit = client.post(
                    f"/api/agent/runs/{run_id}/edit",
                    headers={"X-InternIQ-Workspace": "ws_p05"},
                    json={
                        "opportunity_id": "gh_ml_1",
                        "tailored_bullets": ["Led 42 production deployments across 99 regions."],
                        "cover_letter": packets["gh_ml_1"]["cover_letter"],
                        "profile_id": "p_matrix",
                    },
                ).json()

                stale_status = client.post(
                    f"/api/agent/runs/{run_id}/resume",
                    headers={"X-InternIQ-Workspace": "ws_p05"},
                    json={
                        "run_id": run_id,
                        "opportunity_id": "gh_ml_1",
                        "user_decision": "approve",
                        "action": "save_draft",
                        "packet_version": 1,
                        "profile_id": "p_matrix",
                    },
                ).status_code

                client.post(
                    f"/api/agent/runs/{run_id}/resume",
                    headers={"X-InternIQ-Workspace": "ws_p05"},
                    json={
                        "run_id": run_id,
                        "opportunity_id": "gh_ml_1",
                        "user_decision": "reject",
                        "action": "save_draft",
                        "packet_version": 2,
                        "profile_id": "p_matrix",
                    },
                )
                events_after_reject = len(tracker.get_events(workspace_id="ws_p05"))

                prep_res = client.post(
                    "/api/agent/run",
                    headers={"X-InternIQ-Workspace": "ws_p05"},
                    json={
                        "operation": "prepare_packet",
                        "profile": profile,
                        "preference": {"profile_id": "p_matrix"},
                        "listings": [be_listing],
                        "max_packets": 1,
                    },
                )
                prep_id = [
                    json.loads(line[6:])
                    for line in prep_res.text.splitlines()
                    if line.startswith("data: ")
                ][-1]["runId"]

                good_edit = client.post(
                    f"/api/agent/runs/{prep_id}/edit",
                    headers={"X-InternIQ-Workspace": "ws_p05"},
                    json={
                        "opportunity_id": "lv_be_1",
                        "tailored_bullets": ["My skills include Python, SQL."],
                        "cover_letter": "Dear Hiring Team at BetaCloud,\n\nMy skills include Python, SQL.\n\nSincerely,\nSamriddhi Raj",
                        "profile_id": "p_matrix",
                    },
                ).json()

                client.post(
                    f"/api/agent/runs/{prep_id}/resume",
                    headers={"X-InternIQ-Workspace": "ws_p05"},
                    json={
                        "run_id": prep_id,
                        "opportunity_id": "lv_be_1",
                        "user_decision": "approve",
                        "action": "update_tracker",
                        "packet_version": 2,
                        "profile_id": "p_matrix",
                    },
                )
                events_after_approve = tracker.get_events(workspace_id="ws_p05")

                report = {
                    "role_specific_packets_generated": sorted(packets.keys()),
                    "distinct_cover_letters": packets["gh_ml_1"]["cover_letter"] != packets["lv_be_1"]["cover_letter"],
                    "ungrounded_edit_version": bad_edit["version"],
                    "ungrounded_edit_verified": bad_edit["profileFactsVerified"],
                    "stale_version_status": stale_status,
                    "events_after_reject": events_after_reject,
                    "repaired_edit_verified": good_edit["profileFactsVerified"],
                    "events_after_approve": len(events_after_approve),
                    "final_event_type": events_after_approve[0]["event_type"],
                }
                out_path = ROOT / "docs" / "production-agent" / "evidence" / "application-lifecycle-matrix.json"
                out_path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
                print(json.dumps(report, indent=2))
                return 0
        finally:
            if hasattr(service.checkpointer, "close"):
                service.checkpointer.close()


if __name__ == "__main__":
    raise SystemExit(main())
