# InternIQ: Samriddhi Raj — Work Completion Summary

**Team Member:** Samriddhi Raj  
**Team:** HumanBot (S-VYASA University × Newton School of Technology)  
**Assigned Ownership:** Agent Core & Interface Engineer  
**Course:** Agentic AI (AI-IA)  
**Academic Year:** 2026  
**Instructors:** Venkata Gopal E | Mahfooz Ali  

---

## 1. Executive Summary

As assigned in the InternIQ Technical Report (Section 8.3) and Presentation (Page 7), I designed, implemented, integrated, and tested the **Agent Core & Interface** subsystem:

1. **LangGraph Workflow & Pipeline Orchestration (`agent/graph.py`, `agent/pipeline.py` integration)**:
   - Implemented `InternIQAgentState`, bounded Search–Observe–Replan loop (`build_search_loop_graph()`), and the 7-stage vetting/ranking/drafting pipeline (`vet_node`, `rank_node`, `generate_node`, `_parse_max_drafts`, `build_graph()` / `build_pipeline_graph()`).
   - Integrated `AgentMemoryManager` and `ExecutionBudget` controls cleanly with the resumable 9-stage `build_application_graph()` workflow.
2. **Multi-Source Search Planner & Progressive Relaxation (`agent/planner.py`)**:
   - Implemented 3-tier dynamic query formulation (`SearchPlanner.create_plan`), structured observation diagnostics (`ObservationEvaluation`, `evaluate_observations`), and conservative 3-round constraint relaxation (`replan` / `relax_plan`) that preserves `min_stipend` unless explicitly opted in.
3. **Execution Limits & Safety Circuit Breakers (`agent/limits.py`)**:
   - Implemented `ExecutionBudget` enforcing `max_replan_rounds=3`, `max_tool_calls=15`, `max_generation_attempts=2`, monotonic `timeout_seconds=30` wall-clock checks (`start_timer`, `elapsed_seconds`, `is_timed_out`), and graceful `partial_budget_exhausted` handling in `agent/graph.py`.
4. **Three-Layer Agent Memory Architecture (`agent/memory.py`)**:
   - Implemented `AgentMemoryManager` across Layer 1 (Profile/Preference backed by SQLite), Layer 2 (Episodic history, feedback, `get_past_application_ids`), Layer 3 (ephemeral Run Working State scratchpad), `prepare_run` / `complete_run` pipeline lifecycle integration, and `purge_all_data()` DPDP erasure.
5. **Streamlit Student Interface (`app/ui.py`)**:
   - Implemented the full 5-tab human-in-the-loop Streamlit UI (Profile & Resume Upload/Confirmation, Authorized Source Discovery & Agent Execution, Vetted Shortlist & Scam-Signal Explanations, Application Packet Review / Re-Audit / Explicit Approval Gate, and SQLite Tracker + DPDP JSON Export / Full Wipe).

---

## 2. Requirements & Verification Traceability

| Component | Key Modules | Test Suite | Observed Result |
| :--- | :--- | :--- | :--- |
| LangGraph Orchestration | `agent/graph.py` | `tests/unit/test_graph.py` | **42 / 42 PASSED** |
| Search Planner & Re-planning | `agent/planner.py` | `tests/unit/test_planner.py` | **36 / 36 PASSED** |
| Execution Budget & Timeouts | `agent/limits.py`, `agent/graph.py` | `tests/unit/test_limits.py` | **5 / 5 PASSED** |
| Three-Layer Memory & Lifecycle | `agent/memory.py`, `agent/pipeline.py` | `tests/unit/test_memory.py`, `tests/unit/test_pipeline.py` | **11 / 11** & **14 / 14 PASSED** |
| Streamlit Student UI | `app/ui.py` | `tests/unit/test_ui.py` (incl. `AppTest`) | **6 / 6 PASSED** |
| **Full Python Test Suite** | All modules (`agent/`, `app/`, `backend/`, `tools/`, `eval/`) | `.venv/bin/pytest tests/ -q` | **214 / 214 PASSED** |

---

## 3. Remaining External / Team Dependencies

- **Real Pilot User Study:** Paired manual-vs-InternIQ student sessions (5–10 participants) remain pending (`docs/PILOT_STUDY_PROTOCOL.md`).
- **Live Source Authorizations & LLM Provider:** External Greenhouse/Lever board tokens and live LLM credentials remain optional configuration items; offline deterministic fallbacks and CSV/fixture execution are verified.
