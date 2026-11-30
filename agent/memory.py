"""
Three-Layer Agent Memory Architecture
Owner: Samriddhi Raj (Team HumanBot)
Domain: Agent Core & Interface

Implements Section 7.1 & Table 6 of InternIQ Technical Report:
1. Profile Memory: Parsed education, skills, projects, and atomic verified facts with provenance.
2. Episodic Memory: Search constraints, saved/applied roles, and student ranking feedback.
3. Run Working State: Short-lived intermediate plan, observations, and scratchpad variables.
"""

from typing import Any

import numpy as np

from tools.schemas import Preference, Profile, TrackerEventType
from tools.tracker import ApplicationTracker


class VectorMemoryIndex:
    """
    In-memory vector store with cosine similarity, source-ID mapping, metadata,
    user scoping, and explicit deletion/compaction lifecycle support.
    """

    def __init__(self):
        self._docs: dict[str, dict[str, Any]] = {}
        self._deleted_ids: set[str] = set()

    def insert(
        self,
        doc_id: str,
        vector: list[float] | np.ndarray,
        metadata: dict[str, Any] | None = None,
        user_scope: str | None = None,
    ) -> None:
        if not doc_id:
            raise ValueError("doc_id must be a non-empty string.")
        vec = np.array(vector, dtype=np.float32)
        norm = float(np.linalg.norm(vec))
        if norm > 0:
            vec = vec / norm
        meta = dict(metadata or {})
        if user_scope:
            meta["user_scope"] = user_scope
        self._docs[doc_id] = {
            "doc_id": doc_id,
            "vector": vec,
            "metadata": meta,
        }
        self._deleted_ids.discard(doc_id)

    def search(
        self,
        query_vector: list[float] | np.ndarray,
        top_k: int = 5,
        user_scope: str | None = None,
    ) -> list[dict[str, Any]]:
        if not self._docs:
            return []
        q_vec = np.array(query_vector, dtype=np.float32)
        q_norm = float(np.linalg.norm(q_vec))
        if q_norm > 0:
            q_vec = q_vec / q_norm

        results = []
        for doc_id, item in self._docs.items():
            if doc_id in self._deleted_ids:
                continue
            if user_scope and item["metadata"].get("user_scope") != user_scope:
                continue
            sim = float(np.dot(q_vec, item["vector"]))
            results.append({
                "doc_id": doc_id,
                "score": sim,
                "metadata": item["metadata"],
            })

        results.sort(key=lambda r: r["score"], reverse=True)
        return results[:top_k]

    def get(self, doc_id: str) -> dict[str, Any] | None:
        if doc_id in self._deleted_ids or doc_id not in self._docs:
            return None
        return self._docs[doc_id]

    def delete(self, doc_id: str) -> bool:
        if doc_id in self._docs and doc_id not in self._deleted_ids:
            self._deleted_ids.add(doc_id)
            return True
        return False

    def compact(self) -> int:
        removed_count = len(self._deleted_ids)
        for doc_id in list(self._deleted_ids):
            self._docs.pop(doc_id, None)
        self._deleted_ids.clear()
        return removed_count

    def count(self) -> int:
        return len(self._docs) - len(self._deleted_ids)

    def clear(self) -> None:
        self._docs.clear()
        self._deleted_ids.clear()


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
    ):
        """
        Initializes the memory manager with dependency-injected ApplicationTracker.
        """
        self.tracker: ApplicationTracker = (
            tracker if tracker is not None else ApplicationTracker(db_path=db_path)
        )
        self.profile_memory: Profile | None = None
        self.preference_memory: Preference | None = None
        self.episodic_history: list[dict[str, Any]] = []
        self.run_scratchpad: dict[str, Any] = {}
        self.vector_index: VectorMemoryIndex = VectorMemoryIndex()

    # =========================================================================
    # Layer 1: Profile Memory
    # =========================================================================

    def load_profile(self, profile_id: str) -> Profile | None:
        """
        Loads a candidate profile from the SQLite persistent database by profile_id.
        Updates the in-memory cache and returns the reconstructed Profile.
        """
        if not profile_id or not isinstance(profile_id, str):
            return None
        profile = self.tracker.get_profile(profile_id)
        if profile is not None:
            self.profile_memory = profile
        return profile

    def set_profile(self, profile: Profile, persist: bool = True) -> None:
        """
        Sets the in-memory profile and optionally persists it to the SQLite database.
        Preserves backward compatibility with existing set_profile(profile) calls.
        """
        if not isinstance(profile, Profile):
            raise TypeError(f"Expected instance of Profile schema, got {type(profile).__name__}")
        self.profile_memory = profile
        if persist and self.tracker is not None:
            self.tracker.save_profile(profile)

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
        self, opportunity_id: str, label: str, reason: str | None = None
    ) -> str:
        """
        Stores candidate ranking feedback (e.g., 'good_match', 'irrelevant')
        in SQLite persistence and appends it to episodic history.
        """
        if not opportunity_id or not label:
            raise ValueError("opportunity_id and label are required to record feedback.")

        feedback_id = self.tracker.save_feedback(
            opportunity_id=opportunity_id, label=label, reason=reason
        )
        self.episodic_history.append(
            {
                "type": "feedback",
                "feedback_id": feedback_id,
                "opportunity_id": opportunity_id,
                "label": label,
                "reason": reason,
            }
        )
        return feedback_id

    def get_past_application_ids(self) -> list[str]:
        """
        Retrieves the unique opportunity IDs for which the student has recorded
        an 'applied' lifecycle event, preventing redundant recommendations.
        """
        events = self.tracker.get_events()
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

    def purge_all_data(self) -> int:
        """
        Full DPDP / GDPR local data erasure.
        Wipes all in-memory profile, preference, episodic, scratchpad, and vector index data,
        and delegates to ApplicationTracker.delete_all_user_data() to wipe SQLite.
        Returns the count of erased tracker events.
        """
        self.profile_memory = None
        self.preference_memory = None
        self.episodic_history.clear()
        self.run_scratchpad.clear()
        self.vector_index.clear()
        return self.tracker.delete_all_user_data()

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

    def compact_vectors(self) -> int:
        """Compacts vector memory by removing tombstones."""
        return self.vector_index.compact()

    # =========================================================================
    # Versioned Feedback-Adjusted Weights (SR-04)
    # =========================================================================

    def compute_feedback_weights(
        self,
        base_weights: dict[str, float] | None = None,
    ) -> tuple[dict[str, float], str]:
        """
        Computes auditable, versioned ranking weights adjusted based on recorded student feedback.
        Only modifies factor weights if explicit feedback indicates preference shifts.
        Returns (normalized_weights, version_string).
        """
        default_base = {"skills": 0.35, "semantic_fit": 0.35, "preference_fit": 0.15, "deadline": 0.15}
        weights = dict(base_weights or default_base)

        feedback_records = [
            ep for ep in self.episodic_history
            if isinstance(ep, dict) and ep.get("type") == "feedback"
        ]
        if not feedback_records:
            return weights, "v1.0-default"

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

        version = f"v1.0-feedback-{len(feedback_records)}"
        return weights, version

    # =========================================================================
    # Pipeline Run Lifecycle Integration
    # =========================================================================

    def prepare_run(self, profile: Profile, preference: Preference, run_id: str) -> set[str]:
        """
        Hydrates Layer 1 (Profile/Preference), resets Layer 3 (Run Working State),
        and queries Layer 2 (Episodic Memory) for already-applied opportunity IDs.
        """
        self.set_profile(profile, persist=True)
        self.set_preference(preference)
        self.clear_run_state()
        self.update_run_state("run_id", run_id)
        applied_ids = set(self.get_past_application_ids())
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
