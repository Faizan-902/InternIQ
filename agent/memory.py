"""
Three-Layer Agent Memory Architecture
Owner: Samriddhi Raj (Team HumanBot)
Domain: Agent Core & Interface

Implements Section 7.1 & Table 6 of InternIQ Technical Report:
1. Profile Memory: Parsed education, skills, projects, and atomic verified facts with provenance.
2. Episodic Memory: Search constraints, saved/applied roles, and student ranking feedback.
3. Run Working State: Short-lived intermediate plan, observations, and scratchpad variables.
"""

import hashlib
import json
import os
import tempfile
import threading
import time
from contextlib import contextmanager
from functools import wraps
from pathlib import Path
from typing import Any

# Initialize native limits before importing FAISS or NumPy.
from tools.numerics import native_thread_limit

import faiss
import numpy as np

from tools.schemas import Listing, Preference, Profile, TrackerEventType
from tools.tracker import ApplicationTracker
from tools.ranker import EMBEDDING_MODEL_NAME, EMBEDDING_MODEL_REVISION, _get_embedding_model
from tools.runtime import production_mode
from tools.workspace_lifecycle import require_open_workspace, ensure_open_workspace


LISTING_EMBEDDING_IDENTITY = f"{EMBEDDING_MODEL_NAME}@{EMBEDDING_MODEL_REVISION}:whitespace-cap12000-v1:normalized-float32:384"


def serialized_vector_write(method):
    @wraps(method)
    def wrapped(self, *args, **kwargs):
        with self._write_lock():
            return method(self, *args, **kwargs)
    return wrapped


def compute_text_embedding(text: str) -> np.ndarray:
    """Pinned local MiniLM; never substitute hashed tokens for semantic vectors.

    https://www.sbert.net/docs/package_reference/sentence_transformer/model.html
    Normalized vectors with FAISS inner product produce cosine similarity:
    https://github.com/facebookresearch/faiss/wiki/MetricType-and-distances
    """
    model = _get_embedding_model()
    if model is None:
        raise RuntimeError("Pinned semantic memory model is unavailable")
    vec = np.asarray(model.encode(
        " ".join((text or "").split())[:12000], normalize_embeddings=True,
        convert_to_numpy=True, show_progress_bar=False,
    ), dtype=np.float32).reshape(-1)
    if vec.shape != (384,) or not np.all(np.isfinite(vec)):
        raise ValueError("Invalid semantic memory embedding")
    return vec


