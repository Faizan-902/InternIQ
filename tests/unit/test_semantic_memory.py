"""Semantic memory tests use the installed pinned MiniLM, not a mock encoder."""

import json

import numpy as np
import pytest

from agent.memory import (
    AgentMemoryManager, LISTING_EMBEDDING_IDENTITY, VectorMemoryIndex,
    compute_text_embedding,
)
from tools.schemas import Listing, Preference, Profile


def listing(identifier, title, text):
    return Listing(listing_id=identifier, source_id="manual_csv", source_record_id=identifier,
                   canonical_url="https://example.com/synthetic-test", title=title,
                   organization="Synthetic Fixture", description=text)


def manager(tmp_path):
    return AgentMemoryManager(db_path=str(tmp_path / "app.db"),
                              faiss_index_path=str(tmp_path / "memory.bin"))


def test_actual_embeddings_are_finite_normalized_and_meaning_sensitive():
    first = compute_text_embedding("Software engineer building web APIs in Python")
    second = compute_text_embedding("Illustrator designing printed posters and packaging")
    assert first.shape == second.shape == (384,)
    assert np.isfinite(first).all() and np.isfinite(second).all()
    assert np.linalg.norm(first) == pytest.approx(1, abs=1e-5)
    assert not np.allclose(first, second)
    assert np.allclose(first, compute_text_embedding(" Software  engineer building web APIs in Python "))


def test_separate_instance_cache_sweep_erases_revoked_scope(tmp_path):
    from tools.workspace_lifecycle import WorkspaceClosed, close_workspace

    api = AgentMemoryManager(db_path=str(tmp_path / "shared.db"), faiss_index_path=str(tmp_path / "api.bin"))
    worker = AgentMemoryManager(db_path=str(tmp_path / "shared.db"), faiss_index_path=str(tmp_path / "worker.bin"))
    fixture = listing("same", "Python Intern", "Build Python tools")
    for mem in [api, worker]:
        mem.index_listings([fixture], "owner")
        mem.index_listings([fixture], "other")
    close_workspace(api.tracker.backend, "owner")
    api.delete_vector_scope("owner")
    assert worker.listing_index.count() == 2  # Separate disk still has stale bytes.
    with pytest.raises(WorkspaceClosed):
        worker.retrieve_similar_listings(None, user_scope="owner")
    assert worker.purge_closed_vector_scopes() == 1
    assert worker.listing_index.scopes() == {"other"}
    assert worker.listing_index._index.ntotal == 1
    reloaded = AgentMemoryManager(db_path=str(tmp_path / "shared.db"), faiss_index_path=str(tmp_path / "worker.bin"))
    assert reloaded.listing_index.scopes() == {"other"}
    assert '"owner"' not in (tmp_path / "worker.bin.semantic.bin.meta.json").read_text()


def test_cache_sweep_rotates_bounded_pages_and_fails_closed(tmp_path, monkeypatch):
    from tools.workspace_lifecycle import close_workspace

    mem = manager(tmp_path)
    fixture = listing("same", "Python Intern", "Build Python tools")
    for scope in ["a-active", "b-active", "c-closed"]:
        mem.index_listings([fixture], scope)
    close_workspace(mem.tracker.backend, "c-closed")
    assert mem.purge_closed_vector_scopes(batch_size=1) == 0
    assert mem.purge_closed_vector_scopes(batch_size=1) == 0
    assert mem.purge_closed_vector_scopes(batch_size=1) == 1
    assert mem.listing_index.scopes() == {"a-active", "b-active"}

    def unavailable(*args, **kwargs):
        raise RuntimeError("synthetic database outage")

    monkeypatch.setattr(mem.tracker.backend, "fetchall", unavailable)
    with pytest.raises(RuntimeError, match="synthetic database outage"):
        mem.purge_closed_vector_scopes()
    assert mem.listing_index.count() == 2


