"""Actual local API/worker restart and HTTP-disconnect protocol on disposable SQLite.

Explicit development/offline generation and synthetic listings, never live-job or
hosted-LLM acceptance evidence. No external database or model credentials are used.
"""

from __future__ import annotations

import argparse
import json
import os
import secrets
import signal
import socket
import subprocess
import sys
import tempfile
import sqlite3
import time
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import httpx


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--output", default="docs/production-agent/evidence/durable-local-http.json"
    )
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    if str(root) not in sys.path:
        sys.path.insert(0, str(root))
    scratch = Path(tempfile.mkdtemp(prefix="interniq-durable-"))
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        port = listener.getsockname()[1]
    key = secrets.token_urlsafe(32)
    env = os.environ.copy()
    for name in [
        "AI_GATEWAY_API_KEY",
        "VERCEL_OIDC_TOKEN",
        "OPENAI_API_KEY",
        "LLM_API_KEY",
        "LLM_MODEL",
        "VERCEL_ENV",
        "INTERNIQ_RUNTIME_MODE",
        "ADZUNA_APP_ID", "ADZUNA_APP_KEY", "REMOTIVE_ENABLED", "REMOTIVE_TERMS_ACKNOWLEDGED",
        "CRON_SECRET", "INTERNIQ_FRONTEND_ORIGIN",
    ]:
        env.pop(name, None)
    env.update(
        ENV="development",
        LLM_PROVIDER="deterministic",
        INTERNIQ_INLINE_WORKER="0",
        DATABASE_URL="",
        INTERNIQ_DATABASE_URL="",
        SQLITE_DB_PATH=str(scratch / "workflow.sqlite3"),
        INTERNIQ_SOURCE_CACHE_DB=str(scratch / "source_cache.sqlite3"),
        INTERNIQ_BACKEND_API_KEY=key,
        OMP_NUM_THREADS="1",
        REQUEST_TIMEOUT_SECONDS="120",
        INTERNIQ_GREENHOUSE_BOARDS="",
        INTERNIQ_LEVER_SITES="",
    )
    api = None
    worker = None
    logs = []
    checks = []

    def spawn(module, extra=()):
        log = (scratch / (module + str(len(logs)) + ".log")).open("w")
        logs.append(log)
        return subprocess.Popen(
            [sys.executable, "-m", module, *extra],
            cwd=root,
            env=env,
            stdout=log,
            stderr=subprocess.STDOUT,
        )

    def stop(process):
        if process and process.poll() is None:
            process.send_signal(signal.SIGINT)
            try:
                process.wait(timeout=10)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=5)

    base = f"http://127.0.0.1:{port}"
    headers = {
        "X-InternIQ-Service-Key": key,
        "X-InternIQ-Workspace": "synthetic-durable-owner",
        "X-InternIQ-Workspace-Expires-At": str(int(time.time()) + 3600),
    }

    def wait_for(predicate, seconds=60):
        deadline = time.monotonic() + seconds
        while time.monotonic() < deadline:
            try:
                value = predicate()
                if value:
                    return value
            except (httpx.HTTPError, KeyError):
                pass
            time.sleep(0.15)
        raise RuntimeError(
            "Local protocol condition timed out; inspect only the created test logs: "
            + str(scratch)
        )

    def start_api():
        process = spawn(
            "uvicorn", ("backend.main:app", "--host", "127.0.0.1", "--port", str(port))
        )
        wait_for(lambda: httpx.get(base + "/api/health", timeout=2).status_code == 200)
        return process

    try:
        api = start_api()
        with httpx.Client(base_url=base, headers=headers, timeout=15) as client:
            unauthorized = client.get("/api/tracker/events", headers={
                "X-InternIQ-Service-Key": "synthetic-wrong-key", "X-InternIQ-Workspace": "synthetic-unauthorized",
                "X-InternIQ-Workspace-Expires-At": "1",
            })
            assert unauthorized.status_code == 401
            assert client.get("/api/tracker/events").status_code == 200
            later = str(int(headers["X-InternIQ-Workspace-Expires-At"]) + 3600)
            assert client.get("/api/tracker/events", headers={**headers, "X-InternIQ-Workspace-Expires-At": later}).status_code == 200
            with sqlite3.connect(scratch / "workflow.sqlite3") as conn:
                assert conn.execute("SELECT count(*) FROM workspace_lifecycle WHERE workspace_id='synthetic-unauthorized'").fetchone()[0] == 0
                assert conn.execute("SELECT expires_at FROM workspace_lifecycle WHERE workspace_id='synthetic-durable-owner'").fetchone()[0] == int(headers["X-InternIQ-Workspace-Expires-At"])
            checks.append({"check": "trusted_deadline_requires_auth_and_cannot_be_extended", "passed": True})
            payload = {
                "profile": {
                    "profile_id": "synthetic-student",
                    "full_name": "Synthetic Student",
                    "email": "",
                    "confirmed_by_user": True,
                    "skills": ["Python"],
                },
                "preference": {
                    "profile_id": "synthetic-student",
                    "target_roles": ["Python Intern"],
                },
                "listings": [
                    {
                        "listing_id": f"fixture-{i}",
                        "source_id": "manual_csv",
                        "source_record_id": str(i),
                        "canonical_url": f"https://example.com/synthetic-fixture/{i}",
                        "title": "Python Intern",
                        "organization": "SyntheticCorp",
                        "description": f"Python development fixture project {i}",
                        "required_skills": ["Python"],
                        "deadline": (date.today() + timedelta(days=10)).isoformat(),
                    }
                    for i in range(5)
                ],
            }
            with client.stream("POST", "/api/agent/run", json=payload) as response:
                assert response.status_code == 200
                run_id = response.headers["x-interniq-run-id"]
                # Intentionally close HTTP without consuming the graph result.
            assert client.get("/api/agent/runs/" + run_id).json()["status"] == "queued"
            checks.append(
                {"check": "HTTP_disconnect_retains_queued_input", "passed": True}
            )
            stop(api)
            api = start_api()
            assert client.get("/api/agent/runs/" + run_id).json()["status"] == "queued"
            checks.append(
                {"check": "API_process_restart_retains_queue", "passed": True}
            )
            worker = spawn("backend.worker")
            wait_for(
                lambda: (
                    client.get("/api/agent/runs/" + run_id).json()["status"]
                    == "awaiting_approval"
                )
            )
            assert client.get("/api/tracker/events").json() == []
            checks.append(
                {
                    "check": "separate_worker_reaches_real_LangGraph_interrupt_without_tracker_write",
                    "passed": True,
                }
            )
            stop(worker)
            worker = None
            decision = {
                "run_id": run_id,
                "opportunity_id": "fixture-0",
                "user_decision": "approve",
                "action": "save_draft",
            }
            with client.stream(
                "POST", "/api/agent/runs/" + run_id + "/resume", json=decision
            ) as response:
                assert response.status_code == 200
            assert client.get("/api/agent/runs/" + run_id).json()["status"] == "queued"
            worker = spawn("backend.worker")
            wait_for(
                lambda: (
                    client.get("/api/agent/runs/" + run_id).json()["status"]
                    == "complete"
                )
            )
            recorded = client.get("/api/tracker/events").json()
            assert len(recorded) == 1
            assert (
                client.post(
                    "/api/agent/runs/" + run_id + "/resume", json=decision
                ).status_code
                == 409
            )
            checks.append(
                {
                    "check": "worker_restart_consumes_persisted_explicit_approval_once",
                    "passed": True,
                    "tracker_events": len(recorded),
                }
            )
            replay = client.get("/api/agent/runs/" + run_id + "/events?after=2")
            events = [
                json.loads(line[6:])
                for line in replay.text.splitlines()
                if line.startswith("data: ")
            ]
            assert events and all(event["eventId"] > 2 for event in events)
            assert (
                client.get(
                    "/api/agent/runs/" + run_id + "/events",
                    headers={
                        **headers,
                        "X-InternIQ-Workspace": "other-synthetic-owner",
                    },
                ).status_code
                == 404
            )
            checks.append(
                {
                    "check": "ordered_cursor_replay_and_cross_workspace_denial",
                    "passed": True,
                    "replayed_events": len(events),
                }
            )
            semantic_meta = scratch / "workflow.sqlite3.faiss.bin.semantic.bin.meta.json"
            assert json.loads(semantic_meta.read_text())["docs"]
            deleted = client.delete("/api/profile/data")
            assert deleted.status_code == 200
            assert json.loads(semantic_meta.read_text())["docs"] == {}
            assert client.get("/api/agent/runs/" + run_id).status_code == 410
            assert client.post("/api/agent/run", json=payload).status_code == 410
            assert client.get("/api/tracker/events").status_code == 410
            checks.append({
                "check": "API_deletes_separate_worker_semantic_vectors_checkpoints_and_tracker",
                "passed": True,
            })
            checks.append({"check": "closed_workspace_HTTP_replay_and_recreation_rejected", "passed": True})
            expiry_headers = {**headers, "X-InternIQ-Workspace": "synthetic-expiry-owner"}
            with client.stream("POST", "/api/agent/run", json=payload, headers=expiry_headers) as response:
                assert response.status_code == 200
                expiry_run_id = response.headers["x-interniq-run-id"]
            wait_for(lambda: client.get("/api/agent/runs/" + expiry_run_id, headers=expiry_headers).json().get("status") == "awaiting_approval")
            stop(worker)
            worker = None
            with sqlite3.connect(scratch / "workflow.sqlite3") as conn:
                conn.execute("UPDATE workspace_lifecycle SET expires_at=0 WHERE workspace_id=?", ("synthetic-expiry-owner",))
            from tools.fetchers.job_search import QueryCache
            cache = QueryCache(str(scratch / "source_cache.sqlite3"))
            with cache.db:
                cache.db.execute("INSERT INTO responses VALUES('synthetic-expired','{}',0)")
            cache.db.close()
            maintenance = spawn("backend.maintenance", ("--once",))
            try:
                assert maintenance.wait(timeout=30) == 0
            finally:
                stop(maintenance)
            with sqlite3.connect(scratch / "workflow.sqlite3") as conn:
                assert conn.execute("SELECT count(*) FROM profiles WHERE workspace_id=?", ("synthetic-expiry-owner",)).fetchone()[0] == 0
                assert conn.execute("SELECT count(*) FROM workflow_jobs WHERE workspace_id=?", ("synthetic-expiry-owner",)).fetchone()[0] == 0
            assert json.loads(semantic_meta.read_text())["docs"] == {}
            with sqlite3.connect(scratch / "source_cache.sqlite3") as conn:
                assert conn.execute("SELECT count(*) FROM responses").fetchone()[0] == 0
            assert client.post("/api/agent/run", json=payload, headers=expiry_headers).status_code == 410
            checks.append({"check": "standalone_retention_CLI_erases_expired_workspace_and_public_cache", "passed": True})
        receipt = {
            "observed_at": datetime.now(UTC).isoformat(),
            "scope": "Actual local HTTP/process protocol, synthetic engineering fixtures, explicit offline development generation; not hosted LLM or user-study acceptance",
            "checks": checks,
            "all_passed": True,
            "automatic_application_submission": False,
            "test_log_directory": str(scratch),
        }
        output = Path(args.output)
        output = output if output.is_absolute() else root / output
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(json.dumps(receipt, indent=2) + "\n")
        print(
            json.dumps(
                {"all_passed": True, "checks": len(checks), "receipt": str(output)}
            )
        )
    finally:
        stop(worker)
        stop(api)
        for log in logs:
            log.close()


if __name__ == "__main__":
    main()
