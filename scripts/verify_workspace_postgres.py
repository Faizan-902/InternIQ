"""Verify lifecycle SQL/locking on a disposable local PostgreSQL, never Neon.

Requires initdb, pg_ctl and psql. The server listens only on its temporary Unix
socket. Only synthetic engineering fixtures are used; no project env is loaded.
"""

import json
import os
import shlex
import shutil
import socket
import subprocess
import tempfile
import time
from datetime import UTC, datetime
from pathlib import Path

from tools.workspace_lifecycle import guard_statements


def main():
    executables = {name: shutil.which(name) for name in ("initdb", "pg_ctl", "psql")}
    if not all(executables.values()):
        raise RuntimeError("Local PostgreSQL initdb/pg_ctl/psql are required")
    scratch = Path(tempfile.mkdtemp(prefix="interniq-lifecycle-pg-", dir="/tmp"))
    data = scratch / "data"
    sockets = scratch / "socket"
    sockets.mkdir()
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    env = {key: value for key, value in os.environ.items() if not key.startswith("PG")}
    command = [
        executables["psql"],
        "-X",
        "-v",
        "ON_ERROR_STOP=1",
        "-At",
        "-h",
        str(sockets),
        "-p",
        str(port),
        "-d",
        "postgres",
    ]

    def sql(statement, *, succeeds=True, expected_error="workspace_closed"):
        result = subprocess.run(
            command,
            input=statement,
            text=True,
            capture_output=True,
            env=env,
            check=False,
        )
        if succeeds and result.returncode:
            raise RuntimeError(
                "Disposable PostgreSQL verification failed: " + result.stderr[-2000:]
            )
        if not succeeds:
            assert result.returncode and expected_error in result.stderr
        return result.stdout.strip()

    started = False
    writer = None
    try:
        subprocess.run(
            [
                executables["initdb"],
                "-D",
                str(data),
                "-A",
                "trust",
                "--no-instructions",
            ],
            env=env,
            check=True,
            capture_output=True,
            text=True,
        )
        subprocess.run(
            [
                executables["pg_ctl"],
                "-D",
                str(data),
                "-l",
                str(scratch / "server.log"),
                "-o",
                f"-h '' -k {shlex.quote(str(sockets))} -p {port}",
                "-w",
                "start",
            ],
            env=env,
            check=True,
            capture_output=True,
            text=True,
        )
        started = True
        version = sql("SELECT version();")
        sql(
            "CREATE TABLE owned_records(workspace_id TEXT PRIMARY KEY,body TEXT);\n"
            + ";\n".join(guard_statements("postgres", ("owned_records",)))
            + ";"
        )
        sql(
            "INSERT INTO owned_records VALUES('closed','synthetic'); UPDATE workspace_lifecycle SET status='deleting' WHERE workspace_id='closed'; DELETE FROM owned_records WHERE workspace_id='closed';"
        )
        sql("INSERT INTO owned_records VALUES('closed','late write');", succeeds=False)
        sql(
            "INSERT INTO owned_records VALUES('expired','synthetic'); UPDATE workspace_lifecycle SET expires_at=0 WHERE workspace_id='expired';"
        )
        sql(
            "UPDATE owned_records SET body='late edit' WHERE workspace_id='expired';",
            succeeds=False,
        )
        sql("INSERT INTO owned_records VALUES('other','preserved');")
        assert (
            sql("SELECT body FROM owned_records WHERE workspace_id='other';")
            == "preserved"
        )
        sql(
            "CREATE TABLE checkpoint_records(thread_id TEXT PRIMARY KEY,body TEXT); CREATE TRIGGER checkpoint_guard BEFORE INSERT OR UPDATE ON checkpoint_records FOR EACH ROW EXECUTE FUNCTION interniq_guard_workspace();"
        )
        sql(
            "INSERT INTO checkpoint_records VALUES('closed:00000000-0000-0000-0000-000000000000','late checkpoint');",
            succeeds=False,
        )
        waits = {}
        for scope in ("racing-existing", "racing-new"):
            # Scope literals are fixed engineering fixtures, never user input.
            if scope == "racing-existing":
                sql(
                    f"INSERT INTO workspace_lifecycle VALUES('{scope}','active',EXTRACT(EPOCH FROM now()),EXTRACT(EPOCH FROM now())+2592000,NULL);"
                )
            writer = subprocess.Popen(
                command,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                env={**env, "PGAPPNAME": "interniq-lifecycle-writer"},
            )
            writer.stdin.write(
                f"BEGIN; INSERT INTO owned_records VALUES('{scope}','in-flight write'); SELECT pg_sleep(2); COMMIT;\n"
            )
            writer.stdin.close()
            deadline = time.monotonic() + 10
            while (
                sql(
                    "SELECT count(*) FROM pg_stat_activity WHERE application_name='interniq-lifecycle-writer' AND wait_event='PgSleep';"
                )
                != "1"
            ):
                if writer.poll() is not None or time.monotonic() > deadline:
                    raise RuntimeError(
                        "Disposable in-flight writer did not enter its verified wait"
                    )
                time.sleep(0.05)
            before = time.monotonic()
            sql(
                f"BEGIN; INSERT INTO workspace_lifecycle VALUES('{scope}','deleting',0,0,EXTRACT(EPOCH FROM now())) ON CONFLICT(workspace_id) DO UPDATE SET status='deleting'; DELETE FROM owned_records WHERE workspace_id='{scope}'; COMMIT;"
            )
            waits[scope] = time.monotonic() - before
            assert waits[scope] > 1.0
            assert writer.wait(timeout=10) == 0
            assert (
                sql(f"SELECT count(*) FROM owned_records WHERE workspace_id='{scope}';")
                == "0"
            )
            sql(
                f"INSERT INTO owned_records VALUES('{scope}','late resurrection');",
                succeeds=False,
            )
        project = Path(__file__).resolve().parents[1]
        for migration in ("001_workspace.sql", "002_authoritative_tracker.sql", "003_fixed_session_expiry.sql"):
            sql((project / "web/migrations" / migration).read_text())
        active_id, expired_id = "e" * 64, "d" * 64
        sql(f"INSERT INTO interniq_workspaces(session_hash) VALUES('{active_id}');")
        sql(f"UPDATE interniq_workspaces SET expires_at=expires_at+interval '1 day' WHERE session_hash='{active_id}';",
            succeeds=False, expected_error="workspace_identity_and_expiry_are_immutable")
        sql(f"UPDATE interniq_workspaces SET session_hash='{'f' * 64}' WHERE session_hash='{active_id}';",
            succeeds=False, expected_error="workspace_identity_and_expiry_are_immutable")
        sql(f"UPDATE interniq_workspaces SET snapshot='{{\"synthetic\":true}}'::jsonb,revision=revision+1 WHERE session_hash='{active_id}';")
        sql(f"INSERT INTO interniq_workspaces(session_hash,created_at,expires_at) VALUES('{expired_id}','2000-01-01','2000-01-30');")
        sql(f"INSERT INTO interniq_approvals(session_hash,opportunity_id,packet_hash) VALUES('{expired_id}','synthetic','synthetic'); INSERT INTO interniq_tracker_records VALUES('{expired_id}','synthetic','{{}}'::jsonb,'synthetic',now()); INSERT INTO interniq_tracker_operations VALUES('{expired_id}','synthetic','synthetic','{{}}'::jsonb,now());")
        sql(f"DELETE FROM interniq_workspaces WHERE session_hash='{expired_id}' AND expires_at<=now();")
        assert sql(f"SELECT (SELECT count(*) FROM interniq_approvals WHERE session_hash='{expired_id}')+(SELECT count(*) FROM interniq_tracker_records WHERE session_hash='{expired_id}')+(SELECT count(*) FROM interniq_tracker_operations WHERE session_hash='{expired_id}');") == "0"
        assert sql(f"SELECT count(*) FROM interniq_workspaces WHERE session_hash='{active_id}';") == "1"
        receipt = {
            "observed_at": datetime.now(UTC).isoformat(),
            "scope": "Disposable local PostgreSQL; synthetic fixtures; not hosted Neon acceptance",
            "server_version": version,
            "all_passed": True,
            "checks": [
                "closed_insert_blocked",
                "expired_update_blocked",
                "other_workspace_preserved",
                "closed_namespaced_checkpoint_blocked",
                "closure_waits_for_existing_workspace_write",
                "closure_waits_for_uncommitted_first_write",
                "late_resurrection_blocked",
                "frontend_session_identity_and_deadline_immutable",
                "frontend_expiry_cascades_approval_and_tracker_data",
                "frontend_active_session_preserved",
            ],
            "closure_wait_seconds": waits,
            "temporary_server_directory": str(scratch),
        }
        output = (
            Path(__file__).resolve().parents[1]
            / "docs/production-agent/evidence/workspace-postgres-local.json"
        )
        output.write_text(json.dumps(receipt, indent=2) + "\n")
        print(
            json.dumps(
                {
                    "all_passed": True,
                    "checks": len(receipt["checks"]),
                    "receipt": str(output),
                }
            )
        )
    finally:
        if writer and writer.poll() is None:
            writer.terminate()
            writer.wait(timeout=10)
        if started:
            subprocess.run(
                [executables["pg_ctl"], "-D", str(data), "-m", "fast", "-w", "stop"],
                env=env,
                check=True,
                capture_output=True,
                text=True,
            )


if __name__ == "__main__":
    main()