def test_same_listing_id_survives_in_two_workspaces_and_deletes_only_owner(tmp_path):
    mem = manager(tmp_path)
    mem.index_listings([listing("shared-id", "Python backend internship", "Develop REST APIs using Python and databases")], "alice")
    mem.index_listings([listing("shared-id", "Graphic design internship", "Design visual artwork and brand illustrations")], "bob")
    assert mem.listing_index.count() == 2
    assert mem.vector_index.count() == 0
    alice = mem.retrieve_similar_listings(Profile(profile_id="same-profile", full_name="Synthetic", email="", skills=["Python"]), user_scope="alice")
    bob = mem.retrieve_similar_listings(Profile(profile_id="same-profile", full_name="Synthetic", email="", skills=["Design"]), user_scope="bob")
    assert alice[0]["doc_id"] == bob[0]["doc_id"] == "shared-id"
    assert alice[0]["index_doc_id"] != bob[0]["index_doc_id"]
    assert alice[0]["metadata"]["title"] == "Python backend internship"
    assert bob[0]["metadata"]["title"] == "Graphic design internship"
    assert alice[0]["metadata"]["embedding_identity"] == LISTING_EMBEDDING_IDENTITY
    assert mem.retrieve_similar_listings(None, user_scope="mallory") == []
    assert mem.delete_vector_scope("alice") == 1
    reloaded = manager(tmp_path)
    assert reloaded.listing_index.count() == reloaded.listing_index._index.ntotal == 1
    assert reloaded.retrieve_similar_listings(None, user_scope="alice") == []
    assert reloaded.retrieve_similar_listings(None, user_scope="bob")[0]["doc_id"] == "shared-id"
    metadata = (tmp_path / "memory.bin.semantic.bin.meta.json").read_text()
    assert '"alice"' not in metadata and '"bob"' in metadata


def test_distinct_goals_change_actual_retrieval_order(tmp_path):
    mem = manager(tmp_path)
    mem.index_listings([
        listing("software", "Python backend developer internship", "Build backend APIs with Python SQL and web frameworks"),
        listing("design", "Graphic design internship", "Create visual illustrations posters brand artwork and typography"),
    ], "owner")
    profile = Profile(profile_id="p", full_name="Synthetic", email="")
    software = mem.retrieve_similar_listings(profile, Preference(profile_id="p", target_roles=["Python backend developer"]), user_scope="owner")
    design = mem.retrieve_similar_listings(profile, Preference(profile_id="p", target_roles=["Graphic design and brand artwork"]), user_scope="owner")
    assert software[0]["doc_id"] == "software"
    assert design[0]["doc_id"] == "design"


def test_model_identity_mismatch_preserves_cache_and_fails_closed(tmp_path):
    mem = manager(tmp_path)
    mem.index_listings([listing("one", "Python intern", "Python development")], "owner")
    meta_path = tmp_path / "memory.bin.semantic.bin.meta.json"
    meta = json.loads(meta_path.read_text())
    meta["embedding_identity"] = "different-model-revision"
    meta_path.write_text(json.dumps(meta))
    previous_bytes = meta_path.read_bytes()
    with pytest.raises(ValueError, match="rebuild required"):
        manager(tmp_path)
    assert meta_path.read_bytes() == previous_bytes


def test_missing_model_never_produces_hash_embeddings(tmp_path, monkeypatch):
    monkeypatch.setattr("agent.memory._get_embedding_model", lambda: None)
    with pytest.raises(RuntimeError, match="unavailable"):
        compute_text_embedding("Python")
    monkeypatch.setattr("agent.memory.production_mode", lambda: False)
    mem = manager(tmp_path)
    assert mem.index_listings([listing("one", "Python intern", "Python")], "owner") == 0
    assert mem.retrieve_similar_listings(None, user_scope="owner") == []
    monkeypatch.setattr("agent.memory.production_mode", lambda: True)
    with pytest.raises(RuntimeError, match="unavailable"):
        mem.index_listings([listing("one", "Python intern", "Python")], "owner")
    with pytest.raises(ValueError, match="workspace scope"):
        mem.retrieve_similar_listings(None)


