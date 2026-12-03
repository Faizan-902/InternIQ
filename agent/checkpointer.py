"""Durable hybrid sync/async SQLite checkpointer with workspace-scoped cleanup.

Supports both synchronous (`graph.invoke`) and asynchronous (`graph.astream`)
LangGraph execution against the same SQLite database file, plus workspace-level
run registry and verified checkpoint deletion for workspace teardown.
"""

from __future__ import annotations

import asyncio
import sqlite3
from datetime import UTC, datetime
from pathlib import Path
from threading import Lock
from typing import Any

import aiosqlite
from langgraph.checkpoint.base import BaseCheckpointSaver, CheckpointTuple
from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver

from tools.checkpoint_serde import checkpoint_serializer


class HybridSqliteCheckpointer(BaseCheckpointSaver):
    """Dual sync/async LangGraph checkpointer backed by SQLite WAL storage."""

    def __init__(self, db_path: str = "interniq_checkpoints.db"):
        super().__init__(serde=checkpoint_serializer())
        self.db_path = db_path
        if db_path != ":memory:":
            Path(db_path).parent.mkdir(parents=True, exist_ok=True)
        self._lock = Lock()
        self._sync_conn = sqlite3.connect(db_path, check_same_thread=False, timeout=30.0)
        self._sync_conn.row_factory = sqlite3.Row
        if db_path != ":memory:":
            self._sync_conn.execute("PRAGMA journal_mode=WAL")
            self._sync_conn.execute("PRAGMA synchronous=NORMAL")
            self._sync_conn.execute("PRAGMA busy_timeout=5000")
        self._sync_saver = SqliteSaver(self._sync_conn, serde=self.serde)
        self._sync_saver.setup()
        self._init_registry_table()
        self._async_savers: dict[int, tuple[aiosqlite.Connection, AsyncSqliteSaver]] = {}
        self._closed = False

    def close(self) -> None:
        """Close sync and async SQLite connections cleanly."""
        if self._closed:
            return
        self._closed = True
        for conn, _saver in list(self._async_savers.values()):
            try:
                conn.stop()
            except Exception:
                pass
        self._async_savers.clear()
        with self._lock:
            try:
                self._sync_conn.close()
            except Exception:
                pass

    async def aclose(self) -> None:
        """Asynchronously close all SQLite connections held by this checkpointer."""
        if self._closed:
            return
        self._closed = True
        for conn, _saver in list(self._async_savers.values()):
            try:
                await conn.close()
            except Exception:
                try:
                    conn.stop()
                except Exception:
                    pass
        self._async_savers.clear()
        with self._lock:
            try:
                self._sync_conn.close()
            except Exception:
                pass

    def _init_registry_table(self) -> None:
        with self._lock:
            self._sync_conn.execute(
                """
                CREATE TABLE IF NOT EXISTS workspace_runs (
                    run_id TEXT PRIMARY KEY,
                    workspace_id TEXT NOT NULL,
                    thread_id TEXT NOT NULL,
                    profile_id TEXT,
                    status TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                )
                """
            )
            self._sync_conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_workspace_runs_ws ON workspace_runs(workspace_id)"
            )
            self._sync_conn.execute("CREATE TABLE IF NOT EXISTS workspace_revocations (workspace_id TEXT PRIMARY KEY)")
            self._sync_conn.execute("CREATE TABLE IF NOT EXISTS revoked_threads (thread_id TEXT PRIMARY KEY)")
            for table in ("workspace_runs", "checkpoints", "writes"):
                if table == "workspace_runs":
                    condition = "EXISTS(SELECT 1 FROM workspace_revocations WHERE workspace_id=NEW.workspace_id)"
                else:
                    condition = """EXISTS(SELECT 1 FROM revoked_threads WHERE thread_id=NEW.thread_id)
                    OR EXISTS(SELECT 1 FROM workspace_revocations
                    WHERE workspace_id=substr(NEW.thread_id,1,length(NEW.thread_id)-37)
                    AND substr(NEW.thread_id,-37,1)=':')"""
                for operation in ("INSERT", "UPDATE"):
                    self._sync_conn.execute(f"""CREATE TRIGGER IF NOT EXISTS revoke_{table}_{operation.lower()}
                        BEFORE {operation} ON {table} WHEN {condition}
                        BEGIN SELECT RAISE(ABORT,'workspace_closed'); END""")
            self._sync_conn.commit()

    async def _get_async_saver(self) -> AsyncSqliteSaver:
        loop_id = id(asyncio.get_running_loop())
        entry = self._async_savers.get(loop_id)
        if entry is not None:
            conn, saver = entry
            if getattr(conn, "_running", True):
                return saver
        conn = aiosqlite.connect(self.db_path, timeout=30.0)
        worker_thread = getattr(conn, "_thread", None)
        if worker_thread is not None and not worker_thread.is_alive():
            worker_thread.daemon = True
        await conn
        if self.db_path != ":memory:":
            await conn.execute("PRAGMA journal_mode=WAL")
            await conn.execute("PRAGMA synchronous=NORMAL")
            await conn.execute("PRAGMA busy_timeout=5000")
        saver = AsyncSqliteSaver(conn, serde=self.serde)
        await saver.setup()
        self._async_savers[loop_id] = (conn, saver)
        return saver

    async def _get_async_conn(self) -> aiosqlite.Connection:
        await self._get_async_saver()
        return self._async_savers[id(asyncio.get_running_loop())][0]

    async def aregister_run(
        self,
        *,
        run_id: str,
        workspace_id: str,
        thread_id: str,
        profile_id: str | None = None,
        status: str = "running",
    ) -> None:
        now = datetime.now(UTC).isoformat()
        conn = await self._get_async_conn()
        await conn.execute(
            """
            INSERT INTO workspace_runs (run_id, workspace_id, thread_id, profile_id, status, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(run_id) DO UPDATE SET
                status=excluded.status,
                updated_at=excluded.updated_at
            """,
            (run_id, workspace_id, thread_id, profile_id, status, now, now),
        )
        await conn.commit()

    async def aupdate_run_status(self, run_id: str, status: str) -> None:
        now = datetime.now(UTC).isoformat()
        conn = await self._get_async_conn()
        await conn.execute(
            "UPDATE workspace_runs SET status = ?, updated_at = ? WHERE run_id = ?",
            (status, now, run_id),
        )
        await conn.commit()

    async def aget_run(self, run_id: str) -> dict[str, Any] | None:
        conn = await self._get_async_conn()
        conn.row_factory = sqlite3.Row
        async with conn.execute("SELECT * FROM workspace_runs WHERE run_id = ?", (run_id,)) as cur:
            row = await cur.fetchone()
            return dict(row) if row else None

    async def adelete_run_records(self, run_id: str) -> bool:
        run = await self.aget_run(run_id)
        if not run:
            return False
        saver = await self._get_async_saver()
        conn = await self._get_async_conn()
        await saver.adelete_thread(run["thread_id"])
        await conn.execute("DELETE FROM workspace_runs WHERE run_id = ?", (run_id,))
        await conn.commit()
        return True

    async def adelete_workspace(self, workspace_id: str) -> list[str]:
        """Async version deleting all runs and checkpoints belonging to workspace_id."""
        conn = await self._get_async_conn()
        await conn.execute("INSERT INTO workspace_revocations VALUES(?) ON CONFLICT DO NOTHING", (workspace_id,))
        await conn.execute("INSERT INTO revoked_threads SELECT thread_id FROM workspace_runs WHERE workspace_id=? ON CONFLICT DO NOTHING", (workspace_id,))
        await conn.commit()
        conn.row_factory = sqlite3.Row
        async with conn.execute(
            "SELECT * FROM workspace_runs WHERE workspace_id = ? ORDER BY created_at DESC",
            (workspace_id,),
        ) as cur:
            runs = [dict(r) for r in await cur.fetchall()]
        deleted_run_ids: list[str] = []
        saver = await self._get_async_saver()
        for run in runs:
            await saver.adelete_thread(run["thread_id"])
            deleted_run_ids.append(run["run_id"])
        await conn.execute("DELETE FROM workspace_runs WHERE workspace_id = ?", (workspace_id,))
        await conn.commit()
        return deleted_run_ids

    # ------------------------------------------------------------------
    # Workspace / Run Registry for Restart Recovery & Deletion Cleanup
    # ------------------------------------------------------------------
    def register_run(
        self,
        *,
        run_id: str,
        workspace_id: str,
        thread_id: str,
        profile_id: str | None = None,
        status: str = "running",
    ) -> None:
        now = datetime.now(UTC).isoformat()
        with self._lock:
            self._sync_conn.execute(
                """
                INSERT INTO workspace_runs (run_id, workspace_id, thread_id, profile_id, status, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(run_id) DO UPDATE SET
                    status=excluded.status,
                    updated_at=excluded.updated_at
                """,
                (run_id, workspace_id, thread_id, profile_id, status, now, now),
            )
            self._sync_conn.commit()

    def update_run_status(self, run_id: str, status: str) -> None:
        now = datetime.now(UTC).isoformat()
        with self._lock:
            self._sync_conn.execute(
                "UPDATE workspace_runs SET status = ?, updated_at = ? WHERE run_id = ?",
                (status, now, run_id),
            )
            self._sync_conn.commit()

    def get_run(self, run_id: str) -> dict[str, Any] | None:
        with self._lock:
            row = self._sync_conn.execute(
                "SELECT * FROM workspace_runs WHERE run_id = ?",
                (run_id,),
            ).fetchone()
            return dict(row) if row else None

    def list_workspace_runs(self, workspace_id: str) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._sync_conn.execute(
                "SELECT * FROM workspace_runs WHERE workspace_id = ? ORDER BY created_at DESC",
                (workspace_id,),
            ).fetchall()
            return [dict(r) for r in rows]

    def delete_run_records(self, run_id: str) -> bool:
        run = self.get_run(run_id)
        if not run:
            return False
        thread_id = run["thread_id"]
        self.delete_thread(thread_id)
        with self._lock:
            self._sync_conn.execute("DELETE FROM workspace_runs WHERE run_id = ?", (run_id,))
            self._sync_conn.commit()
        return True

    def delete_workspace(self, workspace_id: str) -> list[str]:
        """Deletes all runs and LangGraph checkpoints belonging to workspace_id."""
        with self._lock:
            self._sync_conn.execute("INSERT INTO workspace_revocations VALUES(?) ON CONFLICT DO NOTHING", (workspace_id,))
            self._sync_conn.execute("INSERT INTO revoked_threads SELECT thread_id FROM workspace_runs WHERE workspace_id=? ON CONFLICT DO NOTHING", (workspace_id,))
            self._sync_conn.commit()
        runs = self.list_workspace_runs(workspace_id)
        deleted_run_ids: list[str] = []
        for run in runs:
            self.delete_thread(run["thread_id"])
            deleted_run_ids.append(run["run_id"])
        with self._lock:
            self._sync_conn.execute(
                "DELETE FROM workspace_runs WHERE workspace_id = ?",
                (workspace_id,),
            )
            self._sync_conn.commit()
        return deleted_run_ids

    # ------------------------------------------------------------------
    # BaseCheckpointSaver Sync API
    # ------------------------------------------------------------------
    def get_tuple(self, config) -> CheckpointTuple | None:
        with self._lock:
            return self._sync_saver.get_tuple(config)

    def list(self, config, *, filter=None, before=None, limit=None):
        with self._lock:
            yield from self._sync_saver.list(config, filter=filter, before=before, limit=limit)

    def put(self, config, checkpoint, metadata, new_versions):
        with self._lock:
            return self._sync_saver.put(config, checkpoint, metadata, new_versions)

    def put_writes(self, config, writes, task_id, task_path=""):
        with self._lock:
            return self._sync_saver.put_writes(config, writes, task_id, task_path)

    def delete_thread(self, thread_id: str) -> None:
        with self._lock:
            self._sync_saver.delete_thread(thread_id)

    def get_next_version(self, current: str | None, channel: None) -> str:
        return self._sync_saver.get_next_version(current, channel)

    # ------------------------------------------------------------------
    # BaseCheckpointSaver Async API
    # ------------------------------------------------------------------
    async def aget_tuple(self, config) -> CheckpointTuple | None:
        saver = await self._get_async_saver()
        return await saver.aget_tuple(config)

    async def alist(self, config, *, filter=None, before=None, limit=None):
        saver = await self._get_async_saver()
        async for item in saver.alist(config, filter=filter, before=before, limit=limit):
            yield item

    async def aput(self, config, checkpoint, metadata, new_versions):
        saver = await self._get_async_saver()
        return await saver.aput(config, checkpoint, metadata, new_versions)

    async def aput_writes(self, config, writes, task_id, task_path=""):
        saver = await self._get_async_saver()
        return await saver.aput_writes(config, writes, task_id, task_path)

    async def adelete_thread(self, thread_id: str) -> None:
        saver = await self._get_async_saver()
        await saver.adelete_thread(thread_id)
