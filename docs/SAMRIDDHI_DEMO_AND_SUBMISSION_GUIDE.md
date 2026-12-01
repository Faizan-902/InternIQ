# InternIQ Demo & Submission Verification Guide (Samriddhi Raj)

This guide documents how to run a clean reproducible demonstration of **Samriddhi Raj's** agent core, LangGraph pause/resume workflow, FAISS memory, checkpoint recovery, and Next.js integration, and summarizes which items from the member priority review (`InternIQ_Member_Remaining_Work_Priority.pdf`) and project deliverables are verified in code vs. external submission/teammate actions.

---

## 1. One-Command Reproducible Demo & Verification

Run inside the repo virtual environment (uses isolated temporary SQLite + FAISS storage; does not alter repository data):

```bash
.venv/bin/python scripts/demo_samriddhi_e2e.py
```

Verified output (`0` exit code):
- **Goal interpretation & LLM planning (`SR-02`):** Validates `SearchPlanner.create_plan_llm` returning `planner_type: "llm"` on structured model JSON, falling back to `planner_type: "deterministic_fallback"` (`fallback_reason: "model_unavailable_or_malformed"`) on invalid output, and preserving hard `min_stipend: 20000.0`.
- **Execution budget & decoupled limits (`SR-01`):** Excludes human review sleep duration from `ExecutionBudget.elapsed_seconds()`, tracks token usage, and generates `4` packets (`max_packets=4`) independently of the per-draft `max_generation_attempts=2` repair cap.
- **FAISS vector memory lifecycle (`SR-03`):** Inserts scoped vectors into `VectorMemoryIndex` (`faiss.IndexFlatIP`), filters by `user_scope`, deletes a document, runs physical `compact()`, and confirms only retained scoped IDs are searchable.
- **Resumable LangGraph SSE, restart recovery, edit/reject/approve & workspace purge (`SR-04`, `TEAM-02`, `TEAM-06`):**
  - Streams real graph execution (`perceive -> plan -> act -> observe` across 4 attempts / 3 replanning rounds `-> vet -> rank -> generate`) into `approval_required`.
  - Restarts `WorkflowService` against the same SQLite WAL database and recovers `awaiting_approval` state for matching `X-InternIQ-Workspace` (`404` for cross-workspace requests).
  - Tests `POST /edit`: flags ungrounded claim (`profileFactsVerified: false`, version `2`), then verifies grounded revision (`profileFactsVerified: true`, version `3`).
  - Rejects stale `packet_version=1` with `409`; confirms `reject` writes `0` tracker events; confirms `approve` writes `1` SQLite tracker event.
  - Executes `purge_workspace("ws_demo")`, deleting checkpoints (`2` runs removed) so subsequent `GET /api/agent/runs/{run_id}` returns `404`.

---

## 2. Full Verification Commands

```bash
# Python unit + integration + API suite (297 passed)
.venv/bin/pytest tests/ -q

# Web typecheck, ESLint, and production build
cd web && npm run typecheck && npm run lint && npm run build

# Live Next.js <-> Python LangGraph E2E test
cd web && node --test tests/python-langgraph-e2e.test.mjs
```

---

## 3. Production Hosting Checklist (Manual Cloud Dashboard Actions)

Code and infrastructure manifests (`backend/Dockerfile`, `render.yaml`, `docker-compose.yml`, `web/.env.example`, `docs/deployment/Vercel_Neon.md`) are committed on `main`. To finish cloud deployment outside git:
1. Provision the Python service on Render from `render.yaml` with a persistent `/data` disk (`ENV=production`, `INTERNIQ_BACKEND_API_KEY=<secret>`, `INTERNIQ_ALLOWED_ORIGINS=https://<your-vercel-domain>`).
2. Configure matching Vercel server environment variables: `INTERNIQ_BACKEND_URL=https://<your-render-service>.onrender.com`, `INTERNIQ_BACKEND_API_KEY=<same-secret>`, plus Neon Postgres `DATABASE_URL` (coordinated with Sadiqua's storage schema).
3. Record the clean-setup walkthrough (`TEAM-02`: resume -> sources -> vet/rank -> packet -> reject -> approve -> tracker) and finalize course PDF/slide updates (`TEAM-01`..`TEAM-05`) with teammates.
