"""Database-enforced revocation of writes to closed/expired workspaces.

Postgres FOR SHARE conflicts with closure's row UPDATE; guards and writes are
one transaction. SQLite write statements/closure are serialized by the database.
Sources: https://www.sqlite.org/lang_createtrigger.html
https://www.postgresql.org/docs/15/explicit-locking.html#LOCKING-ROWS
"""

import re
import time
from datetime import UTC, datetime

RETENTION_SECONDS = 30 * 86400


class WorkspaceClosed(RuntimeError):
    """A revoked or expired identity must start a new private workspace."""


SCHEMA = """CREATE TABLE IF NOT EXISTS workspace_lifecycle (
    workspace_id TEXT PRIMARY KEY,status TEXT NOT NULL,
    created_at DOUBLE PRECISION NOT NULL,expires_at DOUBLE PRECISION NOT NULL,
    deleted_at DOUBLE PRECISION)"""
REVOKED_SCHEMA = (
    "CREATE TABLE IF NOT EXISTS revoked_checkpoint_threads (thread_id TEXT PRIMARY KEY)"
)

POSTGRES_GUARD = """CREATE OR REPLACE FUNCTION interniq_guard_workspace()
RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE lifecycle_status TEXT; lifecycle_expiry DOUBLE PRECISION;
        scope TEXT; thread TEXT;
        clock DOUBLE PRECISION := EXTRACT(EPOCH FROM clock_timestamp());
BEGIN
  scope := to_jsonb(NEW)->>'workspace_id';
  thread := to_jsonb(NEW)->>'thread_id';
  IF scope IS NULL THEN
    IF EXISTS(SELECT 1 FROM revoked_checkpoint_threads WHERE thread_id=thread) THEN
      RAISE EXCEPTION 'workspace_closed' USING ERRCODE='P0001';
    END IF;
    IF thread ~ '^.+:[0-9a-fA-F-]{36}$' THEN
      scope := left(thread,length(thread)-37);
    ELSE scope := 'default'; END IF;
  END IF;
  IF scope = '__global__' AND TG_TABLE_NAME = 'service_quotas' THEN RETURN NEW; END IF;
  INSERT INTO workspace_lifecycle(workspace_id,status,created_at,expires_at)
    VALUES(scope,'active',clock,clock+2592000)
    ON CONFLICT(workspace_id) DO NOTHING;
  SELECT status,expires_at INTO lifecycle_status,lifecycle_expiry
    FROM workspace_lifecycle WHERE workspace_id=scope FOR SHARE;
  IF lifecycle_status <> 'active' OR lifecycle_expiry <= EXTRACT(EPOCH FROM clock_timestamp()) THEN
    RAISE EXCEPTION 'workspace_closed' USING ERRCODE='P0001';
  END IF;
  RETURN NEW;
END; $$"""


def guard_statements(dialect, tables):
    statements = [SCHEMA, REVOKED_SCHEMA]
    if dialect == "postgres":
        statements.append(POSTGRES_GUARD)
    for table in tables:
        if not re.fullmatch(r"[a-z_]+", table):
            raise ValueError("Invalid guarded table identifier")
        if dialect == "postgres":
            statements.append(f"""CREATE OR REPLACE TRIGGER interniq_guard_{table}
                BEFORE INSERT OR UPDATE ON {table} FOR EACH ROW
                EXECUTE FUNCTION interniq_guard_workspace()""")
        elif dialect == "sqlite":
            condition = (
                "NEW.workspace_id <> '__global__'" if table == "service_quotas" else "1"
            )
            for operation in ("INSERT", "UPDATE"):
                statements.append(f"""CREATE TRIGGER IF NOT EXISTS interniq_guard_{table}_{operation.lower()}
                BEFORE {operation} ON {table} WHEN {condition}
                BEGIN
                  INSERT INTO workspace_lifecycle(workspace_id,status,created_at,expires_at)
                    VALUES(NEW.workspace_id,'active',CAST(strftime('%s','now') AS REAL),
                           CAST(strftime('%s','now') AS REAL)+2592000)
                    ON CONFLICT(workspace_id) DO NOTHING;
                  SELECT CASE WHEN EXISTS(SELECT 1 FROM workspace_lifecycle
                    WHERE workspace_id=NEW.workspace_id AND (status<>'active'
                    OR expires_at<=CAST(strftime('%s','now') AS REAL)))
                    THEN RAISE(ABORT,'workspace_closed') END;
                END""")
        else:
            raise ValueError("Unsupported lifecycle dialect")
    return statements


def install_workspace_guards(backend, tables):
    with backend.transaction() as connection:
        for statement in guard_statements(backend.dialect, tables):
            connection.execute(statement)


