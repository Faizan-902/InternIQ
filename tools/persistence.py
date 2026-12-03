"""
Persistence Backends and Durable LangGraph Checkpointer
Owner: Sadiqua Parween (Team HumanBot)
Specification: Technical Report Section 7, Table 6, Hosted Data Boundary

Provides:
- SQLiteBackend: Local transactional SQLite persistence (with BEGIN IMMEDIATE).
- NeonPostgresBackend: Production PostgreSQL / Neon Serverless HTTP SQL adapter
  using DATABASE_URL over HTTPS without requiring native C drivers.
- TrackerCheckpointSaver: Durable LangGraph BaseCheckpointSaver backed by the
  configured SQLite or Neon persistence backend so workflow runs and approval
  interrupts survive backend restarts.
"""

from __future__ import annotations

import base64
import json
import os
import re
import sqlite3
import threading
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from typing import Any
from urllib.parse import urlparse

import httpx
from langchain_core.runnables import RunnableConfig
from langgraph.checkpoint.base import (
    BaseCheckpointSaver,
    ChannelVersions,
    Checkpoint,
    CheckpointMetadata,
    CheckpointTuple,
    WRITES_IDX_MAP,
    get_checkpoint_id,
    get_checkpoint_metadata,
)

from tools.checkpoint_serde import checkpoint_serializer


def _convert_qmarks_to_pg(sql: str) -> str:
    """Converts SQLite '?' placeholders outside single-quoted literals into Postgres '$1, $2, ...'."""
    out: list[str] = []
    idx = 1
    in_single = False
    i = 0
    while i < len(sql):
        ch = sql[i]
        if ch == "'":
            in_single = not in_single
            out.append(ch)
        elif ch == "?" and not in_single:
            out.append(f"${idx}")
            idx += 1
        else:
            out.append(ch)
        i += 1
    return "".join(out)


class SQLiteBackend:
    """Thread-safe local SQLite persistence backend."""

    dialect = "sqlite"

    def __init__(self, db_path: str = "interniq.db"):
        self.db_path = db_path
        self._lock = threading.RLock()

    def connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        return conn

    @contextmanager
    def transaction(self) -> Iterator[sqlite3.Connection]:
        with self._lock:
            conn = self.connect()
            try:
                conn.execute("BEGIN IMMEDIATE")
                yield conn
                conn.commit()
            except Exception as exc:
                conn.rollback()
                if isinstance(exc, sqlite3.IntegrityError) and str(exc) == "workspace_closed":
                    from tools.workspace_lifecycle import WorkspaceClosed
                    raise WorkspaceClosed("workspace_closed") from exc
                raise
            finally:
                conn.close()

    def execute(self, sql: str, params: tuple[Any, ...] = ()) -> int:
        with self.transaction() as conn:
            cur = conn.execute(sql, params)
            return cur.rowcount

    def fetchone(self, sql: str, params: tuple[Any, ...] = ()) -> dict[str, Any] | None:
        with self._lock:
            conn = self.connect()
            try:
                row = conn.execute(sql, params).fetchone()
                return dict(row) if row is not None else None
            finally:
                conn.close()

    def fetchall(self, sql: str, params: tuple[Any, ...] = ()) -> list[dict[str, Any]]:
        with self._lock:
            conn = self.connect()
            try:
                rows = conn.execute(sql, params).fetchall()
                return [dict(r) for r in rows]
            finally:
                conn.close()

    def table_columns(self, table_name: str) -> set[str]:
        if not re.fullmatch(r"[a-zA-Z_][a-zA-Z0-9_]*", table_name):
            raise ValueError(f"Unsafe table name: {table_name}")
        with self._lock:
            conn = self.connect()
            try:
                rows = conn.execute(f"PRAGMA table_info({table_name})").fetchall()
                return {row[1] for row in rows}
            finally:
                conn.close()


