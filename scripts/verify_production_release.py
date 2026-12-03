"""Explicit live acceptance with disposable synthetic workspaces, never job submission.

Requires the operator's approved release configuration. Provider calls, Neon SQL,
Vercel services and the worker are real. Only workspace IDs created here may be
deleted. No credentials, session cookies or provider response bodies are logged.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from io import BytesIO
from pathlib import Path
from uuid import uuid4

import httpx
from docx import Document
from dotenv import dotenv_values

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from tools.persistence import NeonPostgresBackend


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--origin", default="https://interniq-sigma.vercel.app")
    parser.add_argument("--config", type=Path, default=ROOT / ".local-runtime/production-release.env")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--resume-mode", choices=["hosted", "document-text"], default="hosted",
                        help="Keep hosted extraction strict by default; separately test the normal text-parser website path")
    parser.add_argument("--restart-worker", action="store_true", help="Restart the actual production daemon after durable human-review checkpoint")
    args = parser.parse_args()
    if args.origin != "https://interniq-sigma.vercel.app":
        raise SystemExit("This acceptance is scoped to the approved InternIQ production origin")
    settings = dotenv_values(args.config)
    database = NeonPostgresBackend(settings["INTERNIQ_DATABASE_URL"])
    receipt = {"observed_at": datetime.now(UTC).isoformat(), "status": "failed",
               "scope": "Actual production Vercel website, container API, daemon, Gemini and Neon; synthetic applicants and manually supplied test opportunities; no application submission",
               "checks": [], "cleanup": []}
    clients = []
    receipt["resume_mode"] = args.resume_mode
    # Recovery identifiers stay in ignored local storage, never public receipts.
    owned_scope_file = ROOT / ".local-runtime" / ("acceptance-owned-" + uuid4().hex + ".json")
    owned_scopes = []
    stage = "health"
    last_status = None

    def check(condition, label):
        if not condition:
            raise AssertionError(label)
        receipt["checks"].append(label)
        print("passed:", label, flush=True)

    def request(client, method, path, **kwargs):
        nonlocal last_status
        response = client.request(method, path, **kwargs)
        last_status = response.status_code
        return response

    def open_workspace():
        client = httpx.Client(base_url=args.origin, headers={"Origin": args.origin},
                              trust_env=False, follow_redirects=False, timeout=160)
        response = request(client, "POST", "/api/workspace")
        if response.status_code != 200 or not client.cookies:
            raise AssertionError("workspace_creation_failed")
        token = next(iter(client.cookies.values()))
        owner = sha256(token.encode()).hexdigest()
        clients.append((client, owner))
        owned_scopes.append({"owner": owner, "created_at": datetime.now(UTC).isoformat()})
        owned_scope_file.parent.mkdir(parents=True, exist_ok=True)
        owned_scope_file.write_text(json.dumps(owned_scopes))
        owned_scope_file.chmod(0o600)
        return client, owner, response

    def stream_events(response):
        if response.status_code != 200:
            raise AssertionError("workflow_http_failure")
        return [json.loads(line[5:].strip()) for line in response.text.splitlines() if line.startswith("data:")]

    try:
        with httpx.Client(base_url=args.origin, trust_env=False, timeout=60) as public:
            response = request(public, "GET", "/api/health")
            health = response.json()
            check(response.status_code == 200 and health.get("ready") is True
                  and health["backend"]["worker_alive"] is True
                  and health["backend"]["checkpointer"] == "postgres_durable"
                  and health["backend"]["shared_cache_backend"] == "postgres", "production_strict_readiness_observes_Neon_checkpoints_and_daemon")
            check(request(public, "GET", "/api/internal/retention").status_code == 401,
                  "unauthenticated_retention_rejected")
        stage = "workspace"
        client, owner, opened = open_workspace()
        flags = opened.headers.get("set-cookie", "").lower()
        check("httponly" in flags and "secure" in flags and "samesite" in flags,
              "private_session_cookie_security_attributes")
        count = database.fetchone("SELECT COUNT(*) AS count FROM interniq_workspaces WHERE session_hash=?", (owner,))
        check(int(count["count"]) == 1, "production_session_persisted_in_real_Neon")
        stage = "consented_extraction"
        document = Document()
        for text in ["Synthetic Acceptance Student", "synthetic@example.invalid", "B.Tech Computer Science", "Institution: Synthetic University", "Graduation: 2027", "CGPA: 8.3/10", "Skills: Python, SQL"]:
            document.add_paragraph(text)
        data = BytesIO(); document.save(data)
        response = request(client, "POST", "/api/profile/upload", files={"file": ("synthetic-acceptance.docx", data.getvalue(), "application/vnd.openxmlformats-officedocument.wordprocessingml.document")}, data={"hosted_processing_consent": str(args.resume_mode == "hosted").lower()})
        extracted = response.json()
        metadata = extracted.get("extractionMetadata", {})
        receipt["extraction"] = {key: metadata[key] for key in
            ("backend", "provider", "actual_model", "fallback", "reason", "prompt_version") if key in metadata}
        expected_extractor = "hosted_structured_extraction" if args.resume_mode == "hosted" else "document_text_rules"
        check(response.status_code == 200 and extracted.get("profileConfirmed") is False
              and metadata.get("backend") == expected_extractor,
              "actual_Gemini_DOCX_extraction_requires_user_confirmation" if args.resume_mode == "hosted"
              else "normal_document_text_DOCX_extraction_requires_user_confirmation")
        profile = {**extracted, "name": "Synthetic Acceptance Student", "email": "synthetic@example.invalid",
                   "degree": "B.Tech Computer Science", "branch": "Computer Science", "graduationYear": 2027,
                   "institution": "Synthetic University", "skills": ["Python", "SQL"], "projects": [], "gpa": 8.3, "gpaScale": 10,
                   "rolesPreference": ["Python Intern"], "locationsPreference": ["Remote"], "workModesPreference": ["remote"],
                   "resumeParsed": True, "profileConfirmed": True, "factsConfirmed": True, "maxPackets": 1,
                   "naturalLanguageGoal": "Synthetic acceptance: use only the supplied manual CSV opportunities for Python Intern; do not expand to live employer feeds in this run."}
        prefix = "release-fixture-" + uuid4().hex[:10]
        deadline = (datetime.now(UTC).date() + timedelta(days=14)).isoformat()
        sources = [{"id": f"{prefix}-{n}", "company": "Synthetic Acceptance Employer", "role": "Python Intern", "location": "Remote",
                    "description": f"Synthetic engineering test opportunity {n}, not a live vacancy. Build Python and SQL tools.",
                    "requiredSkills": ["Python", "SQL"], "eligibleYears": [2027], "branches": ["Computer Science"],
                    "deadlineDate": deadline, "minGpa": 7, "gpaScale": 10, "stipend": 8000, "workMode": "remote", "source": "csv",
                    "url": f"https://example.com/{prefix}/{n}"} for n in range(5)]
        stage = "save_confirmed_workspace"
        snapshot = {"profile": profile, "sources": sources, "packets": {}, "trackerItems": [], "opportunities": [],
                    "selectedOpportunity": {"id": sources[0]["id"], "company": sources[0]["company"], "role": sources[0]["role"],
                        "location": "Remote", "matchScore": 0, "eligible": "UNKNOWN", "eligibilityReasons": [], "scamSignal": False,
                        "breakdown": {"technical": None, "experience": None, "location": None}, "missingSkills": [],
                        "deadline": deadline, "applyUrl": sources[0]["url"], "portalVerified": False}}
        current = request(client, "GET", "/api/workspace").json()
        saved = request(client, "PUT", "/api/workspace", json={"revision": current["revision"], "snapshot": snapshot})
        check(saved.status_code == 200, "confirmed_synthetic_profile_and_sources_saved")
        stage = "durable_generation"
        events = stream_events(request(client, "POST", "/api/agent/run", json={"profile": profile, "sources": sources}))
        if not any(event.get("status") == "awaiting_approval" and event.get("packets") for event in events):
            debug = ROOT / ".local-runtime/production-acceptance-events.json"
            debug.write_text(json.dumps(events, indent=2) + "\n")
            debug.chmod(0o600)
        review = next((event for event in reversed(events) if event.get("status") == "awaiting_approval" and event.get("packets")), None)
        check(review is not None and not any(event.get("error") for event in events), "real_hosted_LangGraph_worker_reaches_human_review")
        run_id = review["runId"]; opportunity_id, packet = next(iter(review["packets"].items()))
        metadata = packet.get("generationMetadata", {})
        check(metadata.get("backend") == "model" and metadata.get("provider") == "gemini" and metadata.get("fallback") is False,
              "real_Gemini_packet_without_deterministic_fallback")
        receipt["generation"] = {key: metadata.get(key) for key in ["backend", "provider", "model", "actual_model", "fallback", "fallback_model", "fallback_reason", "prompt_version"]}
        stage = "ranking_feedback"
        current = request(client, "GET", "/api/workspace").json()
        linked = request(client, "PUT", "/api/workspace", json={"revision": current["revision"],
            "snapshot": {**current["snapshot"], "activeRunId": run_id}})
        check(linked.status_code == 200, "owned_discovery_run_link_saved_before_feedback")
        feedback = {"opportunityId": opportunity_id, "label": "good_match",
                    "reason": "Synthetic acceptance: skills match the fixture", "confirmed": True}
        check(request(client, "POST", "/api/feedback", json={**feedback, "confirmed": False}).status_code == 422,
              "feedback_requires_explicit_submission")
        response = request(client, "POST", "/api/feedback", json=feedback)
        restored_feedback = request(client, "GET", "/api/feedback", params={"opportunityId": opportunity_id})
        check(response.status_code == restored_feedback.status_code == 200 and response.json() == restored_feedback.json(),
              "workspace_feedback_is_persisted_and_reloaded")
        exported = request(client, "GET", "/api/backend/export")
        check(exported.status_code == 200 and len((exported.json().get("records") or {}).get("feedback", [])) == 1,
              "workspace_export_includes_ranking_feedback")
        if args.restart_worker:
            stage = "worker_restart"
            command = ["vercel", "daemons", "instances", "list", "workflow-worker", "--json", "--scope", "faizans-projects-786"]
            before = json.loads(subprocess.run(command, capture_output=True, text=True, check=True).stdout)["instances"]
            check(len(before) == 1 and before[0]["alive"], "single_production_daemon_observed_before_restart")
            old_id = before[0]["id"]
            subprocess.run(["vercel", "daemons", "instances", "restart", old_id, "--json", "--scope", "faizans-projects-786"], capture_output=True, text=True, check=True)
            recovered = False
            for _ in range(36):
                time.sleep(5)
                with httpx.Client(base_url=args.origin, trust_env=False, timeout=40) as probe:
                    status = probe.get("/api/health")
                    healthy = status.status_code == 200 and status.json().get("ready") is True
                current = json.loads(subprocess.run(command, capture_output=True, text=True, check=True).stdout)["instances"]
                if healthy and len(current) == 1 and current[0]["alive"] and current[0]["id"] != old_id:
                    recovered = True
                    receipt["worker_restart"] = {"old_instance": old_id, "new_instance": current[0]["id"], "image": current[0]["image"], "scope": "SIGTERM and replacement after durable human-review checkpoint; not an in-flight node crash"}
                    break
            check(recovered, "replacement_daemon_recovers_strict_readiness_after_real_SIGTERM")
        stage = "edited_claim_audit"

        def edit(text):
            response = request(client, "POST", f"/api/agent/runs/{run_id}/edit", json={"opportunityId": opportunity_id, "tailoredBullets": packet["tailoredBullets"], "coverLetter": text})
            if response.status_code != 200:
                raise AssertionError("packet_edit_failed")
            return response.json()

        def approve(version):
            return request(client, "POST", f"/api/agent/runs/{run_id}/resume", json={"opportunityId": opportunity_id, "packetVersion": version, "userDecision": "approve", "action": "save_draft"})

        bad = edit(packet["coverLetter"] + "\nI won a Nobel Prize in Physics.")
        check(bad.get("profileFactsVerified") is False and approve(bad["version"]).status_code == 409,
              "unsupported_edited_claim_blocks_production_approval")
        row = database.fetchone("SELECT COUNT(*) AS count FROM tracker_events WHERE workspace_id=?", (owner[:32],))
        check(int(row["count"]) == 0, "no_tracker_write_before_valid_human_approval")
        restored = edit(packet["coverLetter"])
        check(restored.get("profileFactsVerified") is True, "supported_packet_reaudited_after_edit")
        result = approve(restored["version"])
        check(result.status_code == 200, "explicit_human_approval_completes_hosted_workflow")
        core = database.fetchone("SELECT COUNT(*) AS count FROM tracker_events WHERE workspace_id=?", (owner[:32],))
        front = database.fetchone("SELECT COUNT(*) AS count FROM interniq_tracker_records WHERE session_hash=?", (owner,))
        check(int(core["count"]) == int(front["count"]) == 1 and approve(restored["version"]).status_code == 409,
              "approval_records_once_in_both_real_Neon_stores_and_replay_is_rejected")
        stage = "isolation"
        other, _other_owner, _ = open_workspace()
        current = request(other, "GET", "/api/workspace").json()
        response = request(other, "PUT", "/api/workspace", json={"revision": current["revision"], "snapshot": {**snapshot, "sources": []}})
        check(response.status_code == 200 and request(other, "GET", f"/api/agent/runs/{run_id}").status_code in {403,404},
              "separate_private_workspace_cannot_read_another_run")
        check(request(other, "GET", "/api/feedback", params={"opportunityId": opportunity_id}).status_code == 404,
              "separate_private_workspace_cannot_read_ranking_feedback")
        stage = "preparation"
        response = request(client, "POST", "/api/preparation/create", json={"opportunityId": opportunity_id, "consent": True, "requestKey": "acceptance_" + uuid4().hex})
        prep = response.json()
        questions = (prep.get("plan") or {}).get("questions", [])
        check(response.status_code == 200 and len(questions) == 3, "actual_hosted_preparation_generates_three_questions")
        response = request(client, "POST", "/api/preparation/answer", json={"opportunityId": opportunity_id, "consent": True, "sessionId": prep["session_id"], "questionId": questions[0]["question_id"], "answer": "I validate inputs, write unit tests, check SQL query results and use bounded retries for transient failures."})
        check(response.status_code == 200, "actual_hosted_preparation_assessment_returns_checked_excerpts")
        stage = "retention"
        response = request(client, "GET", "/api/internal/retention", headers={"Authorization": "Bearer " + settings["CRON_SECRET"]})
        result = response.json()
        check(response.status_code == 200 and result.get("failed") == 0, "authenticated_hosted_retention_pass_completes")
        receipt["status"] = "passed"
    except Exception as exc:  # noqa: BLE001 - classified receipt must never expose provider bodies or cookies
        receipt.update(stage=stage, http_status=last_status, failure=str(exc) if isinstance(exc, AssertionError) else type(exc).__name__)
        print("failed stage:", stage, "status:", last_status, flush=True)
    finally:
        for client, owner in clients:
            cleanup_started = time.monotonic()
            cleanup_status = None
            try:
                response = request(client, "DELETE", "/api/workspace")
                cleanup_status = response.status_code
                count = database.fetchone("SELECT COUNT(*) AS count FROM interniq_workspaces WHERE session_hash=?", (owner,))
                feedback_count = database.fetchone("SELECT COUNT(*) AS count FROM feedback WHERE workspace_id=?", (owner[:32],))
                gone = response.status_code == 200 and int(count["count"]) == 0 and int(feedback_count["count"]) == 0
                receipt["cleanup"].append({"deleted": gone, "http_status": cleanup_status,
                    "elapsed_seconds": round(time.monotonic() - cleanup_started, 3)})
                if not gone:
                    receipt["status"] = "failed_cleanup"
            except Exception as exc:  # noqa: BLE001 - no private parameters or response bodies
                receipt["cleanup"].append({"deleted": False, "http_status": cleanup_status,
                    "failure_kind": type(exc).__name__,
                    "elapsed_seconds": round(time.monotonic() - cleanup_started, 3)})
                receipt["status"] = "failed_cleanup"
            finally:
                client.close()
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(receipt, indent=2) + "\n")
    print(json.dumps({"status": receipt["status"], "checks": len(receipt["checks"]), "cleanup": receipt["cleanup"]}))
    return 0 if receipt["status"] == "passed" else 1


if __name__ == "__main__":
    raise SystemExit(main())
