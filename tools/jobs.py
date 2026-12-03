"""Persistent workflow queue, single-writer lease and workspace-owned ordered events.

Job inputs/events are private workspace records. A lease fences queue/event writes;
LangGraph's durable checkpoints and idempotent tracker writes handle node replay.
https://www.sqlite.org/lang_upsert.html
"""

from __future__ import annotations

import json
import time
from uuid import uuid4

TERMINAL = {"complete", "failed", "timed_out", "retry_exhausted", "cancelled"}


class LeaseLost(RuntimeError):
    pass


def initialize_job_schema(backend):
    backend.execute("""CREATE TABLE IF NOT EXISTS workflow_jobs (
        run_id TEXT PRIMARY KEY, workspace_id TEXT NOT NULL, profile_id TEXT NOT NULL,
        thread_id TEXT NOT NULL, status TEXT NOT NULL, mode TEXT NOT NULL, input_json TEXT NOT NULL,
        generation INTEGER NOT NULL, attempts INTEGER NOT NULL, last_sequence INTEGER NOT NULL,
        lease_token TEXT, lease_until DOUBLE PRECISION NOT NULL, created_at DOUBLE PRECISION NOT NULL,
        updated_at DOUBLE PRECISION NOT NULL, expires_at DOUBLE PRECISION NOT NULL, automated_seconds DOUBLE PRECISION NOT NULL DEFAULT 0)""")
    backend.execute("""CREATE TABLE IF NOT EXISTS workflow_events (
        run_id TEXT NOT NULL, workspace_id TEXT NOT NULL, sequence INTEGER NOT NULL,
        event_json TEXT NOT NULL, created_at DOUBLE PRECISION NOT NULL, expires_at DOUBLE PRECISION NOT NULL,
        PRIMARY KEY(run_id,sequence))""")
    backend.execute("""CREATE TABLE IF NOT EXISTS workflow_worker_lease (
        lease_name TEXT PRIMARY KEY, owner_token TEXT NOT NULL, lease_until DOUBLE PRECISION NOT NULL)""")
    from tools.workspace_lifecycle import install_workspace_guards
    install_workspace_guards(backend, ("workflow_jobs", "workflow_events"))


