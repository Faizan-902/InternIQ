"""
Unit Tests for Three-Layer Agent Memory Architecture
Owner: Samriddhi Raj (Team HumanBot)
Domain: Agent Core & Interface

Tests:
1. Profile Memory: set, get, load, persist, and type validation
2. Episodic Memory: feedback recording, past application retrieval, episode recording
3. Run Working State: scratchpad update, get, clear
4. Privacy & DPDP: purge_all_data wipes RAM and SQLite persistence
5. Database Integration: dependency injection and custom db_path
"""

from datetime import datetime

import pytest

from agent.memory import AgentMemoryManager
from tools.schemas import (
    Education,
    EvidenceFact,
    Preference,
    Profile,
    Project,
    TrackerEvent,
    TrackerEventType,
    WorkMode,
)
from tools.tracker import ApplicationTracker


@pytest.fixture
def sample_profile() -> Profile:
    return Profile(
        profile_id="prof_test_samriddhi",
        full_name="Samriddhi Raj",
        email="samriddhi@example.edu",
        education=[
            Education(
                degree="B.Tech Computer Science",
                institution="S-VYASA University",
                graduation_year=2026,
                cgpa=9.1,
            )
        ],
        skills=["Python", "LangGraph", "Streamlit"],
        projects=[
            Project(
                title="InternIQ Agent",
                description="Engineered agent orchestration and memory architecture",
                skills_used=["Python", "LangGraph"],
            )
        ],
        confirmed_facts=[
            EvidenceFact(
                fact_id="fact_sam_1",
                fact_type="skill",
                text="Proficient in Python and LangGraph orchestration",
                source_doc="resume.pdf",
                confidence=1.0,
                confirmed_by_user=True,
            )
        ],
    )


@pytest.fixture
def sample_preference() -> Preference:
    return Preference(
        profile_id="prof_test_samriddhi",
        target_roles=["AI Engineer Intern", "Software Engineering Intern"],
        domains=["AI", "Backend"],
        locations=["Bangalore", "Remote"],
        work_modes=[WorkMode.REMOTE, WorkMode.HYBRID],
        min_stipend=25000.0,
    )


def test_memory_initialization_defaults_and_injection(tmp_path):
    """Verifies that AgentMemoryManager accepts custom db_path or injected tracker."""
    db_file = str(tmp_path / "custom_test.db")
    custom_tracker = ApplicationTracker(db_path=db_file)

    # Injected tracker
    mem = AgentMemoryManager(tracker=custom_tracker)
    assert mem.tracker is custom_tracker
    assert mem.profile_memory is None
    assert mem.preference_memory is None
    assert mem.episodic_history == []
    assert mem.run_scratchpad == {}

    # Initialized via db_path
    mem_path = AgentMemoryManager(db_path=db_file)
    assert mem_path.tracker.db_path == db_file


def test_profile_memory_set_get_and_persistence(tmp_path, sample_profile):
    """Tests set_profile stores in RAM and writes to SQLite."""
    db_file = str(tmp_path / "profile_test.db")
    mem = AgentMemoryManager(db_path=db_file)

    # 1. Set and persist
    mem.set_profile(sample_profile, persist=True)
    assert mem.get_profile() is sample_profile
    assert mem.get_profile().profile_id == "prof_test_samriddhi"

    # Verify SQLite has it
    loaded_from_db = mem.tracker.get_profile("prof_test_samriddhi")
    assert loaded_from_db is not None
    assert loaded_from_db.full_name == "Samriddhi Raj"
    assert loaded_from_db.skills == ["Python", "LangGraph", "Streamlit"]
    assert len(loaded_from_db.confirmed_facts) == 1

    # 2. Set without persistence
    temp_profile = sample_profile.model_copy(update={"profile_id": "prof_temp"})
    mem.set_profile(temp_profile, persist=False)
    assert mem.get_profile().profile_id == "prof_temp"
    assert mem.tracker.get_profile("prof_temp") is None


def test_profile_memory_load_from_sqlite(tmp_path, sample_profile):
    """Tests load_profile rehydrates in-memory cache from database."""
    db_file = str(tmp_path / "load_test.db")
    tracker = ApplicationTracker(db_path=db_file)
    tracker.save_profile(sample_profile)

    # New memory manager with empty RAM
    mem = AgentMemoryManager(tracker=tracker)
    assert mem.get_profile() is None

    # Load from DB
    reloaded = mem.load_profile("prof_test_samriddhi")
    assert reloaded is not None
    assert reloaded.profile_id == "prof_test_samriddhi"
    assert mem.get_profile() is reloaded

    # Load non-existent profile returns None
    assert mem.load_profile("non_existent_id") is None
    assert mem.load_profile("") is None


