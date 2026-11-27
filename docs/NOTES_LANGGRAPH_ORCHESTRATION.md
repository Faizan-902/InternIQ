# InternIQ Task Notes: LangGraph Orchestration & Multi-Node Pipeline

**Author:** Samriddhi Raj
**Role:** Agent Core & Interface Engineer (Team HumanBot)
**Date:** November 2026
**Status:** Completed (`42/42` Graph Unit Tests PASSED, `214/214` Full Suite Tests PASSED)

---

## 1. Overview & Architecture Role

The **LangGraph Orchestrator** (`agent/graph.py`) and **Application Pipeline** (`agent/pipeline.py`) coordinate the bounded discovery, vetting, ranking, drafting, approval, and recording lifecycle across InternIQ.

Three graph entry points are exposed for modular isolation and full-stack integration:
1. **`build_search_loop_graph()` (`agent/graph.py`):** 4-node discovery loop (`perceive -> plan -> act -> observe`) with bounded re-planning (max 3 rounds / 4 total search attempts).
2. **`build_graph()` / `build_pipeline_graph()` (`agent/graph.py`):** 7-node pipeline extending the discovery loop through deterministic vetting (`vet_node`), transparent hybrid ranking (`rank_node`), and claim-verified drafting (`generate_node`).
3. **`build_application_graph()` (`agent/pipeline.py`):** Full 9-stage resumable workflow adding LangGraph `interrupt()` human approval (`approve_node`), post-pause re-verification, SQLite persistence (`record_node`), and `AgentMemoryManager` lifecycle integration.

---

## 2. Node Responsibilities & Safety Controls

- **`perceive_node` / `route_after_perceive`:** Validates `Preference` and starts the monotonic `ExecutionBudget` timer (`start_timer()`). Missing preferences route immediately to `END` with `completion_status="failed_validation"`.
- **`plan_node`:** Formulates Attempt 1 plans (`SearchPlanner.create_plan`) and Attempts 2–4 progressive relaxations (`SearchPlanner.replan`), incrementing `ExecutionBudget.record_replan()` once per successful replan.
- **`act_node`:** Fetches from `manual_csv`, `greenhouse`, and `lever` connectors, enforces `ExecutionBudget.can_call_tool()` and `is_timed_out()` before external calls (gracefully returning `completion_status="partial_budget_exhausted"` with partial listings when exhausted), and applies cumulative `normalize_dedupe()`.
- **`observe_node` / `route_after_observe`:** Evaluates results via `SearchPlanner.evaluate_observations()`, halting on `"sufficient"`, `"exhausted"`, or `"partial_budget_exhausted"`.
- **`vet_node`:** Runs `check_eligibility()` and `check_scam_signals()` per listing with isolated per-listing error handling.
- **`rank_node`:** Filters strictly to `EligibilityVerdict.ELIGIBLE` listings without `RiskSeverity.HIGH` flags and scores via `rank_opportunities()`.
- **`generate_node`:** Generates role-specific drafts via `generate_application_draft()` up to `_parse_max_drafts()` (positive integers only, default `3`, capped at `10`), enforcing eligibility and risk checks fail-closed.

---

## 3. Verification Summary

- `tests/unit/test_graph.py`: **42 passed**
- `tests/unit/test_limits.py`: **5 passed**
- `tests/unit/test_memory.py`: **11 passed**
- `tests/unit/test_pipeline.py`: **14 passed**
- `tests/unit/test_planner.py`: **36 passed**
- `tests/unit/test_ui.py`: **6 passed**
- Full project suite (`pytest tests/ -q`): **214 passed**
