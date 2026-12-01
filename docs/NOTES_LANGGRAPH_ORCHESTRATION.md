# InternIQ Task Notes: LangGraph Orchestration & Multi-Node Pipeline

**Author:** Samriddhi Raj
**Role:** Agent Core & Interface Engineer (Team HumanBot)
**Date:** November 2026
**Status:** Completed (`43/43` Graph Unit Tests PASSED, `285/285` Full Suite Tests PASSED)

---

## 1. Overview & Architecture Role

The **LangGraph Orchestrator** (`agent/graph.py`) and **Application Pipeline** (`agent/pipeline.py`) coordinate the bounded discovery, vetting, ranking, drafting, approval, and recording lifecycle across InternIQ.

Three graph entry points are exposed for modular isolation and full-stack integration:
1. **`build_search_loop_graph()` (`agent/graph.py`):** 4-node discovery loop (`perceive -> plan -> act -> observe`) with bounded re-planning (max 3 rounds / 4 total search attempts).
2. **`build_graph()` / `build_pipeline_graph()` (`agent/graph.py`):** 7-node pipeline extending the discovery loop through deterministic vetting (`vet_node`), transparent hybrid + FAISS/feedback-weighted ranking (`rank_node`), and claim-verified drafting (`generate_node`).
3. **`build_application_graph()` (`agent/pipeline.py`):** Full 9-stage resumable workflow adding `HybridSqliteCheckpointer` persistence, LangGraph `interrupt()` human approval (`approve_node`), human-pause budget isolation, post-pause re-verification, SQLite persistence (`record_node`), and Next.js / FastAPI pause-resume integration (`backend/workflows.py`).

---

## 2. Node Responsibilities & Safety Controls

- **`perceive_node` / `route_after_perceive`:** Validates `Preference` and starts the monotonic `ExecutionBudget` timer (`start_timer()`). Missing preferences route immediately to `END` with `completion_status="failed_validation"`.
- **`plan_node`:** Uses `configured_planner_model()` with `SearchPlanner.create_plan_llm` (Attempt 1) and `SearchPlanner.replan_llm` (Attempts 2–4), validating proposed sources (`greenhouse`, `lever`, `manual_csv`), accounting tokens in `ExecutionBudget`, preserving hard constraints (`min_stipend`), and using a clearly flagged `"deterministic_fallback"` when no model is available or output is malformed.
- **`act_node`:** Fetches from `manual_csv`, `greenhouse`, and `lever` connectors, enforces `ExecutionBudget.can_call_tool()` and `is_timed_out()` before external calls (gracefully returning `completion_status="partial_budget_exhausted"` with partial listings when exhausted), and applies cumulative `normalize_dedupe()`.
- **`observe_node` / `route_after_observe`:** Evaluates results via `SearchPlanner.evaluate_observations()`, halting on `"sufficient"`, `"exhausted"`, or `"partial_budget_exhausted"`.
- **`vet_node`:** Runs `check_eligibility()` and `check_scam_signals()` per listing up to `max_candidate_batch` with isolated per-listing error handling.
- **`rank_node`:** Filters strictly to `EligibilityVerdict.ELIGIBLE` listings without `RiskSeverity.HIGH` flags, indexes/queries FAISS vectors (`VectorMemoryIndex`), and applies versioned feedback weights only when explicitly opted in (`use_feedback_weights=True`).
- **`generate_node`:** Generates role-specific drafts via `generate_application_draft()` up to `state.max_packets` / `_parse_max_drafts()` (decoupled from per-draft `max_generation_attempts=2`), enforcing eligibility and risk checks fail-closed.
- **`approve_node` / `record_node`:** Pauses automated execution timer (`pause_for_human_review()`), waits via `interrupt()`, resumes timer (`resume_from_human_review()`), re-verifies eligibility/risk/claims, and records tracker events only on explicit approval.

---

## 3. Verification Summary

- `tests/unit/test_graph.py`: **43 passed**
- `tests/unit/test_limits.py`: **11 passed**
- `tests/unit/test_memory.py`: **15 passed**
- `tests/unit/test_pipeline.py`: **15 passed**
- `tests/unit/test_planner.py`: **39 passed**
- `tests/unit/test_api.py` & `tests/unit/test_workflows_api.py`: **12 passed** & **3 passed**
- Full project suite (`.venv/bin/pytest tests/ -q`): **285 passed**
