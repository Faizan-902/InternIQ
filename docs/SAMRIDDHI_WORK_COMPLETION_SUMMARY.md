# InternIQ: Samriddhi Raj — Work Completion Summary

**Team Member:** Samriddhi Raj  
**Team:** HumanBot (S-VYASA University × Newton School of Technology)  
**Assigned Ownership:** Agent Core, Workflow & Web Interface  
**Course:** Agentic AI (AI-IA)  
**Academic Year:** 2026  
**Instructors:** Venkata Gopal E | Mahfooz Ali  

---

## 1. Executive Summary

As assigned for InternIQ Agent Core, Workflow & Web Interface, I designed, implemented, integrated, and tested the complete end-to-end LangGraph workflow, safety limits, FAISS vector memory, durable checkpointing, and Next.js portal connection:

1. **LangGraph Workflow, Pause/Resume & Next.js Portal Integration (`agent/graph.py`, `agent/pipeline.py`, `web/src/server/pythonBackend.ts`, `web/src/app/api/[...segments]/route.ts`, `web/src/lib/portalApi.ts`)**:
   - Implemented `InternIQAgentState`, bounded Search–Observe–Replan loop (`build_search_loop_graph()`), and the complete resumable 9-stage `build_application_graph()` workflow (`perceive -> plan -> act -> observe/replan -> vet -> rank -> generate -> approve -> record`).
   - Connected Next.js API routes and client (`portalApi.ts`, `PortalProfileView`, `DiscoverView`, `PortalStudioView`, `PortalApplyView`) directly to Python `/api/agent/run`, `/api/agent/runs/{runId}/edit`, and `/api/agent/runs/{runId}/resume`.
   - Portal progress reflects real executed graph nodes (including `observe` and `replan` loops), preserves `runId` and `packet.version` across reloads, requires ClaimVerifier re-verification on packet edits, creates zero tracker writes on rejection, and records confirmed tracker events only on explicit student approval.
2. **Editable, Confirmed Profile & Constraint Controls (`web/src/components/views/PortalProfileView.tsx`, `web/src/store/useAppStore.ts`, `web/src/server/portal.ts`)**:
   - Added editable controls for extracted identity, education (degree, branch, institution, graduation year, GPA/scale), skills, projects, role/location/work-mode preferences, minimum stipend, unpaid-stipend allowance, max packet count (1–10), and feedback-weight opt-in.
   - Parsed data defaults to unconfirmed (`profileConfirmed: false`), and editing any profile field resets confirmation until the student explicitly confirms before discovery and generation.
3. **LLM Planning Wired into Graph (`agent/graph.py`, `agent/planner.py`, `tools/llm.py`)**:
   - Connected `configured_planner_model()`, `create_plan_llm()`, and `replan_llm()` directly inside `plan_node`.
   - Enforces strict validation of proposed sources (`greenhouse`, `lever`, `manual_csv`), schema validation (`PlanOutput`), preservation of hard constraints (`min_stipend`), and explicit deterministic fallback (`planner_type: "deterministic_fallback"` with `fallback_reason`).
4. **Execution Limits, Token Accounting & Human Pause Isolation (`agent/limits.py`, `agent/pipeline.py`)**:
   - Enforced `ExecutionBudget` across all stages (`max_replan_rounds=3`, `max_tool_calls=15`, `max_tokens=50000`, `max_candidate_batch=50`, monotonic `timeout_seconds=30`).
   - Separated total packet limits (`state.max_packets`, up to 10) from per-draft claim-verifier repair retries (`max_generation_attempts=2`), wired model token consumption tracking, and isolated human review pause duration (`pause_for_human_review()` / `resume_from_human_review()`) so review pauses never trigger automated execution timeouts.
5. **FAISS Memory, Feedback Ranking & Durable Checkpoint Recovery (`agent/memory.py`, `agent/checkpointer.py`, `backend/main.py`, `backend/workflows.py`, `render.yaml`, `backend/Dockerfile`)**:
   - Replaced NumPy-only storage with FAISS `IndexFlatIP` (`VectorMemoryIndex`) supporting cosine similarity over unit vectors, disk persistence, user/workspace scoping, tombstone deletion, and physical index compaction (`compact()`).
   - Wired FAISS listing indexing/retrieval and explicitly opted-in versioned feedback-adjusted weights (`compute_feedback_weights()`) into the main workflow (`rank_node`).
   - Built `HybridSqliteCheckpointer` (dual sync/async SQLite WAL checkpointer + `workspace_runs` registry) and fail-closed service authentication (`INTERNIQ_BACKEND_API_KEY`, `X-InternIQ-Workspace` isolation). Paused runs survive backend restarts (`test_durable_checkpoint_restart_recovery_and_workspace_purge`), while `DELETE /api/workspace` cascades to `DELETE /api/workspaces/{workspaceId}` to purge all checkpoints, scoped FAISS embeddings, and SQLite records.