def test_profile_memory_type_validation(tmp_path):
    """Ensures invalid types for profile or preference raise TypeError."""
    db_file = str(tmp_path / "types_test.db")
    mem = AgentMemoryManager(db_path=db_file)

    with pytest.raises(TypeError, match="Expected instance of Profile schema"):
        mem.set_profile({"profile_id": "invalid"})  # dict instead of Profile

    with pytest.raises(TypeError, match="Expected instance of Preference schema"):
        mem.set_preference("Software Engineer")  # string instead of Preference


def test_preference_memory_set_and_get(tmp_path, sample_preference):
    """Tests set_preference and get_preference in working memory."""
    db_file = str(tmp_path / "pref_test.db")
    mem = AgentMemoryManager(db_path=db_file)

    assert mem.get_preference() is None
    mem.set_preference(sample_preference)
    assert mem.get_preference() is sample_preference
    assert mem.get_preference().target_roles == ["AI Engineer Intern", "Software Engineering Intern"]


def test_episodic_memory_record_feedback(tmp_path):
    """Tests record_feedback saves to SQLite and records episodic history."""
    db_file = str(tmp_path / "feedback_test.db")
    mem = AgentMemoryManager(db_path=db_file)

    fb_id = mem.record_feedback(
        opportunity_id="opp_100",
        label="good_match",
        reason="Aligned with LangGraph skills",
    )
    assert fb_id.startswith("fb_")
    assert len(mem.episodic_history) == 1
    assert mem.episodic_history[0]["feedback_id"] == fb_id
    assert mem.episodic_history[0]["label"] == "good_match"

    # Validation errors on empty parameters
    with pytest.raises(ValueError, match="opportunity_id and label are required"):
        mem.record_feedback(opportunity_id="", label="good_match")

    with pytest.raises(ValueError, match="opportunity_id and label are required"):
        mem.record_feedback(opportunity_id="opp_100", label="")


def test_episodic_memory_get_past_application_ids(tmp_path):
    """Tests retrieval of already-applied opportunity IDs from tracker events."""
    db_file = str(tmp_path / "applied_test.db")
    mem = AgentMemoryManager(db_path=db_file)

    # Initially empty
    assert mem.get_past_application_ids() == []

    # Record two applied events and one shortlisted event
    mem.tracker.record_event(
        TrackerEvent(
            event_id="evt_app_1",
            opportunity_id="opp_google",
            event_type=TrackerEventType.APPLIED,
            event_time=datetime.utcnow(),
            user_confirmed=True,
            idempotency_key="idemp_app_1",
        )
    )
    mem.tracker.record_event(
        TrackerEvent(
            event_id="evt_short_1",
            opportunity_id="opp_meta",
            event_type=TrackerEventType.SHORTLISTED,
            event_time=datetime.utcnow(),
            user_confirmed=True,
            idempotency_key="idemp_short_1",
        )
    )
    mem.tracker.record_event(
        TrackerEvent(
            event_id="evt_app_2",
            opportunity_id="opp_amazon",
            event_type=TrackerEventType.APPLIED,
            event_time=datetime.utcnow(),
            user_confirmed=True,
            idempotency_key="idemp_app_2",
        )
    )

    applied_ids = mem.get_past_application_ids()
    assert "opp_google" in applied_ids
    assert "opp_amazon" in applied_ids
    assert "opp_meta" not in applied_ids
    assert len(applied_ids) == 2


def test_episodic_memory_record_episode(tmp_path):
    """Tests backward-compatible record_episode method."""
    db_file = str(tmp_path / "episode_test.db")
    mem = AgentMemoryManager(db_path=db_file)

    episode = {"stage": "search", "round": 1, "found_count": 5}
    mem.record_episode(episode)
    assert len(mem.episodic_history) == 1
    assert mem.episodic_history[0] == episode

    with pytest.raises(TypeError, match="Expected episode to be a dict"):
        mem.record_episode("string_episode")


def test_run_working_state_scratchpad(tmp_path):
    """Tests run working state scratchpad set, get, default, and clear."""
    db_file = str(tmp_path / "scratch_test.db")
    mem = AgentMemoryManager(db_path=db_file)

    assert mem.get_run_state("plan_attempt") is None
    assert mem.get_run_state("plan_attempt", default=1) == 1

    mem.update_run_state("plan_attempt", 2)
    mem.update_run_state("discovered_ids", ["id_1", "id_2"])
    assert mem.get_run_state("plan_attempt") == 2
    assert mem.get_run_state("discovered_ids") == ["id_1", "id_2"]

    # Clear run state
    mem.clear_run_state()
    assert mem.run_scratchpad == {}
    assert mem.get_run_state("plan_attempt") is None

    # Error handling
    with pytest.raises(ValueError, match="Scratchpad key must be a non-empty string"):
        mem.update_run_state("", "value")


