# R05 — Scope Boundaries, Architecture Alignment & Preparation Scope-Trim

## 1. Current Production Architecture (Next.js + Python FastAPI + Durable Worker)
InternIQ operates across a split Next.js + Python architecture (with the local Streamlit prototype retained in `app/ui.py` for offline reference only):

```mermaid
flowchart LR
    U["Student Browser"] --> N["Next.js 15 App Router + Portal UI (web/)"]
    N -- "Workspace Session & Neon Tracker" --> PG["Neon PostgreSQL"]
    N -- "Authenticated Server Proxy (INTERNIQ_BACKEND_API_KEY)" --> F["FastAPI API (backend/main.py)"]
    F -- "Durable Job Queue & Leases (tools/jobs.py)" --> W["Durable Worker (backend/worker.py)"]
    W -- "LangGraph 9-Stage State Machine (agent/pipeline.py)" --> G["Planner / Vet / Rank / Gen / Interrupt / Record"]
    G -- "Hybrid Checkpoints + FAISS Vectors + Quotas" --> ST["SQLite WAL or Neon Postgres"]
    G -. "OpenAI-Compatible Hosted AI (blocked on billing without key)" .-> LLM["Vercel / Gemini / Groq / OpenAI"]
```

## 2. Explicit Scope-Trim (P06 Preparation Assistant & Future Items)
To keep verification truthful and aligned with working deliverables:
- **In-Scope & Verified (Contract + Persistence + UI):**
  - Explicit student consent (`422` without consent) and confirmed profile (`409` if unconfirmed) before preparation calls.
  - Personalized 3-question + task sets separating `confirmed`, `explicitly_absent`, and `unknown` skill topics with contact PII stripped.
  - Excerpt-checked rubric scoring with uncertain criteria excluded from denominator and explicit advisory disclaimer.
  - Atomic shared quota counters (`20/hr` workspace, `200/hr` global), workspace isolation (`404` cross-workspace), reload restore, and full managed deletion.
- **Explicitly Scope-Trimmed / Deferred from R05 MVP:**
  - Live hosted LLM outputs for preparation Q&A until Vercel AI Gateway billing verification or an alternative provider API key (`GEMINI_API_KEY`, `OPENAI_API_KEY`, `GROQ_API_KEY`) is provisioned.
  - Live timed/proctored interview simulators, audio/video speech scoring, sandboxed live code execution, and automated application submission (`Apply on official portal` remains manual student-confirmed).
  - Real student paired time-saving studies and independently reviewed relevance labels remain open external course collection tasks (`docs/research_collection/`).

## 3. Verified Post-Integration Metrics, Team Contributions, AI-Use & Source Reconciliation

### Verified Software & Infrastructure Checks (2026-12-02)
- **Full Python Regression Suite (`pytest tests/ -q`):** `490 / 490 PASSED` across `tests/unit/` and `tests/scenarios/`.
- **Web Application Verification (`cd web && npm run typecheck && npm run lint && npm run test:unit && npm run build`):** `54 / 54` Node unit tests passing, zero TypeScript/ESLint errors, clean production Next.js build.
- **Frozen Evaluation & Acceptance Harness (`eval/run_eval.py`):** `42/42` (`100.00%`) eligibility accuracy (`0/16` ineligible FP, `0/2` unknown FP), `10/10` original `P@10` (`1.0` hybrid vs `0.95` embedding macro `P@10` across 4 synthetic queries / 48 listings), `0/100` unsupported claims (`2/2` unsupported controls rejected), `20/20` scripted tasks, `10/10` injected failures (`7` fallback recoveries, `3` safe escalations). *Software fixtures validate deterministic/agent contracts; they do not substitute for `R04` real participant data.*
- **Live Neon & Public ATS Checks:** Hosted Neon Postgres migrations `001`–`003`, `interniq_fixed_session_expiry` immutability trigger, and cascade deletions verified; live read-only `GreenhouseConnector` verified on public `vercel` (`84` jobs) and `5 MB` size enforcement on `stripe`/`cloudflare`.