def test_generic_vector_store_rejects_nonfinite_vectors():
    index = VectorMemoryIndex()
    with pytest.raises(ValueError, match="finite"):
        index.insert("bad", [float("nan"), 1])
    index.insert("good", [0, 1])
    with pytest.raises(ValueError, match="finite"):
        index.search([float("inf"), 0])


def test_binary_cache_damage_recovers_from_canonical_vector_snapshot(tmp_path):
    mem = manager(tmp_path)
    mem.index_listings([listing("one", "Python intern", "Backend development")], "owner")
    (tmp_path / "memory.bin.semantic.bin").write_bytes(b"interrupted derived binary write")
    reloaded = manager(tmp_path)
    assert reloaded.listing_index.count() == reloaded.listing_index._index.ntotal == 1
    assert reloaded.retrieve_similar_listings(None, user_scope="owner")[0]["doc_id"] == "one"


def test_listing_upserts_do_not_accumulate_stale_slots(tmp_path):
    mem = manager(tmp_path)
    first = listing("same", "Python intern", "Backend APIs")
    mem.index_listings([first], "owner")
    mem.index_listings([first], "owner")
    changed = first.model_copy(update={"description": "Python database engineering"})
    mem.index_listings([changed], "owner")
    assert mem.listing_index.count() == mem.listing_index._index.ntotal == 1


def test_explicit_rebuild_replaces_incompatible_derived_cache_preserves_source(tmp_path):
    from tools.memory_maintenance import rebuild_listing_memory

    mem = manager(tmp_path)
    saved = listing("saved", "Python intern", "Develop backend services")
    mem.tracker.save_opportunity(saved, workspace_id="owner")
    mem.vector_index.insert("legacy", [1, 0], user_scope="owner")
    mem.index_listings([saved], "owner")
    meta_path = tmp_path / "memory.bin.semantic.bin.meta.json"
    meta = json.loads(meta_path.read_text())
    meta["embedding_identity"] = "old-revision"
    meta_path.write_text(json.dumps(meta))
    counts = rebuild_listing_memory(mem.tracker, str(tmp_path / "memory.bin"))
    assert counts == {"workspaces": 1, "listings": 1}
    reloaded = manager(tmp_path)
    assert reloaded.listing_index.count() == 1
    assert reloaded.vector_index.get("legacy") is not None
    assert mem.tracker.get_opportunity("saved", workspace_id="owner") is not None


def test_rebuild_refuses_busy_worker_without_mutating_cache(tmp_path):
    from tools.jobs import JobStore
    from tools.memory_maintenance import rebuild_listing_memory

    mem = manager(tmp_path)
    mem.index_listings([listing("one", "Python intern", "Python")], "owner")
    path = tmp_path / "memory.bin.semantic.bin.meta.json"
    original = path.read_bytes()
    assert JobStore(mem.tracker.backend).acquire_worker("active-worker")
    with pytest.raises(RuntimeError, match="busy"):
        rebuild_listing_memory(mem.tracker, str(tmp_path / "memory.bin"))
    assert path.read_bytes() == original


def test_separate_api_instance_observes_worker_writes_and_deletion(tmp_path):
    api = manager(tmp_path)
    worker = manager(tmp_path)
    assert api.listing_index.count() == 0
    worker.index_listings([listing("one", "Python intern", "Python")], "owner")
    assert api.listing_index.count() == 1
    assert api.delete_vector_scope("owner") == 1
    assert worker.listing_index.count() == 0
    assert worker.retrieve_similar_listings(None, user_scope="owner") == []


def test_clear_in_other_instance_cannot_leave_stale_retrievable_vectors(tmp_path):
    worker = manager(tmp_path)
    worker.index_listings([listing("one", "Python intern", "Python")], "owner")
    api = manager(tmp_path)
    api.listing_index.clear()
    assert worker.listing_index.count() == 0
    assert worker.retrieve_similar_listings(None, user_scope="owner") == []