---

## 2. Requirements & Verification Traceability

| Component | Key Modules | Test Suite | Observed Result |
| :--- | :--- | :--- | :--- |
| LangGraph Orchestration & LLM Planner (`P03`) | `agent/graph.py`, `agent/planner.py`, `tools/llm.py`, `scripts/verify_adaptive_planning.py` | `tests/unit/test_graph.py`, `tests/unit/test_planner.py`, `tests/unit/test_production_discovery.py` | **89 / 89 PASSED** (strict 3-round re-plan verified) |
| Execution Budgets & Pause/Token Accounting | `agent/limits.py`, `agent/pipeline.py` | `tests/unit/test_limits.py` | Included in **483 / 483** full suite |
| FAISS Vector Memory & Feedback Ranking | `agent/memory.py`, `agent/pipeline.py` | `tests/unit/test_memory.py`, `tests/unit/test_pipeline.py` | Included in **483 / 483** full suite |
| Hosted AI Multi-Provider & Prep Assistant (`P01`, `P06`) | `tools/hosted_llm.py`, `tools/preparation.py`, `backend/preparation.py`, `scripts/verify_preparation_e2e.py` | `tests/unit/test_hosted_llm.py`, `tests/unit/test_preparation.py` | **62 / 62** (hosted/LLM) & **20 / 20** (prep) **PASSED** |
| Shared Ops Limits, Readiness & Metrics (`P07`) | `tools/fetchers/job_search.py`, `backend/maintenance.py`, `backend/main.py` | `tests/unit/test_job_search.py`, `tests/unit/test_durable_jobs.py`, `tests/unit/test_api.py` | **60 / 60 PASSED** (ops/workflows/memory slice) |
| Hosted ATS Packet Matrix & Lifecycle (`P05`) | `backend/workflows.py`, `scripts/verify_application_lifecycle.py` | `tests/unit/test_workflows_api.py`, `tests/unit/test_source_freshness.py`, `tests/unit/test_pipeline.py` | **74 / 74 PASSED** |
| Next.js <-> Python LangGraph Web Portal | `web/src/app/api/`, `web/src/lib/api/`, `web/src/server/workflow/` | `cd web && npm run test:unit && npm run typecheck && npm run lint && npm run build` | **52 / 52 web unit tests & build PASSED** |
| **Combined Benchmark & Full Python Suite (`R03`, `R05`)** | `eval/run_eval.py`, `docs/R05_SCOPE_AND_ARCHITECTURE.md` | `OMP_NUM_THREADS=1 .venv/bin/pytest -q`, `.venv/bin/python -m eval.run_eval` | **483 / 483 pytest PASSED**; `42/42` eligibility, `20/20` tasks, `10/10` failures |

> External blockers honestly recorded without fabrication: `docs/production-agent/evidence/hosted-provider-blocker.json` (Vercel AI Gateway HTTP `403 customer_verification_required` & no live API keys in local env), `docker_unavailable` on local host, and unprovisioned live Vercel/Render deployment URLs.

---

## 3. Restart / Reconnect & Deployment Notes

- **Restart / Reconnect Behavior:** Every workflow run registers `(run_id, workspace_id, thread_id)` in `workspace_runs` alongside LangGraph state snapshots in SQLite WAL checkpoints (`interniq_app.db.checkpoints.db`). If FastAPI restarts while a student run is `awaiting_approval`, `WorkflowService._resolve_run()` reloads the run metadata and checkpointed graph state from SQLite on the next `GET /api/agent/runs/{run_id}`, `POST /edit`, or `POST /resume` request—allowing pause/resume to continue across restarts.
- **Workspace Deletion Guarantee:** Calling `DELETE /api/workspace` in Next.js removes the Neon Postgres session and sends an authenticated `DELETE /api/workspaces/{workspace_id}` request to Python, which invokes `adelete_workspace()` to delete all SQLite checkpoint threads and `workspace_runs`, compacts away scoped FAISS vectors, and clears SQLite records. Old `run_id` values immediately return `404` and cannot be resumed or inspected.
- **Hosted Python Deployment:** Deploy via `render.yaml` / `backend/Dockerfile` with persistent `/data` disk, `ENV=production`, and `INTERNIQ_BACKEND_API_KEY` set on both Render and Vercel server environment variables (`INTERNIQ_BACKEND_URL` + `INTERNIQ_BACKEND_API_KEY`).