class VectorMemoryIndex:
    """
    FAISS-backed vector store (IndexFlatIP over unit vectors == cosine similarity)
    with source-ID mapping, metadata, user scoping, optional disk persistence,
    and verified deletion/compaction lifecycle support.
    """

    def __init__(self, dimension: int | None = None, index_path: str | None = None,
                 embedding_identity: str | None = None, write_guard=None):
        self.write_guard = write_guard
        self._mutation_lock = threading.RLock()
        self._write_depth = 0
        self.embedding_identity = embedding_identity
        self._snapshot_signature = None
        self.dimension: int | None = dimension
        self.index_path: str | None = index_path
        self._index: faiss.IndexFlatIP | None = (
            faiss.IndexFlatIP(dimension) if dimension is not None and dimension > 0 else None
        )
        self._docs: dict[str, dict[str, Any]] = {}
        self._idx_to_id: list[str] = []
        self._deleted_ids: set[str] = set()
        if self.index_path:
            self._load_from_disk()

    def _meta_path(self) -> Path:
        return Path(f"{self.index_path}.meta.json")

    @contextmanager
    def _write_lock(self):
        # Advisory lock coordinates this application's API/worker processes on
        # one shared local filesystem. It is not multi-host object-store locking.
        with self._mutation_lock:
            faiss.omp_set_num_threads(native_thread_limit())
            handle = None
            if self._write_depth == 0 and self.index_path:
                import fcntl
                lock_path = Path(f"{self.index_path}.lock")
                lock_path.parent.mkdir(parents=True, exist_ok=True)
                handle = lock_path.open("a")
                try:
                    fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
                except BaseException:
                    handle.close()
                    raise
            self._write_depth += 1
            try:
                yield
            finally:
                self._write_depth -= 1
                if handle is not None:
                    handle.close()

    @serialized_vector_write
    def _save_to_disk(self) -> None:
        if not self.index_path or self._index is None:
            return
        idx_file = Path(self.index_path)
        idx_file.parent.mkdir(parents=True, exist_ok=True)
        # Metadata below is the canonical semantic snapshot. Binary FAISS is a
        # derived cache; semantic reload rebuilds from the committed vectors.
        faiss.write_index(self._index, str(idx_file))
        serializable_docs = {
            doc_id: {
                "doc_id": doc_id,
                "vector": item["vector"].tolist(),
                "metadata": item["metadata"],
            }
            for doc_id, item in self._docs.items()
        }
        snapshot = json.dumps(
                {
                    "dimension": self.dimension,
                    "embedding_identity": self.embedding_identity,
                    "idx_to_id": self._idx_to_id,
                    "deleted_ids": sorted(self._deleted_ids),
                    "docs": serializable_docs,
                }, allow_nan=False,
            )
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=idx_file.parent,
                                         prefix=".memory-meta-", delete=False) as handle:
            temporary = Path(handle.name)
            try:
                handle.write(snapshot)
                handle.flush()
                os.fsync(handle.fileno())
                info = os.fstat(handle.fileno())
                signature = (info.st_ino, info.st_mtime_ns, info.st_size)
            except BaseException:
                temporary.unlink(missing_ok=True)
                raise
        try:
            os.replace(temporary, self._meta_path())
            self._snapshot_signature = signature
        finally:
            temporary.unlink(missing_ok=True)

    def _load_from_disk(self) -> None:
        if not self.index_path:
            return
        idx_file = Path(self.index_path)
        meta_file = self._meta_path()
        if self.embedding_identity is not None and meta_file.exists():
            # One atomically committed JSON snapshot prevents vector/ID joins
            # from mixing generations if a crash interrupts the binary write.
            try:
                with meta_file.open(encoding="utf-8") as handle:
                    meta = json.load(handle)
                    info = os.fstat(handle.fileno())
                    signature = (info.st_ino, info.st_mtime_ns, info.st_size)
                if meta.get("embedding_identity") != self.embedding_identity:
                    raise ValueError("Model identity changed")
                if meta.get("dimension") != 384:
                    raise ValueError("Invalid semantic dimension")
                deleted = set(meta.get("deleted_ids", []))
                docs = {}
                for doc_id, item in meta["docs"].items():
                    if doc_id in deleted:
                        continue
                    vec = np.asarray(item["vector"], dtype=np.float32)
                    metadata = item["metadata"]
                    if (vec.shape != (384,) or not np.all(np.isfinite(vec))
                            or metadata.get("embedding_identity") != self.embedding_identity
                            or not metadata.get("user_scope") or not metadata.get("listing_id")):
                        raise ValueError("Invalid semantic vector record")
                    docs[doc_id] = {"doc_id": doc_id, "vector": vec, "metadata": metadata}
                self.dimension = 384
                self._docs = docs
                self._deleted_ids.clear()
                self._idx_to_id = list(docs)
                self._index = faiss.IndexFlatIP(384)
                if docs:
                    self._index.add(np.vstack([item["vector"] for item in docs.values()]).astype(np.float32))
                self._snapshot_signature = signature
                return
            except Exception as exc:
                raise ValueError("Semantic memory cache could not be loaded; rebuild required") from exc
        if idx_file.exists() and meta_file.exists():
            if self.embedding_identity is not None:
                identity = json.loads(meta_file.read_text(encoding="utf-8")).get("embedding_identity")
                if identity != self.embedding_identity:
                    raise ValueError("Listing memory model/preprocessing changed; explicit rebuild required")
            try:
                meta = json.loads(meta_file.read_text(encoding="utf-8"))
                self.dimension = meta.get("dimension")
                self._index = faiss.read_index(str(idx_file))
                self._idx_to_id = list(meta.get("idx_to_id", []))
                self._deleted_ids = set(meta.get("deleted_ids", []))
                self._docs = {
                    doc_id: {
                        "doc_id": doc_id,
                        "vector": np.array(item["vector"], dtype=np.float32),
                        "metadata": item.get("metadata", {}),
                    }
                    for doc_id, item in meta.get("docs", {}).items()
                }
                if self.embedding_identity is not None:
                    if (self.dimension != 384 or self._index.d != self.dimension
                            or self._index.ntotal != len(self._idx_to_id)
                            or any(item["vector"].shape != (384,)
                                   or not np.all(np.isfinite(item["vector"]))
                                   or item["metadata"].get("embedding_identity") != self.embedding_identity
                                   for item in self._docs.values())):
                        raise ValueError("Inconsistent semantic memory cache")
            except Exception as exc:
                if self.embedding_identity is not None:
                    raise ValueError("Semantic memory cache could not be loaded; rebuild required") from exc
                self._index = None
                self._docs.clear()
                self._idx_to_id.clear()
                self._deleted_ids.clear()

    def _refresh_semantic_snapshot(self):
        """Observe commits made by a separate API/worker process on shared disk.

        This prevents stale readers/deleters. It does not serialize concurrent
        mutations; maintenance/deletion must still coordinate with workers.
        """
        if self.embedding_identity is None or not self.index_path:
            return
        try:
            info = self._meta_path().stat()
        except FileNotFoundError:
            self._docs.clear()
            self._idx_to_id.clear()
            self._deleted_ids.clear()
            self._index = faiss.IndexFlatIP(self.dimension or 384)
            self._snapshot_signature = None
            return
        signature = (info.st_ino, info.st_mtime_ns, info.st_size)
        if signature != self._snapshot_signature:
            self._load_from_disk()

    @serialized_vector_write
    def insert(
        self,
        doc_id: str,
        vector: list[float] | np.ndarray,
        metadata: dict[str, Any] | None = None,
        user_scope: str | None = None,
    ) -> None:
        self._refresh_semantic_snapshot()
        if not doc_id:
            raise ValueError("doc_id must be a non-empty string.")
        vec = np.array(vector, dtype=np.float32).reshape(-1)
        if vec.size == 0:
            raise ValueError("Vector cannot be empty.")
        if not np.all(np.isfinite(vec)):
            raise ValueError("Vector must contain only finite values.")
        if self.dimension is None:
            self.dimension = int(vec.size)
            self._index = faiss.IndexFlatIP(self.dimension)
        elif int(vec.size) != self.dimension:
            raise ValueError(f"Expected vector dimension {self.dimension}, got {vec.size}.")

        norm = float(np.linalg.norm(vec))
        if norm > 0:
            vec = vec / norm

        meta = dict(metadata or {})
        if user_scope:
            meta["user_scope"] = user_scope
        if self.write_guard is not None:
            self.write_guard(meta.get("user_scope"))

        # Mark prior index slot stale if overwriting existing doc_id
        if doc_id in self._docs:
            self._idx_to_id = [
                "__stale__" if known == doc_id else known for known in self._idx_to_id
            ]

        self._index.add(vec.reshape(1, -1))
        self._idx_to_id.append(doc_id)
        self._docs[doc_id] = {
            "doc_id": doc_id,
            "vector": vec,
            "metadata": meta,
        }
        self._deleted_ids.discard(doc_id)
        self._save_to_disk()

    @serialized_vector_write
    def search(
        self,
        query_vector: list[float] | np.ndarray,
        top_k: int = 5,
        user_scope: str | None = None,
    ) -> list[dict[str, Any]]:
        self._refresh_semantic_snapshot()
        if self._index is None or self._index.ntotal == 0 or not self._docs or top_k <= 0:
            return []
        q_vec = np.array(query_vector, dtype=np.float32).reshape(-1)
        if not np.all(np.isfinite(q_vec)):
            raise ValueError("Query vector must contain only finite values.")
        if int(q_vec.size) != self.dimension:
            raise ValueError(f"Expected query dimension {self.dimension}, got {q_vec.size}.")
        q_norm = float(np.linalg.norm(q_vec))
        if q_norm > 0:
            q_vec = q_vec / q_norm

        k_fetch = self._index.ntotal
        scores, indices = self._index.search(q_vec.reshape(1, -1), k_fetch)
        results: list[dict[str, Any]] = []
        seen: set[str] = set()
        for raw_score, idx in zip(scores[0], indices[0]):
            if idx < 0 or idx >= len(self._idx_to_id):
                continue
            doc_id = self._idx_to_id[idx]
            if doc_id == "__stale__" or doc_id in self._deleted_ids or doc_id in seen:
                continue
            item = self._docs.get(doc_id)
            if item is None:
                continue
            if user_scope and item["metadata"].get("user_scope") != user_scope:
                continue
            seen.add(doc_id)
            results.append({
                "doc_id": doc_id,
                "score": float(raw_score),
                "metadata": item["metadata"],
            })
            if len(results) >= top_k:
                break

        return results

    @serialized_vector_write
    def get(self, doc_id: str) -> dict[str, Any] | None:
        self._refresh_semantic_snapshot()
        if doc_id in self._deleted_ids or doc_id not in self._docs:
            return None
        return self._docs[doc_id]

    @serialized_vector_write
    def delete(self, doc_id: str) -> bool:
        self._refresh_semantic_snapshot()
        if doc_id in self._docs and doc_id not in self._deleted_ids:
            self._deleted_ids.add(doc_id)
            self._save_to_disk()
            return True
        return False

    @serialized_vector_write
    def delete_by_scope(self, user_scope: str) -> int:
        self._refresh_semantic_snapshot()
        removed = 0
        for doc_id, item in self._docs.items():
            if item["metadata"].get("user_scope") == user_scope and doc_id not in self._deleted_ids:
                self._deleted_ids.add(doc_id)
                removed += 1
        if removed:
            self.compact()
        return removed

    @serialized_vector_write
    def scopes(self) -> set[str]:
        """Return scoped cache ownership without exposing vectors or documents."""
        self._refresh_semantic_snapshot()
        return {str(item["metadata"]["user_scope"]) for item in self._docs.values()
                if item["metadata"].get("user_scope")}

    @serialized_vector_write
    def compact(self) -> int:
        if self._write_depth == 1:
            self._refresh_semantic_snapshot()
        removed_count = len(self._deleted_ids)
        for doc_id in list(self._deleted_ids):
            self._docs.pop(doc_id, None)
        self._deleted_ids.clear()
        self._idx_to_id = []
        if self.dimension is not None and self._docs:
            self._index = faiss.IndexFlatIP(self.dimension)
            ordered_ids = list(self._docs.keys())
            matrix = np.vstack([self._docs[doc_id]["vector"] for doc_id in ordered_ids]).astype(np.float32)
            self._index.add(matrix)
            self._idx_to_id = ordered_ids
        else:
            self._index = faiss.IndexFlatIP(self.dimension) if self.dimension else None
        self._save_to_disk()
        return removed_count

    @serialized_vector_write
    def count(self) -> int:
        self._refresh_semantic_snapshot()
        return len(self._docs) - len(self._deleted_ids)

    @serialized_vector_write
    def clear(self) -> None:
        self._docs.clear()
        self._deleted_ids.clear()
        self._idx_to_id.clear()
        self._index = faiss.IndexFlatIP(self.dimension) if self.dimension else None
        if self.index_path:
            for path in (Path(self.index_path), self._meta_path()):
                path.unlink(missing_ok=True)