def install_checkpoint_guards(backend, tables):
    with backend.transaction() as connection:
        for statement in guard_statements(backend.dialect, ()):
            connection.execute(statement)
        for table in tables:
            if not re.fullmatch(r"[a-z_]+", table):
                raise ValueError("Invalid checkpoint table")
            if backend.dialect == "postgres":
                connection.execute(f"""CREATE OR REPLACE TRIGGER interniq_guard_{table}
                    BEFORE INSERT OR UPDATE ON {table} FOR EACH ROW
                    EXECUTE FUNCTION interniq_guard_workspace()""")
            else:
                for operation in ("INSERT", "UPDATE"):
                    connection.execute(f"""CREATE TRIGGER IF NOT EXISTS interniq_guard_{table}_{operation.lower()}
                    BEFORE {operation} ON {table} WHEN
                    EXISTS(SELECT 1 FROM revoked_checkpoint_threads WHERE thread_id=NEW.thread_id)
                    OR EXISTS(SELECT 1 FROM workspace_lifecycle WHERE status<>'active'
                        AND workspace_id=substr(NEW.thread_id,1,length(NEW.thread_id)-37)
                        AND substr(NEW.thread_id,-37,1)=':')
                    BEGIN SELECT RAISE(ABORT,'workspace_closed'); END""")

def close_workspace(backend, workspace_id):
    clock = time.time()
    backend.execute(
        """INSERT INTO workspace_lifecycle
        (workspace_id,status,created_at,expires_at,deleted_at) VALUES(?,'deleting',?,?,?)
        ON CONFLICT(workspace_id) DO UPDATE SET status='deleting',deleted_at=excluded.deleted_at""",
        (workspace_id, clock, clock, clock),
    )


def finish_workspace_deletion(backend, workspace_id):
    backend.execute(
        "UPDATE workspace_lifecycle SET status='deleted' WHERE workspace_id=?",
        (workspace_id,),
    )


def require_open_workspace(backend, workspace_id):
    row = backend.fetchone(
        "SELECT status,expires_at FROM workspace_lifecycle WHERE workspace_id=?",
        (workspace_id,),
    )
    if row and (row["status"] != "active" or float(row["expires_at"]) <= time.time()):
        raise WorkspaceClosed("workspace_closed")


def ensure_open_workspace(backend, workspace_id):
    clock = time.time()
    backend.execute(
        """INSERT INTO workspace_lifecycle(workspace_id,status,created_at,expires_at)
        VALUES(?,'active',?,?) ON CONFLICT(workspace_id) DO NOTHING""",
        (workspace_id, clock, clock + RETENTION_SECONDS),
    )
    require_open_workspace(backend, workspace_id)


def bind_workspace_deadline(backend, workspace_id, raw_deadline):
    """Only call after service authentication: frontend DB owns this deadline."""
    clock = time.time()
    if not isinstance(raw_deadline, str) or not re.fullmatch(
        r"[0-9]{1,12}", raw_deadline
    ):
        raise ValueError("Invalid trusted workspace deadline")
    deadline = int(raw_deadline)
    if not 0 < deadline <= clock + RETENTION_SECONDS + 60:
        raise ValueError("Invalid trusted workspace deadline")
    backend.execute(
        """INSERT INTO workspace_lifecycle(workspace_id,status,created_at,expires_at)
        VALUES(?,'active',?,?) ON CONFLICT(workspace_id) DO UPDATE SET
        expires_at=CASE WHEN workspace_lifecycle.expires_at<excluded.expires_at
        THEN workspace_lifecycle.expires_at ELSE excluded.expires_at END""",
        (workspace_id, clock, deadline),
    )


def backfill_legacy_deadlines(backend):
    """Register missing lifecycle rows from earliest available stored timestamps.

    Missing/malformed legacy timestamps use migration time; this is a bounded
    migration policy, not proof of the original session creation time.
    """
    clock = time.time()
    deadlines = {}
    unknown = set()
    columns = {
        "profiles": "updated_at",
        "preferences": "updated_at",
        "opportunities": "retrieved_at",
        "runs": "created_at",
        "drafts": "created_at",
        "approvals": "decided_at",
        "feedback": "created_at",
        "tracker_events": "event_time",
        "audit_log": "timestamp",
        "preparation_sessions": "created_at",
        "preparation_assessments": "created_at",
        "workflow_jobs": "created_at",
    }
    for table, column in columns.items():
        rows = backend.fetchall(f"""SELECT t.workspace_id,MIN(t.{column}) AS oldest
            FROM {table} t LEFT JOIN workspace_lifecycle l ON l.workspace_id=t.workspace_id
            WHERE l.workspace_id IS NULL GROUP BY t.workspace_id""")
        for row in rows:
            try:
                value = row["oldest"]
                if isinstance(value, (int, float)):
                    created = float(value)
                else:
                    parsed = datetime.fromisoformat(value)
                    created = (
                        parsed.replace(tzinfo=UTC).timestamp()
                        if parsed.tzinfo is None
                        else parsed.timestamp()
                    )
                if not 0 <= created <= clock:
                    raise ValueError("Invalid legacy timestamp")
            except (ValueError, TypeError, OverflowError):
                created = clock
                unknown.add(row["workspace_id"])
            scope = row["workspace_id"]
            deadlines[scope] = min(deadlines.get(scope, clock), created)
    for scope, created in deadlines.items():
        backend.execute(
            """INSERT INTO workspace_lifecycle(workspace_id,status,created_at,expires_at)
            VALUES(?,'active',?,?) ON CONFLICT(workspace_id) DO NOTHING""",
            (scope, created, created + RETENTION_SECONDS),
        )
    return {
        "registered_scopes": len(deadlines),
        "scopes_with_unknown_legacy_timestamps": len(unknown),
    }
