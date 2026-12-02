"""Explicit rebuild of derived semantic memory from owned persisted snapshots.

Run during maintenance with the API stopped. The worker lease prevents normal
graph execution, but is not a general cross-store deletion/read transaction.
Unrecorded discovery cache entries can be rediscovered; no source row is erased.
"""

from uuid import uuid4

from agent.memory import AgentMemoryManager
from tools.jobs import JobStore, LeaseLost


def rebuild_listing_memory(tracker, faiss_index_path):
    memory = AgentMemoryManager(tracker=tracker)
    if not memory.embedding_model_ready:
        raise RuntimeError("Pinned semantic memory model is unavailable")
    jobs = JobStore(tracker.backend)
    token = uuid4().hex
    if not jobs.acquire_worker(token):
        raise RuntimeError(
            "Workflow worker is busy; stop the API/worker before maintenance"
        )
    count = 0
    try:
        scopes = tracker.backend.fetchall(
            "SELECT DISTINCT workspace_id FROM opportunities"
        )
        for row in scopes:
            scope = row["workspace_id"]
            listings = tracker.list_opportunities(workspace_id=scope)
            for offset in range(0, len(listings), 25):
                if not jobs.acquire_worker(token):
                    raise LeaseLost("Memory rebuild lost its writer lease")
                count += memory.index_listings(
                    listings[offset : offset + 25], user_scope=scope
                )
        if not jobs.acquire_worker(token):
            raise LeaseLost("Memory rebuild lost its writer lease before publish")
        memory.listing_index.index_path = f"{faiss_index_path}.semantic.bin"
        memory.listing_index._save_to_disk()
        return {"workspaces": len(scopes), "listings": count}
    finally:
        jobs.release_worker(token)
