"""Atomic database-backed fixed-window service limits; shared by backend replicas.

https://www.sqlite.org/lang_upsert.html
https://www.postgresql.org/docs/current/sql-insert.html#SQL-ON-CONFLICT
Counters contain workspace IDs/purpose and counts, never prompts or answers.
"""

from __future__ import annotations

import math
import re
import time

from tools.persistence import NeonPostgresBackend, SQLiteBackend


class RequestQuota:
    def __init__(self, backend: SQLiteBackend | NeonPostgresBackend):
        self.backend = backend
        self.backend.execute("""CREATE TABLE IF NOT EXISTS service_quotas (
            workspace_id TEXT NOT NULL, purpose TEXT NOT NULL, window_start DOUBLE PRECISION NOT NULL,
            used INTEGER NOT NULL, expires_at DOUBLE PRECISION NOT NULL,
            PRIMARY KEY(workspace_id,purpose,window_start))""")
        from tools.workspace_lifecycle import install_workspace_guards
        install_workspace_guards(backend, ("service_quotas",))

    def reserve(
        self,
        workspace_id: str,
        purpose: str,
        limit: int,
        *,
        window_seconds=3600,
        now=None,
    ) -> bool:
        if (
            not workspace_id
            or len(workspace_id) > 128
            or not re.fullmatch(r"[a-z_]{1,48}", purpose)
        ):
            raise ValueError("Invalid quota scope")
        if (
            isinstance(limit, bool)
            or not 1 <= limit <= 10000
            or not 1 <= window_seconds <= 86400
        ):
            raise ValueError("Invalid quota limits")
        clock = time.time() if now is None else now
        if not math.isfinite(clock):
            raise ValueError("Invalid quota clock")
        window = math.floor(clock / window_seconds) * window_seconds
        count = self.backend.execute(
            """INSERT INTO service_quotas
            (workspace_id,purpose,window_start,used,expires_at) VALUES(?,?,?,1,?)
            ON CONFLICT(workspace_id,purpose,window_start) DO UPDATE SET used=service_quotas.used+1
            WHERE service_quotas.used < ?""",
            (workspace_id, purpose, window, window + 2 * window_seconds, limit),
        )
        return count == 1

    def purge_expired(self, now=None):
        return self.backend.execute(
            "DELETE FROM service_quotas WHERE expires_at<=?",
            (time.time() if now is None else now,),
        )