class _NeonTransactionSession:
    """Collects queries inside a transaction and commits them atomically via Neon HTTP /sql."""

    def __init__(self, backend: NeonPostgresBackend):
        self.backend = backend
        self._queries: list[tuple[str, tuple[Any, ...]]] = []

    def execute(self, sql: str, params: tuple[Any, ...] = ()) -> _NeonQueryProxy:
        # Handle immediate read-after-write queries or queue writes
        stripped = sql.strip().upper()
        if stripped.startswith("SELECT"):
            # Flush pending writes first so SELECT observes them if needed
            if self._queries:
                self.flush()
            rows = self.backend.fetchall(sql, params)
            return _NeonQueryProxy(rows)
        self._queries.append((sql, params))
        return _NeonQueryProxy([])

    def flush(self) -> None:
        if not self._queries:
            return
        self.backend._execute_batch(self._queries)
        self._queries.clear()


class _NeonQueryProxy:
    def __init__(self, rows: list[dict[str, Any]]):
        self._rows = rows
        self.rowcount = len(rows)

    def fetchone(self) -> dict[str, Any] | None:
        return self._rows[0] if self._rows else None

    def fetchall(self) -> list[dict[str, Any]]:
        return list(self._rows)


class NeonPostgresBackend:
    """
    Production PostgreSQL / Neon Serverless HTTP SQL adapter.
    Executes parameterized SQL against Neon's HTTPS SQL endpoint using DATABASE_URL.
    Supports an optional `client` (httpx.Client) for deterministic unit testing.
    """

    dialect = "postgres"

    def __init__(
        self,
        database_url: str,
        *,
        client: httpx.Client | None = None,
        timeout: float = 10.0,
    ):
        if not database_url:
            raise ValueError("DATABASE_URL is required for NeonPostgresBackend.")
        parsed = urlparse(database_url)
        if not parsed.hostname:
            raise ValueError("Invalid DATABASE_URL: missing hostname.")
        self.database_url = database_url
        self.endpoint = f"https://{parsed.hostname}/sql"
        self._client = client
        self.timeout = timeout
        self._lock = threading.RLock()

    def _headers(self) -> dict[str, str]:
        return {
            "Neon-Connection-String": self.database_url,
            "Content-Type": "application/json",
            "Accept": "application/json",
        }

    def _post_sql(self, payload: dict[str, Any]) -> dict[str, Any]:
        owns_client = self._client is None
        http_client = self._client or httpx.Client(timeout=self.timeout)
        try:
            resp = http_client.post(self.endpoint, headers=self._headers(), json=payload)
            if resp.status_code >= 400:
                try:
                    error = resp.json()
                except ValueError:
                    error = {}
                if isinstance(error, dict) and error.get("message") == "workspace_closed":
                    from tools.workspace_lifecycle import WorkspaceClosed
                    raise WorkspaceClosed("workspace_closed")
            resp.raise_for_status()
            data = resp.json()
            if isinstance(data, dict) and data.get("message") == "workspace_closed":
                from tools.workspace_lifecycle import WorkspaceClosed
                raise WorkspaceClosed("workspace_closed")
            if isinstance(data, dict) and data.get("message") and data.get("code"):
                code = str(data.get("code", ""))
                safe_code = code if re.fullmatch(r"[A-Z0-9]{5}", code) else "unknown"
                raise RuntimeError(f"Neon SQL operation failed ({safe_code})")
            return data
        finally:
            if owns_client:
                http_client.close()

    def _execute_single(self, sql: str, params: tuple[Any, ...] = ()) -> tuple[list[dict[str, Any]], int]:
        pg_sql = _convert_qmarks_to_pg(sql)
        data = self._post_sql({"query": pg_sql, "params": list(params)})
        rows = data.get("rows", []) if isinstance(data, dict) else []
        row_count = data.get("rowCount", len(rows)) if isinstance(data, dict) else len(rows)
        return [dict(r) for r in rows], int(row_count or 0)

    def _execute_batch(self, queries: list[tuple[str, tuple[Any, ...]]]) -> None:
        if not queries:
            return
        payload = {
            "queries": [
                {"query": _convert_qmarks_to_pg(sql), "params": list(params)}
                for sql, params in queries
            ]
        }
        self._post_sql(payload)

    @contextmanager
    def transaction(self) -> Iterator[_NeonTransactionSession]:
        with self._lock:
            session = _NeonTransactionSession(self)
            yield session
            session.flush()

    def execute(self, sql: str, params: tuple[Any, ...] = ()) -> int:
        with self._lock:
            _, count = self._execute_single(sql, params)
            return count

    def fetchone(self, sql: str, params: tuple[Any, ...] = ()) -> dict[str, Any] | None:
        with self._lock:
            rows, _ = self._execute_single(sql, params)
            return rows[0] if rows else None

    def fetchall(self, sql: str, params: tuple[Any, ...] = ()) -> list[dict[str, Any]]:
        with self._lock:
            rows, _ = self._execute_single(sql, params)
            return rows

    def table_columns(self, table_name: str) -> set[str]:
        rows = self.fetchall(
            "SELECT column_name FROM information_schema.columns WHERE table_name = ?",
            (table_name,),
        )
        return {row["column_name"] for row in rows}


