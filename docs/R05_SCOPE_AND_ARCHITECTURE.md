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