### Team Contribution Reconciliation (Team HumanBot)
- **Samriddhi Raj:** LangGraph workflow (`agent/graph.py`, `agent/pipeline.py`), execution budgets (`agent/limits.py`), FAISS vector memory (`agent/memory.py`), hybrid SQLite checkpointer (`agent/checkpointer.py`), Next.js 15 portal & workflow integration (`web/`), `P01` hosted multi-provider adapters (`tools/hosted_llm.py`), `P03` adaptive LLM planning, `P05` ATS packet lifecycle, `P06` preparation assistant contract, `P07` durable job queue & shared ops limits, `R02` schema migrations & retention route, and `R05` architecture reconciliation.
- **Sadiqua Parween:** Multi-format resume parser & deterministic experience extraction (`tools/parser.py`, `P04`), quote-grounded AI resume schema/boundaries & OCR out-of-scope handling (`tools/resume_intelligence.py`, `P04`), authorized public connectors (`tools/fetchers/greenhouse.py`, `lever.py`, `url_import.py`, `job_search.py`, `P02`), SSRF URL firewall & aggregator-to-original link resolution (`url_safety.py`, `application_url.py`, `R01`), custom Greenhouse two-way domain binding (`source_freshness.py`, `web/src/server/atsVerification.ts`, `R01`), DPDP/GDPR SQLite & Neon cascading deletion/scheduler verification (`tracker.py`, `R02`), application packet builder (`tools/packet.py`), and source authorization/course report reconciliation (`R05`).
- **Mohd Faizan Khan:** 3-state eligibility verification engine (`agent/eligibility.py`), scam risk detector (`tools/scam_check.py`), skill-evidence weighting & hybrid ranker v2 (`agent/ranker.py`, `FK-01`), synthetic acceptance & Ollama live-model evaluation harness (`eval/run_eval.py`, `eval/acceptance.py`, `FK-02`/`FK-03`), MiniLM reproducibility locking (`eval/reproducibility.py`, `FK-04`), two-reviewer worksheet tooling (`eval/review_labels.py`, `docs/research_collection/`), and claim verifier (`agent/verifier.py`).

### AI-Use Disclosures & Source Permissions Summary
- **AI-Use Disclosures:** LLMs are used strictly inside bounded, schema-validated roles: (`a`) quote-grounded resume extraction (`tools/resume_intelligence.py`) requiring explicit consent and verbatim quotes in source text, (`b`) optional hosted/local query planning (`agent/planner.py`) constrained to permitted sources, (`c`) optional grounded packet drafting (`agent/generator.py`) audited post-hoc by `ClaimVerifier` (`max 2` repair retries), and (`d`) preparation question rubrics (`tools/preparation.py`). Every LLM path falls back cleanly to deterministic implementations; no automated submission occurs, and live hosted LLM calls were not executed due to missing local provider billing/API keys. Coding assistance tools were used during development, while architecture design, security guardrails, database checks, and test suites (`490` Python / `54` Web) were directly executed and verified.
- **Source Permissions Summary (`docs/SOURCE_AUTHORIZATION_REGISTER.md`):** Public read-only Greenhouse/Lever APIs and user-supplied CSV/URL imports are permitted (`POST` excluded); Adzuna remains `not_configured` without external credentials (`ADZUNA_APP_ID`, `ADZUNA_APP_KEY`); Remotive terms were verified (`github.com/remotive-com/remote-jobs-api`) and kept disabled (`REMOTIVE_ENABLED=0`) until operator attribution/backlink UI acceptance; AICTE remains strictly `not_authorized`.

- **Reconciled Deliverables:** Technical report (`docs/InternIQ_3Page_Report.pdf`, 4 pages) and updated 8-slide deck (`docs/InternIQ_Final_Presentation.pdf`).

### Honest External Blockers (Open Non-Software Dependencies)
- `R04`: Consented paired timings (`5–10` students), satisfaction surveys, and independent human relevance/résumé-accuracy annotations (`docs/research_collection/`).
- `P02` / `P01` / `R02` cloud ops: Adzuna API credentials, hosted LLM API key / AI Gateway billing, redeploying the live Vercel (`interniq-sigma.vercel.app`) & Render builds to `main` (`c0feef7` is currently served on `interniq-verification.vercel.app`), and triggering `/api/internal/retention` with host `CRON_SECRET`.