def create_persistence_backend(
    db_path: str = "interniq.db",
    database_url: str | None = None,
) -> SQLiteBackend | NeonPostgresBackend:
    """
    Factory selecting NeonPostgresBackend when `database_url` (or
    INTERNIQ_DATABASE_URL / DATABASE_URL) is configured, preserving
    SQLiteBackend for local usage.
    """
    resolved_url = (
        database_url
        or os.environ.get("INTERNIQ_DATABASE_URL")
        or os.environ.get("DATABASE_URL")
        or None
    )
    if resolved_url and resolved_url.startswith(("postgres://", "postgresql://")):
        return NeonPostgresBackend(resolved_url)
    return SQLiteBackend(db_path=db_path)


# =============================================================================
# Durable LangGraph Checkpointer (Survives Backend Restarts)
# =============================================================================


def _encode_typed_blob(typed_pair: tuple[str, bytes]) -> tuple[str, str]:
    type_tag, raw_bytes = typed_pair
    return type_tag, base64.b64encode(raw_bytes).decode("ascii")


def _decode_typed_blob(type_tag: str, b64_payload: str) -> tuple[str, bytes]:
    return type_tag, base64.b64decode(b64_payload.encode("ascii"))


class TrackerCheckpointSaver(BaseCheckpointSaver[str]):
    """
    Durable LangGraph BaseCheckpointSaver persisted in the same SQLite or Neon
    database as ApplicationTracker so runs and interrupts survive restarts.
    """

    def __init__(self, backend: SQLiteBackend | NeonPostgresBackend):
        super().__init__(serde=checkpoint_serializer())
        self.backend = backend
        self._init_tables()

    def _init_tables(self) -> None:
        with self.backend.transaction() as conn:
            conn.execute("""
                CREATE TABLE IF NOT EXISTS lg_checkpoints (
                    thread_id TEXT NOT NULL,
                    checkpoint_ns TEXT NOT NULL DEFAULT '',
                    checkpoint_id TEXT NOT NULL,
                    parent_checkpoint_id TEXT,
                    checkpoint_type TEXT NOT NULL,
                    checkpoint_b64 TEXT NOT NULL,
                    metadata_type TEXT NOT NULL,
                    metadata_b64 TEXT NOT NULL,
                    PRIMARY KEY (thread_id, checkpoint_ns, checkpoint_id)
                )
            """)
            conn.execute("""
                CREATE TABLE IF NOT EXISTS lg_checkpoint_blobs (
                    thread_id TEXT NOT NULL,
                    checkpoint_ns TEXT NOT NULL DEFAULT '',
                    channel TEXT NOT NULL,
                    version TEXT NOT NULL,
                    blob_type TEXT NOT NULL,
                    blob_b64 TEXT NOT NULL,
                    PRIMARY KEY (thread_id, checkpoint_ns, channel, version)
                )
            """)
            conn.execute("""
                CREATE TABLE IF NOT EXISTS lg_checkpoint_writes (
                    thread_id TEXT NOT NULL,
                    checkpoint_ns TEXT NOT NULL DEFAULT '',
                    checkpoint_id TEXT NOT NULL,
                    task_id TEXT NOT NULL,
                    idx INTEGER NOT NULL,
                    channel TEXT NOT NULL,
                    write_type TEXT NOT NULL,
                    write_b64 TEXT NOT NULL,
                    task_path TEXT NOT NULL DEFAULT '',
                    PRIMARY KEY (thread_id, checkpoint_ns, checkpoint_id, task_id, idx)
                )
            """)

        from tools.workspace_lifecycle import install_checkpoint_guards
        install_checkpoint_guards(self.backend, ("lg_checkpoints", "lg_checkpoint_blobs", "lg_checkpoint_writes"))

    def _load_blobs(
        self, thread_id: str, checkpoint_ns: str, channel_versions: ChannelVersions
    ) -> dict[str, Any]:
        values: dict[str, Any] = {}
        for channel, version in channel_versions.items():
            row = self.backend.fetchone(
                """
                SELECT blob_type, blob_b64 FROM lg_checkpoint_blobs
                WHERE thread_id = ? AND checkpoint_ns = ? AND channel = ? AND version = ?
                """,
                (thread_id, checkpoint_ns, channel, str(version)),
            )
            if row and row["blob_type"] != "empty":
                values[channel] = self.serde.loads_typed(
                    _decode_typed_blob(row["blob_type"], row["blob_b64"])
                )
        return values

    def _load_writes(
        self, thread_id: str, checkpoint_ns: str, checkpoint_id: str
    ) -> list[tuple[str, str, Any]]:
        rows = self.backend.fetchall(
            """
            SELECT task_id, channel, write_type, write_b64
            FROM lg_checkpoint_writes
            WHERE thread_id = ? AND checkpoint_ns = ? AND checkpoint_id = ?
            ORDER BY task_id ASC, idx ASC
            """,
            (thread_id, checkpoint_ns, checkpoint_id),
        )
        return [
            (
                r["task_id"],
                r["channel"],
                self.serde.loads_typed(_decode_typed_blob(r["write_type"], r["write_b64"])),
            )
            for r in rows
        ]

    def get_tuple(self, config: RunnableConfig) -> CheckpointTuple | None:
        thread_id = str(config["configurable"]["thread_id"])
        checkpoint_ns = str(config["configurable"].get("checkpoint_ns", ""))
        checkpoint_id = get_checkpoint_id(config)

        if checkpoint_id:
            row = self.backend.fetchone(
                """
                SELECT * FROM lg_checkpoints
                WHERE thread_id = ? AND checkpoint_ns = ? AND checkpoint_id = ?
                """,
                (thread_id, checkpoint_ns, checkpoint_id),
            )
        else:
            row = self.backend.fetchone(
                """
                SELECT * FROM lg_checkpoints
                WHERE thread_id = ? AND checkpoint_ns = ?
                ORDER BY checkpoint_id DESC LIMIT 1
                """,
                (thread_id, checkpoint_ns),
            )

        if not row:
            return None

        cid = row["checkpoint_id"]
        checkpoint_: Checkpoint = self.serde.loads_typed(
            _decode_typed_blob(row["checkpoint_type"], row["checkpoint_b64"])
        )
        metadata: CheckpointMetadata = self.serde.loads_typed(
            _decode_typed_blob(row["metadata_type"], row["metadata_b64"])
        )
        parent_id = row["parent_checkpoint_id"]
        return CheckpointTuple(
            config={
                "configurable": {
                    "thread_id": thread_id,
                    "checkpoint_ns": checkpoint_ns,
                    "checkpoint_id": cid,
                }
            },
            checkpoint={
                **checkpoint_,
                "channel_values": self._load_blobs(
                    thread_id, checkpoint_ns, checkpoint_["channel_versions"]
                ),
            },
            metadata=metadata,
            pending_writes=self._load_writes(thread_id, checkpoint_ns, cid),
            parent_config=(
                {
                    "configurable": {
                        "thread_id": thread_id,
                        "checkpoint_ns": checkpoint_ns,
                        "checkpoint_id": parent_id,
                    }
                }
                if parent_id
                else None
            ),
        )

    def put(
        self,
        config: RunnableConfig,
        checkpoint: Checkpoint,
        metadata: CheckpointMetadata,
        new_versions: ChannelVersions,
    ) -> RunnableConfig:
        c = checkpoint.copy()
        thread_id = str(config["configurable"]["thread_id"])
        checkpoint_ns = str(config["configurable"].get("checkpoint_ns", ""))
        values: dict[str, Any] = c.pop("channel_values")  # type: ignore[misc]

        ckpt_type, ckpt_b64 = _encode_typed_blob(self.serde.dumps_typed(c))
        meta_type, meta_b64 = _encode_typed_blob(
            self.serde.dumps_typed(get_checkpoint_metadata(config, metadata))
        )
        parent_id = config["configurable"].get("checkpoint_id")

        with self.backend.transaction() as conn:
            for k, v in new_versions.items():
                if k in values:
                    b_type, b_b64 = _encode_typed_blob(self.serde.dumps_typed(values[k]))
                else:
                    b_type, b_b64 = "empty", ""
                conn.execute(
                    """
                    INSERT INTO lg_checkpoint_blobs
                    (thread_id, checkpoint_ns, channel, version, blob_type, blob_b64)
                    VALUES (?, ?, ?, ?, ?, ?)
                    ON CONFLICT(thread_id, checkpoint_ns, channel, version) DO UPDATE SET
                    blob_type=excluded.blob_type, blob_b64=excluded.blob_b64
                    """,
                    (thread_id, checkpoint_ns, k, str(v), b_type, b_b64),
                )

            conn.execute(
                """
                INSERT INTO lg_checkpoints
                (thread_id, checkpoint_ns, checkpoint_id, parent_checkpoint_id,
                 checkpoint_type, checkpoint_b64, metadata_type, metadata_b64)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(thread_id, checkpoint_ns, checkpoint_id) DO UPDATE SET
                parent_checkpoint_id=excluded.parent_checkpoint_id,
                checkpoint_type=excluded.checkpoint_type,
                checkpoint_b64=excluded.checkpoint_b64,
                metadata_type=excluded.metadata_type,
                metadata_b64=excluded.metadata_b64
                """,
                (
                    thread_id,
                    checkpoint_ns,
                    checkpoint["id"],
                    parent_id,
                    ckpt_type,
                    ckpt_b64,
                    meta_type,
                    meta_b64,
                ),
            )

        return {
            "configurable": {
                "thread_id": thread_id,
                "checkpoint_ns": checkpoint_ns,
                "checkpoint_id": checkpoint["id"],
            }
        }

    def put_writes(
        self,
        config: RunnableConfig,
        writes: Sequence[tuple[str, Any]],
        task_id: str,
        task_path: str = "",
    ) -> None:
        thread_id = str(config["configurable"]["thread_id"])
        checkpoint_ns = str(config["configurable"].get("checkpoint_ns", ""))
        checkpoint_id = str(config["configurable"]["checkpoint_id"])

        with self.backend.transaction() as conn:
            for idx, (channel, val) in enumerate(writes):
                write_idx = WRITES_IDX_MAP.get(channel, idx)
                w_type, w_b64 = _encode_typed_blob(self.serde.dumps_typed(val))
                if write_idx >= 0:
                    conn.execute(
                        """
                        INSERT INTO lg_checkpoint_writes
                        (thread_id, checkpoint_ns, checkpoint_id, task_id, idx, channel, write_type, write_b64, task_path)
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                        ON CONFLICT(thread_id, checkpoint_ns, checkpoint_id, task_id, idx) DO NOTHING
                        """,
                        (thread_id, checkpoint_ns, checkpoint_id, task_id, write_idx, channel, w_type, w_b64, task_path),
                    )
                else:
                    conn.execute(
                        """
                        INSERT INTO lg_checkpoint_writes
                        (thread_id, checkpoint_ns, checkpoint_id, task_id, idx, channel, write_type, write_b64, task_path)
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                        ON CONFLICT(thread_id, checkpoint_ns, checkpoint_id, task_id, idx) DO UPDATE SET
                        channel=excluded.channel, write_type=excluded.write_type, write_b64=excluded.write_b64
                        """,
                        (thread_id, checkpoint_ns, checkpoint_id, task_id, write_idx, channel, w_type, w_b64, task_path),
                    )

    def list(
        self,
        config: RunnableConfig | None,
        *,
        filter: dict[str, Any] | None = None,
        before: RunnableConfig | None = None,
        limit: int | None = None,
    ) -> Iterator[CheckpointTuple]:
        if config is not None:
            thread_id = str(config["configurable"]["thread_id"])
            rows = self.backend.fetchall(
                "SELECT * FROM lg_checkpoints WHERE thread_id = ? ORDER BY checkpoint_id DESC",
                (thread_id,),
            )
        else:
            rows = self.backend.fetchall(
                "SELECT * FROM lg_checkpoints ORDER BY checkpoint_id DESC"
            )

        before_id = get_checkpoint_id(before) if before else None
        remaining = limit
        for row in rows:
            cid = row["checkpoint_id"]
            if before_id and cid >= before_id:
                continue
            metadata = self.serde.loads_typed(
                _decode_typed_blob(row["metadata_type"], row["metadata_b64"])
            )
            if filter and not all(metadata.get(k) == v for k, v in filter.items()):
                continue
            if remaining is not None:
                if remaining <= 0:
                    break
                remaining -= 1

            checkpoint_ = self.serde.loads_typed(
                _decode_typed_blob(row["checkpoint_type"], row["checkpoint_b64"])
            )
            parent_id = row["parent_checkpoint_id"]
            yield CheckpointTuple(
                config={
                    "configurable": {
                        "thread_id": row["thread_id"],
                        "checkpoint_ns": row["checkpoint_ns"],
                        "checkpoint_id": cid,
                    }
                },
                checkpoint={
                    **checkpoint_,
                    "channel_values": self._load_blobs(
                        row["thread_id"], row["checkpoint_ns"], checkpoint_["channel_versions"]
                    ),
                },
                metadata=metadata,
                pending_writes=self._load_writes(row["thread_id"], row["checkpoint_ns"], cid),
                parent_config=(
                    {
                        "configurable": {
                            "thread_id": row["thread_id"],
                            "checkpoint_ns": row["checkpoint_ns"],
                            "checkpoint_id": parent_id,
                        }
                    }
                    if parent_id
                    else None
                ),
            )

    def delete_thread(self, thread_id: str) -> None:
        with self.backend.transaction() as conn:
            conn.execute("DELETE FROM lg_checkpoints WHERE thread_id = ?", (thread_id,))
            conn.execute("DELETE FROM lg_checkpoint_blobs WHERE thread_id = ?", (thread_id,))
            conn.execute("DELETE FROM lg_checkpoint_writes WHERE thread_id = ?", (thread_id,))

    async def aget_tuple(self, config: RunnableConfig) -> CheckpointTuple | None:
        return self.get_tuple(config)

    async def aput(
        self,
        config: RunnableConfig,
        checkpoint: Checkpoint,
        metadata: CheckpointMetadata,
        new_versions: ChannelVersions,
    ) -> RunnableConfig:
        return self.put(config, checkpoint, metadata, new_versions)

    async def aput_writes(
        self,
        config: RunnableConfig,
        writes: Sequence[tuple[str, Any]],
        task_id: str,
        task_path: str = "",
    ) -> None:
        self.put_writes(config, writes, task_id, task_path)

    async def alist(
        self,
        config: RunnableConfig | None,
        *,
        filter: dict[str, Any] | None = None,
        before: RunnableConfig | None = None,
        limit: int | None = None,
    ):
        for item in self.list(config, filter=filter, before=before, limit=limit):
            yield item

    async def adelete_thread(self, thread_id: str) -> None:
        self.delete_thread(thread_id)