def test_privacy_purge_all_data(tmp_path, sample_profile, sample_preference):
    """Tests purge_all_data completely clears both in-memory and SQLite storage."""
    db_file = str(tmp_path / "purge_test.db")
    mem = AgentMemoryManager(db_path=db_file)

    # Populate RAM and SQLite
    mem.set_profile(sample_profile, persist=True)
    mem.set_preference(sample_preference)
    mem.update_run_state("active_job", "job_123")
    mem.record_feedback("opp_1", "good_match")
    mem.tracker.record_event(
        TrackerEvent(
            event_id="evt_purge_1",
            opportunity_id="opp_1",
            event_type=TrackerEventType.SAVED,
            event_time=datetime.utcnow(),
            user_confirmed=True,
            idempotency_key="idemp_purge_1",
        )
    )

    assert mem.get_profile() is not None
    assert mem.get_preference() is not None
    assert len(mem.episodic_history) > 0
    assert len(mem.run_scratchpad) > 0
    assert len(mem.tracker.get_events()) == 1

    # Execute full purge
    deleted_events = mem.purge_all_data()
    assert deleted_events == 1

    # In-memory assertions
    assert mem.get_profile() is None
    assert mem.get_preference() is None
    assert mem.episodic_history == []
    assert mem.run_scratchpad == {}

    # SQLite persistence assertions
    assert mem.tracker.get_profile("prof_test_samriddhi") is None
    assert len(mem.tracker.get_events()) == 0


def test_memory_run_lifecycle_helpers(tmp_path, sample_profile, sample_preference):
    """Tests prepare_run and complete_run coordinate Layer 1, 2, and 3 cleanly."""
    mem = AgentMemoryManager(db_path=str(tmp_path / "lifecycle.db"))
    mem.tracker.record_event(
        TrackerEvent(
            event_id="evt_prev_applied",
            opportunity_id="opp_already_applied",
            event_type=TrackerEventType.APPLIED,
            event_time=datetime.utcnow(),
            user_confirmed=True,
            idempotency_key="idemp_prev_applied",
        )
    )

    applied = mem.prepare_run(sample_profile, sample_preference, run_id="run_mem_1")
    assert applied == {"opp_already_applied"}
    assert mem.get_profile() is sample_profile
    assert mem.get_preference() is sample_preference
    assert mem.get_run_state("run_id") == "run_mem_1"
    assert mem.get_run_state("excluded_applied_ids") == ["opp_already_applied"]

    mem.complete_run("run_mem_1", "recorded", {"opportunity_id": "opp_new"})
    assert mem.run_scratchpad == {}
    assert any(
        ep.get("type") == "run" and ep.get("run_id") == "run_mem_1" and ep.get("completion_status") == "recorded"
        for ep in mem.episodic_history
    )


def test_vector_memory_lifecycle_insert_search_delete_compact():
    """Verifies SR-03 vector memory insert, search, user-scoping, delete, and compact."""
    from agent.memory import VectorMemoryIndex

    index = VectorMemoryIndex()
    # Insert vectors with metadata
    index.insert("doc1", [1.0, 0.0, 0.0], metadata={"title": "ML Intern"}, user_scope="u1")
    index.insert("doc2", [0.0, 1.0, 0.0], metadata={"title": "Web Intern"}, user_scope="u1")
    index.insert("doc3", [0.9, 0.1, 0.0], metadata={"title": "AI Intern"}, user_scope="u2")

    # Search with user scope
    results_u1 = index.search([1.0, 0.0, 0.0], top_k=2, user_scope="u1")
    assert len(results_u1) == 2
    assert results_u1[0]["doc_id"] == "doc1"
    assert results_u1[0]["score"] > 0.99

    # Search without user scope returns closest across all users
    results_all = index.search([1.0, 0.0, 0.0], top_k=2)
    assert results_all[0]["doc_id"] == "doc1"
    assert results_all[1]["doc_id"] == "doc3"

    # Delete doc1 - cannot be retrieved
    assert index.delete("doc1") is True
    assert index.get("doc1") is None
    results_after_del = index.search([1.0, 0.0, 0.0], top_k=2, user_scope="u1")
    assert all(r["doc_id"] != "doc1" for r in results_after_del)

    # Compact cleans tombstones
    assert index.compact() == 1
    assert index.count() == 2