class AgentMemoryManager:
    """
    Coordinates the 3-layer memory hierarchy:
    - Layer 1 (Profile Memory): In-memory profile with persistent SQLite backing.
    - Layer 2 (Episodic Memory): Search constraints, feedback, and past application history.
    - Layer 3 (Run Working State): Ephemeral scratchpad for active LangGraph execution runs.
    """

    def __init__(
        self,
        db_path: str = "interniq.db",
        tracker: ApplicationTracker | None = None,
        faiss_index_path: str | None = None,
    ):
        """
        Initializes the memory manager with dependency-injected ApplicationTracker
        and FAISS-backed VectorMemoryIndex.
        """
        self.tracker: ApplicationTracker = (
            tracker if tracker is not None else ApplicationTracker(db_path=db_path)
        )
        self.profile_memory: Profile | None = None
        self.preference_memory: Preference | None = None
        self.episodic_history: list[dict[str, Any]] = []
        self.run_scratchpad: dict[str, Any] = {}
        # Warm native Torch on the constructing thread before graph thread pools.
        self.embedding_model_ready = _get_embedding_model() is not None
        self.vector_index: VectorMemoryIndex = VectorMemoryIndex(index_path=faiss_index_path)
        # Legacy/generic vectors are never reinterpreted as MiniLM embeddings.
        # Preserve that store and include it in deletion alongside the new cache.
        self.listing_index = VectorMemoryIndex(
            dimension=384,
            index_path=f"{faiss_index_path}.semantic.bin" if faiss_index_path else None,
            embedding_identity=LISTING_EMBEDDING_IDENTITY,
            write_guard=lambda scope: ensure_open_workspace(self.tracker.backend, scope),
        )

    # =========================================================================
    # Layer 1: Profile Memory
    # =========================================================================

    def load_profile(
        self, profile_id: str, workspace_id: str | None = None
    ) -> Profile | None:
        """
        Loads a candidate profile from persistent storage by profile_id (and workspace_id).
        Updates the in-memory cache and returns the reconstructed Profile.
        """
        if not profile_id or not isinstance(profile_id, str):
            return None
        profile = self.tracker.get_profile(profile_id, workspace_id=workspace_id)
        if profile is not None:
            self.profile_memory = profile
        return profile

    def set_profile(
        self,
        profile: Profile,
        persist: bool = True,
        workspace_id: str | None = None,
    ) -> None:
        """
        Sets the in-memory profile and optionally persists it under workspace_id.
        Preserves backward compatibility with existing set_profile(profile) calls.
        """
        if not isinstance(profile, Profile):
            raise TypeError(f"Expected instance of Profile schema, got {type(profile).__name__}")
        self.profile_memory = profile
        if persist and self.tracker is not None:
            self.tracker.save_profile(profile, workspace_id=workspace_id)

    def get_profile(self) -> Profile | None:
        """Returns the currently active candidate profile from memory."""
        return self.profile_memory

    def set_preference(self, preference: Preference) -> None:
        """Sets the currently active candidate preference in memory."""
        if not isinstance(preference, Preference):
            raise TypeError(
                f"Expected instance of Preference schema, got {type(preference).__name__}"
            )
        self.preference_memory = preference

    def get_preference(self) -> Preference | None:
        """Returns the currently active candidate preference from memory."""
        return self.preference_memory

    # =========================================================================
    # Layer 2: Episodic Memory
    # =========================================================================

    def record_feedback(
        self,
        opportunity_id: str,
        label: str,
        reason: str | None = None,
        workspace_id: str | None = None,
    ) -> str:
        """
        Stores candidate ranking feedback (e.g., 'good_match', 'irrelevant')
        in persistence under workspace_id and appends it to episodic history.
        """
        if not opportunity_id or not label:
            raise ValueError("opportunity_id and label are required to record feedback.")

        feedback_id = self.tracker.save_feedback(
            opportunity_id=opportunity_id,
            label=label,
            reason=reason,
            workspace_id=workspace_id,
        )
        self.episodic_history.append(
            {
                "type": "feedback",
                "workspace_id": workspace_id or self.tracker.workspace_id,
                "feedback_id": feedback_id,
                "opportunity_id": opportunity_id,
                "label": label,
                "reason": reason,
            }
        )
        return feedback_id

    def get_past_application_ids(self, workspace_id: str | None = None) -> list[str]:
        """
        Retrieves the unique opportunity IDs for which the student has recorded
        an 'applied' lifecycle event in the target workspace.
        """
        events = self.tracker.get_events(workspace_id=workspace_id)
        applied_ids: list[str] = []
        seen = set()

        for ev in events:
            etype = ev.get("event_type")
            if etype in (
                TrackerEventType.APPLIED.value,
                TrackerEventType.APPLIED,
                "applied",
            ):
                opp_id = ev.get("opportunity_id")
                if opp_id and opp_id not in seen:
                    seen.add(opp_id)
                    applied_ids.append(opp_id)

        return applied_ids

    def record_episode(self, episode: dict[str, Any]) -> None:
        """
        Records an episodic execution event or intermediate search summary.
        Preserves backward compatibility with the existing skeleton.
        """
        if not isinstance(episode, dict):
            raise TypeError(f"Expected episode to be a dict, got {type(episode).__name__}")
        self.episodic_history.append(episode)

    # =========================================================================
    # Layer 3: Run Working State (Scratchpad)
    # =========================================================================

    def update_run_state(self, key: str, value: Any) -> None:
        """Sets a key-value pair in the active run scratchpad."""
        if not key or not isinstance(key, str):
            raise ValueError("Scratchpad key must be a non-empty string.")
        self.run_scratchpad[key] = value

    def get_run_state(self, key: str, default: Any = None) -> Any:
        """Retrieves a key from the active run scratchpad."""
        return self.run_scratchpad.get(key, default)

    def clear_run_state(self) -> None:
        """
        Clears all temporary variables from the run scratchpad.
        Preserves backward compatibility with the existing skeleton.
        """
        self.run_scratchpad.clear()

    # =========================================================================
    # Privacy & DPDP Compliance
    # =========================================================================

    def purge_all_data(
        self,
        checkpointer: Any = None,
        thread_ids: list[str] | None = None,
        workspace_id: str | None = None,
    ) -> int:
        """
        Erases application-managed local memory and scoped tracker records.
        External copies and backups outside this store are not covered here.
        Wipes in-memory state, scoped FAISS vectors, optional LangGraph checkpointer threads,
        and delegates to ApplicationTracker to wipe managed database tables for the workspace.
        Returns the count of erased tracker events.
        """
        if workspace_id is None:
            self.profile_memory = None
            self.preference_memory = None
            self.episodic_history.clear()
            self.run_scratchpad.clear()
            self.vector_index.clear()
            self.listing_index.clear()
        else:
            self.episodic_history = [
                ep
                for ep in self.episodic_history
                if not isinstance(ep, dict) or ep.get("workspace_id") != workspace_id
            ]
            self.delete_vector_scope(workspace_id)
        if checkpointer is not None:
            for tid in thread_ids or []:
                if hasattr(checkpointer, "delete_thread"):
                    checkpointer.delete_thread(tid)
        return self.tracker.delete_all_user_data(workspace_id=workspace_id)

    # =========================================================================
    # Vector Memory Index Delegation
    # =========================================================================

    def insert_vector(
        self,
        doc_id: str,
        vector: list[float] | np.ndarray,
        metadata: dict[str, Any] | None = None,
        user_scope: str | None = None,
    ) -> None:
        """Stores embedding vector with metadata and user scope."""
        self.vector_index.insert(doc_id, vector, metadata=metadata, user_scope=user_scope)

    def search_vectors(
        self,
        query_vector: list[float] | np.ndarray,
        top_k: int = 5,
        user_scope: str | None = None,
    ) -> list[dict[str, Any]]:
        """Retrieves top-k closest vectors by cosine similarity."""
        return self.vector_index.search(query_vector, top_k=top_k, user_scope=user_scope)

    def delete_vector(self, doc_id: str) -> bool:
        """Deletes a vector record by doc_id."""
        return self.vector_index.delete(doc_id)

    def delete_vector_scope(self, user_scope: str) -> int:
        """Deletes and compacts all vectors belonging to a specific user/workspace scope."""
        return (self.vector_index.delete_by_scope(user_scope)
                + self.listing_index.delete_by_scope(user_scope))

    def compact_vectors(self) -> int:
        """Compacts FAISS vector memory by removing tombstones."""
        return self.vector_index.compact() + self.listing_index.compact()

    def purge_closed_vector_scopes(self, batch_size: int = 128) -> int:
        """Remove this instance's caches revoked by another API/worker instance.

        Shared SQL tombstones block access immediately. Physical caches on other
        hosts are removed by their own periodic sweeps; this is not a global
        synchronous deletion acknowledgement. Missing ownership is discarded
        conservatively. A database failure leaves the cache unchanged and raises.
        """
        if isinstance(batch_size, bool) or not isinstance(batch_size, int) or not 1 <= batch_size <= 128:
            raise ValueError("Cache sweep batch must be between 1 and 128")
        scopes = sorted(self.vector_index.scopes() | self.listing_index.scopes())
        after = getattr(self, "_vector_sweep_after", "")
        page = [scope for scope in scopes if scope > after][:batch_size] or scopes[:batch_size]
        if not page:
            return 0
        placeholders = ",".join("?" for _ in page)
        rows = self.tracker.backend.fetchall(
            f"SELECT workspace_id,status,expires_at FROM workspace_lifecycle WHERE workspace_id IN ({placeholders})",
            tuple(page),
        )
        active = {row["workspace_id"] for row in rows
                  if row["status"] == "active" and float(row["expires_at"]) > time.time()}
        removed = sum(self.delete_vector_scope(scope) for scope in page if scope not in active)
        self._vector_sweep_after = page[-1]
        return removed

    def index_listings(
        self,
        listings: list[Listing],
        user_scope: str | None = None,
    ) -> int:
        """Embeds and indexes Listing objects into FAISS with scoped metadata."""
        if not user_scope:
            raise ValueError("Listing memory requires an explicit workspace scope")
        if _get_embedding_model() is None:
            if production_mode():
                raise RuntimeError("Pinned semantic memory model is unavailable")
            return 0
        count = 0
        for listing in listings:
            text = " ".join([
                listing.title,
                listing.organization,
                listing.description,
                *listing.required_skills,
                *listing.preferred_skills,
                *listing.locations,
            ])
            text_hash = hashlib.sha256(text.encode()).hexdigest()
            key = hashlib.sha256(json.dumps([user_scope, listing.listing_id]).encode()).hexdigest()
            existing = self.listing_index.get(key)
            if existing and existing["metadata"].get("text_sha256") == text_hash:
                metadata = dict(existing["metadata"])
                metadata.update(
                    source_id=listing.source_id, source_record_id=listing.source_record_id,
                    canonical_url=listing.canonical_url, retrieved_at=listing.retrieved_at.isoformat(),
                )
                self.listing_index.insert(key, existing["vector"], metadata, user_scope=user_scope)
                count += 1
                continue
            vec = compute_text_embedding(text)
            self.listing_index.insert(
                doc_id=key,
                vector=vec,
                metadata={
                    "listing_id": listing.listing_id,
                    "title": listing.title,
                    "organization": listing.organization,
                    "source_id": listing.source_id,
                    "source_record_id": listing.source_record_id,
                    "canonical_url": listing.canonical_url,
                    "retrieved_at": listing.retrieved_at.isoformat(),
                    "embedding_identity": LISTING_EMBEDDING_IDENTITY,
                    "text_sha256": text_hash,
                },
                user_scope=user_scope,
            )
            count += 1
        # Overwrites create stale flat-index slots; compact before returning.
        if self.listing_index._index.ntotal != self.listing_index.count():
            self.listing_index.compact()
        return count

    def retrieve_similar_listings(
        self,
        profile: Profile | None,
        preference: Preference | None = None,
        top_k: int = 10,
        user_scope: str | None = None,
    ) -> list[dict[str, Any]]:
        """Queries FAISS for top-k listing matches tailored to candidate profile and preferences."""
        if not user_scope:
            raise ValueError("Listing memory requires an explicit workspace scope")
        require_open_workspace(self.tracker.backend, user_scope)
        if _get_embedding_model() is None:
            if production_mode():
                raise RuntimeError("Pinned semantic memory model is unavailable")
            return []
        parts: list[str] = []
        if profile is not None:
            parts.extend(profile.skills)
            for proj in profile.projects:
                parts.append(proj.title)
                parts.extend(proj.skills_used)
        if preference is not None:
            parts.extend(preference.target_roles)
            parts.extend(preference.domains)
            parts.extend(preference.locations)
        query_vec = compute_text_embedding(" ".join(parts))
        matches = self.listing_index.search(query_vec, top_k=top_k, user_scope=user_scope)
        return [dict(item, index_doc_id=item["doc_id"], doc_id=item["metadata"]["listing_id"])
                for item in matches]

    def load_feedback(self, workspace_id: str | None = None) -> list[dict[str, Any]]:
        """Loads persisted feedback records from the tracker scoped by workspace_id."""
        persisted = self.tracker.get_feedback(workspace_id=workspace_id)
        if workspace_id is not None:
            # Never mix another workspace's cached episodic feedback into this workspace.
            return [
                {
                    "type": "feedback",
                    "workspace_id": workspace_id,
                    "feedback_id": row.get("feedback_id"),
                    "opportunity_id": row.get("opportunity_id"),
                    "label": row.get("label"),
                    "reason": row.get("reason"),
                }
                for row in persisted
            ]
        known_ids = {
            ep.get("feedback_id")
            for ep in self.episodic_history
            if isinstance(ep, dict) and ep.get("type") == "feedback"
        }
        for row in persisted:
            fb_id = row.get("feedback_id")
            if fb_id not in known_ids:
                self.episodic_history.append({
                    "type": "feedback",
                    "workspace_id": self.tracker.workspace_id,
                    "feedback_id": fb_id,
                    "opportunity_id": row.get("opportunity_id"),
                    "label": row.get("label"),
                    "reason": row.get("reason"),
                })
                known_ids.add(fb_id)
        return [
            ep for ep in self.episodic_history
            if isinstance(ep, dict) and ep.get("type") == "feedback"
        ]

    # =========================================================================
    # Versioned Feedback-Adjusted Weights (SR-04)
    # =========================================================================

    def compute_feedback_weights(
        self,
        base_weights: dict[str, float] | None = None,
        *,
        workspace_id: str | None = None,
    ) -> tuple[dict[str, float], str]:
        """
        Computes auditable, versioned ranking weights adjusted based on recorded student feedback.
        Only modifies factor weights if explicit feedback indicates preference shifts.
        Returns (normalized_weights, version_string).
        """
        default_base = {"skills": 0.35, "semantic_fit": 0.35, "preference_fit": 0.20, "deadline": 0.10}
        weights = dict(base_weights or default_base)

        feedback_records = self.load_feedback(workspace_id=workspace_id)
        if not feedback_records:
            return weights, "v1.0-default"

        # A correction replaces the earlier judgment for a role. Repeated clicks
        # must not amplify one opportunity's influence on the student's weights.
        latest = {record["opportunity_id"]: record for record in feedback_records}
        feedback_records = [latest[key] for key in sorted(latest)]

        # Tally signals from student feedback
        skill_boost = 0.0
        semantic_boost = 0.0

        for fb in feedback_records:
            label = fb.get("label", "")
            reason = (fb.get("reason") or "").lower()
            if label == "good_match":
                if "skill" in reason:
                    skill_boost += 0.02
                if "domain" in reason or "role" in reason:
                    semantic_boost += 0.02
            elif label in {"irrelevant", "poor_match"}:
                if "skill" in reason:
                    skill_boost += 0.03  # Candidate cares more about strict skills matching

        # Apply bounded adjustments
        weights["skills"] = min(0.60, max(0.10, weights["skills"] + skill_boost))
        weights["semantic_fit"] = min(0.60, max(0.10, weights["semantic_fit"] + semantic_boost))

        # Renormalize so weights sum to 1.0
        total = sum(weights.values())
        if total > 0:
            weights = {k: round(v / total, 4) for k, v in weights.items()}

        fingerprint = hashlib.sha256(json.dumps(
            [{"opportunity_id": f["opportunity_id"], "label": f.get("label"),
              "reason": f.get("reason")} for f in feedback_records],
            sort_keys=True, separators=(",", ":"),
        ).encode()).hexdigest()[:12]
        version = f"ranker_v2-feedback-v2-{len(feedback_records)}-{fingerprint}"
        return weights, version

    # =========================================================================
    # Pipeline Run Lifecycle Integration
    # =========================================================================

    def prepare_run(
        self,
        profile: Profile,
        preference: Preference,
        run_id: str,
        workspace_id: str | None = None,
    ) -> set[str]:
        """
        Hydrates Layer 1 (Profile/Preference), resets Layer 3 (Run Working State),
        and queries Layer 2 (Episodic Memory) for already-applied opportunity IDs in workspace_id.
        """
        self.set_profile(profile, persist=True, workspace_id=workspace_id)
        self.set_preference(preference)
        self.clear_run_state()
        self.update_run_state("run_id", run_id)
        applied_ids = set(self.get_past_application_ids(workspace_id=workspace_id))
        self.update_run_state("excluded_applied_ids", sorted(applied_ids))
        return applied_ids

    def complete_run(
        self,
        run_id: str,
        completion_status: str,
        summary: dict[str, Any] | None = None,
    ) -> None:
        """
        Records a completed run summary into Layer 2 (Episodic Memory) and clears
        ephemeral Layer 3 scratchpad state.
        """
        episode: dict[str, Any] = {
            "type": "run",
            "run_id": run_id,
            "completion_status": completion_status,
        }
        if summary:
            episode.update(summary)
        self.record_episode(episode)
        self.clear_run_state()