class JobStore:
    def __init__(self, backend):
        self.backend = backend
        initialize_job_schema(backend)

    def create(
        self,
        run_id,
        workspace_id,
        profile_id,
        thread_id,
        input_state,
        *,
        initial_status="queued",
        initial_event=None,
    ):
        now = time.time()
        payload = json.dumps(input_state)
        if len(payload.encode()) > 1_500_000:
            raise ValueError("Workflow input exceeds persisted size limit")
        if initial_status not in {"queued", "awaiting_approval"}:
            raise ValueError("Invalid initial workflow status")
        event = json.dumps(
            initial_event or {"type": "queued", "runId": run_id, "operation": "initial"}
        )
        with self.backend.transaction() as conn:
            conn.execute(
                """INSERT INTO workflow_jobs VALUES(?,?,?,?,?,?,?,1,0,1,NULL,0,?,?,?,0)""",
                (
                    run_id,
                    workspace_id,
                    profile_id,
                    thread_id,
                    initial_status,
                    "initial",
                    payload,
                    now,
                    now,
                    now + 30 * 86400,
                ),
            )
            conn.execute(
                "INSERT INTO workflow_events VALUES(?,?,1,?,?,?)",
                (run_id, workspace_id, event, now, now + 30 * 86400),
            )

    def get(self, run_id, workspace_id, *, include_expired=False):
        now = time.time()
        # A process may die while editing a paused packet. Recover only expired
        # review locks; the conditional update cannot unlock a renewed lease.
        self.backend.execute(
            """UPDATE workflow_jobs SET status='awaiting_approval',lease_token=NULL,
            lease_until=0,updated_at=? WHERE run_id=? AND workspace_id=?
            AND status='editing' AND lease_until<=? AND expires_at>?""",
            (now, run_id, workspace_id, now, now),
        )
        row = self.backend.fetchone(
            "SELECT * FROM workflow_jobs WHERE run_id=? AND workspace_id=?",
            (run_id, workspace_id),
        )
        return (
            row
            if row and (include_expired or float(row["expires_at"]) > now)
            else None
        )

    def acquire_worker(self, token, *, seconds=60, now=None):
        clock = time.time() if now is None else now
        changed = self.backend.execute(
            """INSERT INTO workflow_worker_lease VALUES('graph_writer',?,?)
            ON CONFLICT(lease_name) DO UPDATE SET owner_token=excluded.owner_token,lease_until=excluded.lease_until
            WHERE workflow_worker_lease.owner_token=? OR workflow_worker_lease.lease_until<?""",
            (token, clock + seconds, token, clock),
        )
        return changed == 1

    def release_worker(self, token):
        self.backend.execute(
            "DELETE FROM workflow_worker_lease WHERE lease_name=? AND owner_token=?",
            ("graph_writer", token),
        )

    def pulse_worker(self, token, *, now=None, seconds=20):
        """An idle worker is alive without holding the graph-writer lease."""
        clock = time.time() if now is None else now
        self.backend.execute(
            """INSERT INTO workflow_worker_lease VALUES(?,?,?)
            ON CONFLICT(lease_name) DO UPDATE SET lease_until=excluded.lease_until""",
            (f"worker_heartbeat:{token}", token, clock + seconds),
        )
        self.backend.execute(
            "DELETE FROM workflow_worker_lease WHERE lease_name LIKE 'worker_heartbeat:%' AND lease_until<?",
            (clock - 60,),
        )

    def retire_worker(self, token):
        self.backend.execute(
            "DELETE FROM workflow_worker_lease WHERE lease_name=? AND owner_token=?",
            (f"worker_heartbeat:{token}", token),
        )

    def claim(self, worker_token, *, lease_seconds=60, now=None):
        clock = time.time() if now is None else now
        row = self.backend.fetchone(
            """SELECT * FROM workflow_jobs WHERE
            (status='queued' OR (status='running' AND lease_until<?)) AND expires_at>?
            ORDER BY created_at LIMIT 1""",
            (clock, clock),
        )
        if not row:
            return None
        token = uuid4().hex
        changed = self.backend.execute(
            """UPDATE workflow_jobs SET status='running',lease_token=?,lease_until=?,
            attempts=attempts+1,updated_at=? WHERE run_id=? AND generation=? AND
            (status='queued' OR (status='running' AND lease_until<?)) AND EXISTS (
              SELECT 1 FROM workflow_worker_lease WHERE lease_name='graph_writer' AND owner_token=? AND lease_until>?)""",
            (
                token,
                clock + lease_seconds,
                clock,
                row["run_id"],
                row["generation"],
                clock,
                worker_token,
                clock,
            ),
        )
        if not changed:
            return None
        return self.get(row["run_id"], row["workspace_id"])

    def heartbeat(self, row, worker_token, *, seconds=60):
        now = time.time()
        if not self.acquire_worker(worker_token, seconds=seconds):
            raise LeaseLost("Global workflow writer lease lost")
        changed = self.backend.execute(
            """UPDATE workflow_jobs SET lease_until=?,updated_at=? WHERE run_id=?
            AND workspace_id=? AND generation=? AND lease_token=? AND status='running' AND lease_until>?""",
            (
                now + seconds,
                now,
                row["run_id"],
                row["workspace_id"],
                row["generation"],
                row["lease_token"],
                now,
            ),
        )
        if not changed:
            raise LeaseLost("Workflow lease lost")

    def append(self, row, event):
        now = time.time()
        current = self.get(row["run_id"], row["workspace_id"])
        if (
            not current
            or current["lease_token"] != row["lease_token"]
            or current["generation"] != row["generation"]
            or float(current["lease_until"]) <= now
        ):
            raise LeaseLost("Workflow event ownership lost")
        sequence = int(current["last_sequence"]) + 1
        event = {**event, "runId": row["run_id"], "eventId": sequence}
        payload = json.dumps(event)
        if len(payload.encode()) > 1_500_000:
            raise ValueError("Workflow event exceeds size limit")
        with self.backend.transaction() as conn:
            conn.execute(
                """INSERT INTO workflow_events SELECT ?,?,?,?,?,? WHERE EXISTS(
                SELECT 1 FROM workflow_jobs WHERE run_id=? AND workspace_id=? AND generation=?
                AND lease_token=? AND lease_until>?) ON CONFLICT(run_id,sequence) DO NOTHING""",
                (
                    row["run_id"],
                    row["workspace_id"],
                    sequence,
                    payload,
                    now,
                    current["expires_at"],
                    row["run_id"],
                    row["workspace_id"],
                    row["generation"],
                    row["lease_token"],
                    now,
                ),
            )
            conn.execute(
                """UPDATE workflow_jobs SET last_sequence=?,updated_at=? WHERE run_id=? AND workspace_id=?
                AND generation=? AND lease_token=? AND lease_until>?""",
                (
                    sequence,
                    now,
                    row["run_id"],
                    row["workspace_id"],
                    row["generation"],
                    row["lease_token"],
                    now,
                ),
            )
        return sequence

    def finish(self, row, status):
        now = time.time()
        return (
            self.backend.execute(
                """UPDATE workflow_jobs SET status=?,lease_token=NULL,lease_until=0,updated_at=?
            WHERE run_id=? AND workspace_id=? AND generation=? AND lease_token=?
            AND status='running' AND lease_until>? AND expires_at>?""",
                (
                    status,
                    now,
                    row["run_id"],
                    row["workspace_id"],
                    row["generation"],
                    row["lease_token"],
                    now,
                    now,
                ),
            )
            == 1
        )

    def requeue(self, row):
        return self.finish(row, "queued")

    def lock_review(self, run_id, workspace_id):
        token = uuid4().hex
        now = time.time()
        changed = self.backend.execute(
            """UPDATE workflow_jobs SET status='editing',lease_token=?,lease_until=?,updated_at=?
            WHERE run_id=? AND workspace_id=? AND expires_at>?
            AND (status='awaiting_approval' OR (status='editing' AND lease_until<?))""",
            (token, now + 60, now, run_id, workspace_id, now, now),
        )
        return token if changed else None

    def unlock_review(self, run_id, workspace_id, token):
        self.backend.execute(
            """UPDATE workflow_jobs SET status='awaiting_approval',lease_token=NULL,lease_until=0
            WHERE run_id=? AND workspace_id=? AND status='editing' AND lease_token=?""",
            (run_id, workspace_id, token),
        )

    def enqueue_resume(self, run_id, workspace_id, token, approval):
        now = time.time()
        return (
            self.backend.execute(
                """UPDATE workflow_jobs SET status='queued',mode='resume',input_json=?,generation=generation+1,
            attempts=0,lease_token=NULL,lease_until=0,updated_at=? WHERE run_id=? AND workspace_id=? AND status='editing'
            AND lease_token=? AND lease_until>? AND expires_at>?""",
                (
                    json.dumps(approval),
                    now,
                    run_id,
                    workspace_id,
                    token,
                    now,
                    now,
                ),
            )
            == 1
        )

    def events(self, run_id, workspace_id, after=0):
        return self.backend.fetchall(
            """SELECT sequence,event_json FROM workflow_events WHERE run_id=? AND workspace_id=?
            AND sequence>? AND expires_at>? ORDER BY sequence LIMIT 50""",
            (run_id, workspace_id, after, time.time()),
        )

    def active(self, workspace_id):
        return (
            self.backend.fetchone(
                "SELECT run_id FROM workflow_jobs WHERE workspace_id=? AND expires_at>? AND status IN ('queued','running','editing') LIMIT 1",
                (workspace_id, time.time()),
            )
            is not None
        )

    def delete(self, run_id, workspace_id):
        with self.backend.transaction() as conn:
            conn.execute(
                "DELETE FROM workflow_events WHERE run_id=? AND workspace_id=?",
                (run_id, workspace_id),
            )
            conn.execute(
                "DELETE FROM workflow_jobs WHERE run_id=? AND workspace_id=?",
                (run_id, workspace_id),
            )