def test_vector_memory_purge_all_data_clears_vectors(tmp_path):
    """Verifies purge_all_data clears vector index alongside SQLite and episodic memory."""
    mem = AgentMemoryManager(db_path=str(tmp_path / "purge_vec.db"))
    mem.insert_vector("doc_v1", [0.5, 0.5], metadata={"topic": "NLP"})
    assert mem.vector_index.count() == 1

    mem.purge_all_data()
    assert mem.vector_index.count() == 0
    assert mem.search_vectors([0.5, 0.5]) == []


def test_memory_feedback_weight_adjustment_versioned(tmp_path):
    """Verifies SR-04 feedback adjustments produce auditable, versioned weights."""
    mem = AgentMemoryManager(db_path=str(tmp_path / "fb_weights.db"))

    # Default weights without feedback
    w_default, v_default = mem.compute_feedback_weights()
    assert v_default == "v1.0-default"
    assert w_default["skills"] == 0.35

    # Record feedback citing skills
    mem.record_feedback("opp_1", "good_match", "Candidate has strong matching skills")
    w_adj, v_adj = mem.compute_feedback_weights()
    assert v_adj.startswith("ranker_v2-feedback-v2-1-")
    assert w_adj["skills"] > 0.35
    assert sum(w_adj.values()) == pytest.approx(1.0, abs=1e-3)


def test_latest_feedback_replaces_prior_influence_and_versions_content(tmp_path):
    mem = AgentMemoryManager(db_path=str(tmp_path / "latest-feedback.db"))
    mem.record_feedback("role", "good_match", "skills")
    once, first_version = mem.compute_feedback_weights()
    mem.record_feedback("role", "good_match", "skills")
    repeated, repeated_version = mem.compute_feedback_weights()
    assert repeated == once
    assert repeated_version == first_version
    mem.record_feedback("role", "good_match", "domain")
    corrected, corrected_version = mem.compute_feedback_weights()
    assert corrected["skills"] < once["skills"]
    assert corrected["semantic_fit"] > once["semantic_fit"]
    assert corrected_version != first_version


def test_faiss_backed_index_persistence_and_verified_deletion(tmp_path):
    """Verifies FAISS IndexFlatIP backend, disk reload, scoped delete, and physical compaction."""
    import faiss
    from agent.memory import VectorMemoryIndex

    idx_path = str(tmp_path / "vec" / "faiss_index.bin")
    idx1 = VectorMemoryIndex(index_path=idx_path)
    idx1.insert("opp_a", [1.0, 0.0, 0.0, 0.0], metadata={"company": "Acme"}, user_scope="ws_1")
    idx1.insert("opp_b", [0.0, 1.0, 0.0, 0.0], metadata={"company": "Beta"}, user_scope="ws_1")
    idx1.insert("opp_c", [0.95, 0.05, 0.0, 0.0], metadata={"company": "Other"}, user_scope="ws_2")

    assert isinstance(idx1._index, faiss.IndexFlatIP)
    assert idx1._index.ntotal == 3

    # Reload from disk and verify FAISS index + metadata survived
    idx2 = VectorMemoryIndex(index_path=idx_path)
    hits_ws1 = idx2.search([1.0, 0.0, 0.0, 0.0], top_k=5, user_scope="ws_1")
    assert [h["doc_id"] for h in hits_ws1] == ["opp_a", "opp_b"]

    # Delete workspace ws_1 physically from FAISS via delete_by_scope (calls compact)
    removed = idx2.delete_by_scope("ws_1")
    assert removed == 2
    assert idx2.count() == 1
    assert idx2._index.ntotal == 1
    assert idx2.search([1.0, 0.0, 0.0, 0.0], top_k=5, user_scope="ws_1") == []

    # Reload again and verify deleted vectors stay gone on disk
    idx3 = VectorMemoryIndex(index_path=idx_path)
    assert idx3.count() == 1
    assert idx3.get("opp_a") is None
    assert idx3.get("opp_c") is not None


def test_memory_feedback_weights_isolated_across_workspaces(tmp_path):
    """Feedback in one workspace never leaks into another workspace's computed ranking weights."""
    mem = AgentMemoryManager(db_path=str(tmp_path / "ws_fb.db"))
    mem.record_feedback("opp_1", "good_match", "Strong skills alignment", workspace_id="ws_alpha")

    w_alpha, v_alpha = mem.compute_feedback_weights(workspace_id="ws_alpha")
    w_beta, v_beta = mem.compute_feedback_weights(workspace_id="ws_beta")

    assert v_alpha.startswith("ranker_v2-feedback-v2-1-")
    assert w_alpha["skills"] > 0.35
    assert v_beta == "v1.0-default"
    assert w_beta["skills"] == 0.35
