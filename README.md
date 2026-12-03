# InternIQ: Agentic Internship Assistant

> **Agentic AI Internship Discovery, Eligibility Verification, Ranking, and Application Preparation Assistant**
> *Team HumanBot — S-VYASA University × Newton School of Technology*

[![Python 3.11](https://img.shields.io/badge/python-3.11-blue.svg)](https://www.python.org/downloads/release/python-3110/)
[![Framework](https://img.shields.io/badge/orchestration-LangGraph-orange.svg)](https://github.com/langchain-ai/langgraph)
[![Validation](https://img.shields.io/badge/validation-Pydantic%20v2-green.svg)](https://docs.pydantic.dev/)
[![Embeddings](https://img.shields.io/badge/embeddings-all--MiniLM--L6--v2-purple.svg)](https://huggingface.co/sentence-transformers/all-MiniLM-L6-v2)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

---

## Live deployment

[Open InternIQ](https://interniq-sigma.vercel.app). The production website now connects to a private Python API, a separate continuously running workflow worker, Gemini and Neon PostgreSQL in Singapore. The reviewed schema migration and service configuration were applied with the user's release authorization. Preview deployments remain disabled to isolate production storage; the obsolete standalone verification project is paused.

The website uses the canonical `ranker_v2`, pinned MiniLM embeddings and evidence-aware skill explanations. Real hosted checks have exercised consented résumé extraction, model-generated packets, unsupported-claim blocking, explicit human approval, duplicate rejection, tracker persistence and workspace isolation using synthetic applicants. Safe review-needed roles receive relevance scores without becoming eligible for packet generation. Private match feedback can be saved in discovery details and is included in export/deletion. Optional feedback-adjusted ranking is off by default; the graph uses one latest assessment per role with versioned weights, while eligibility rules remain mandatory. Production does not silently substitute deterministic generation. Health reports configuration readiness; actual inference is verified separately.

Latest checks: **578 Python tests**, **78 frontend tests**, typecheck, lint and production build passed. The current native Linux CI run also passed 578 Python tests and 78 frontend tests. Earlier offline Linux ARM64 and emulated AMD64 images passed 552 tests each; those older images are historical packaging evidence, not the current deployed image. Current authored-fixture evaluation is in `eval/results/batched_erasure_2026_12_03/`. GitHub CI verifies native Linux Python, Node checks and the production build; live model/browser receipts are separate.

Discovery reads ten configured Greenhouse and Lever employer boards plus authorized Himalayas keyword search and student-supplied sources. A deployed run using the supplied résumé retrieved 73 live postings and returned nine skills-based candidates with explicit eligibility review reasons. Adzuna remains disabled because no authorized account is available. Missing deadlines and unparsed requirements remain review cases. Employer identity and universal search coverage are not guaranteed. Application submission remains a manual student action.

See [current verification](docs/production-agent/CURRENT_STATUS.md), [hosted release evidence](docs/production-agent/HOSTED_RELEASE.md) and [deployment operations](deployment/README.md). Real participant timings, independently reviewed relevance labels, team contribution confirmation and complete individual AI-use statements remain outstanding academic evidence. The 90% recovery target is not established by the authored-fixture protocol's 7/10 full recoveries.

Current submission: [three-page project report](deliverables/InternIQ_Final_Submission/InternIQ_Project_Report_3_Pages.pdf), [editable report](deliverables/InternIQ_Final_Submission/InternIQ_Project_Report_3_Pages.html) and [source bundle](deliverables/InternIQ_Final_Submission/InternIQ_Final_Submission.zip). This follows the supplied maximum 2–3-page requirement. The [presentation](deliverables/InternIQ_Team_Completion_Output/InternIQ_Presentation_Updated.pdf) and earlier report/proposal files remain preserved.

Start local services with `.venv/bin/python scripts/run_local.py` using Node 22; see [local startup](docs/production-agent/LOCAL_START.md). Private environment files and original personal PDFs are excluded from Git and deployment uploads.

## 👥 Team HumanBot Responsibilities

| Team Member | Domain & Modules | Key Ownership |
| :--- | :--- | :--- |
| **Mohd Faizan Khan** | **Evaluation & Verification** | **Deterministic Eligibility Engine** (`tools/eligibility.py`), **Transparent Hybrid Ranker** (`tools/ranker.py`), **Scam-Signal Detection** (`tools/scam_check.py`), **Document Generation & Claim Verifier** (`tools/docgen.py`, `agent/verifier.py`), **Evaluation Benchmarks & Scripts** (`eval/`, `tests/`) |
| **Samriddhi Raj** | **Agent Core & Interface** | LangGraph core workflow & durable checkpoints (`agent/graph.py`, `agent/pipeline.py`, `agent/checkpointer.py`), Multi-source search planner (`agent/planner.py`), Execution limits & pause/token budgets (`agent/limits.py`), FAISS memory management (`agent/memory.py`), FastAPI workflow service & Next.js Portal Integration (`backend/workflows.py`, `web/`) |
| **Sadiqua Parween** | **Data & Application Tools** | Authorized source fetchers & connectors (`tools/fetchers/`), Resume/profile parser (`tools/parser.py`), Listing normalization & deduplication, Application packet builder (`tools/packet.py`), SQLite tracker (`tools/tracker.py`) |

---

## 🏗️ Repository Architecture

```
InternIQ/
├── app/
│   ├── ui.py               # Streamlit web application
│   └── cli.py              # CLI evaluation and runner
├── agent/
│   ├── graph.py            # LangGraph state machine & 9-stage loop
│   ├── planner.py          # Search query & source planner
│   ├── verifier.py         # Claim-level audit against confirmed profile evidence
│   ├── memory.py           # Profile, episodic & run working state
│   └── limits.py           # Per-run execution caps & circuit breakers
├── tools/
│   ├── schemas.py          # Strongly-typed Pydantic v2 schemas
│   ├── eligibility.py      # Hard constraint deterministic eligibility engine
│   ├── ranker.py           # Hybrid ranker (Skills, Semantic, Preference, Deadline)
│   ├── scam_check.py       # Heuristic scam-signal detection engine
│   ├── docgen.py           # Grounded resume bullets & cover letter generator
│   ├── parser.py           # Profile and resume extraction
│   ├── fetchers/           # Authorized feed connectors & CSV importer
│   ├── packet.py           # Field-by-field student review packet builder
│   └── tracker.py          # SQLite local persistence & audit logging
├── backend/
│   ├── main.py             # FastAPI service for LangGraph runs & workspace API
│   ├── portal_engine.py    # Stateless canonical ranker & claim-verifier adapter
│   └── workflows.py        # Durable checkpoint & stream orchestration
├── web/                    # Next.js 15 student portal & API routes (Vercel)
│   └── src/
│       ├── app/            # App Router pages & HTTP API routes
│       ├── features/       # Student workflow screens (profile, discovery, packets, apply, tracker, workspace)
│       ├── components/     # Shared layout shell, landing page & UI primitives
│       ├── lib/            # Domain API clients, PDF/ICS exports & sync helpers
│       ├── server/         # Server validation, Neon persistence & workflow adapters
│       ├── store/          # Zustand client state
│       └── types/          # Shared TypeScript domain models
├── eval/
│   ├── labelled_listings.csv   # Benchmark dataset (40+ labelled opportunities)
│   ├── run_eval.py             # Evaluation harness (Precision@10, Confusion Matrix)
│   └── results/                # Evaluation reports and metric dumps
├── tests/
│   ├── unit/               # Deterministic unit test suite
│   └── scenarios/          # End-to-end failure injection and recovery tests
├── docs/                   # Implementation notes and sync documentation
├── config.example.env      # Example environment configuration
├── requirements.txt        # Python dependency manifest
└── pyproject.toml          # Project metadata & configuration
```

---

## 🚀 Getting Started

### 1. Prerequisites
- Python 3.11+
- `uv` (recommended) or standard `venv` + `pip`
- Git

### 2. Setup Virtual Environment & Install Dependencies
```bash
# Clone the repository
git clone https://github.com/Faizan-902/InternIQ.git
cd InternIQ

# Using uv (fastest)
uv venv .venv --python 3.11
source .venv/bin/activate
uv pip install -r requirements.txt

# Or using standard venv
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

## InternIQ website and HTTP API

Start with the [frontend code map and explanation guide](web/README.md).

Use Node.js 22.x.

```bash
cd web
npm ci
npm run dev
```

Open [InternIQ](http://127.0.0.1:5174/) to explore Team HumanBot’s project, try the match demo, or open the student portal. The portal stores a private browser-linked workspace in Neon.

The Next.js service exposes API routes at `http://127.0.0.1:5174/api/`. Use `GET /api/opportunities` to read configured live/imported opportunities, `POST /api/profile/sample` to load a sample profile, or `POST /api/profile/upload` with a multipart PDF or DOCX file up to 5 MB. Route examples are in `web/tests/portal-api.test.mjs`.

Students do not need API keys; the server requires the private verification-service and Neon configuration described in `web/README.md`. The catalog includes illustrative requirements and dates plus labelled risk examples. The source importer accepts an HTTPS URL with optional posting text or a CSV. It reads public Greenhouse and Lever postings when their APIs are reachable. Missing eligibility requirements stay unverified. CSV headers include `title,company,url,description,location,deadline,required_skills,eligible_years,eligible_branches,min_gpa,gpa_scale`.

The résumé is parsed for the upload request. The Next.js service does not retain the uploaded file.

### Full Python LangGraph workflow backend

Run the authenticated FastAPI backend locally or via `render.yaml` / `backend/Dockerfile`:

```bash
source .venv/bin/activate
INTERNIQ_BACKEND_API_KEY=dev-local-service-key python -m uvicorn backend.main:app --host 127.0.0.1 --port 8001
```

Configure server-side `INTERNIQ_BACKEND_URL=http://127.0.0.1:8001` and `INTERNIQ_BACKEND_API_KEY=dev-local-service-key` in `web/.env.local` (never prefix secrets with `NEXT_PUBLIC_`). When configured, Next.js streams actual LangGraph workflow execution (`perceive -> plan -> act -> observe/replan -> vet -> rank -> generate -> approve/reject -> record`), persists durable SQLite checkpoints across server restarts, enforces per-workspace isolation (`X-InternIQ-Workspace`), and coordinates checkpoint/FAISS deletion with `DELETE /api/workspace`.

### Production build, Vercel, and Render

```bash
cd web
npm run typecheck
npm run lint
npm run build
npm start
```

The deployed Vercel application uses the repository root and root `vercel.json` to build the Next.js frontend, private Python container and separate workflow daemon. A service binding supplies the private backend URL; server credentials and shared Neon storage are configured as described in [deployment operations](deployment/README.md). The historical standalone `web`/Render configuration is not the current production setup. Docker users can run `docker compose up --build` from the repository root to start both Next.js (`8000`) and FastAPI (`8001`).

---

## 🧪 Verification Tests & Evaluation

### Run Test Suite
```bash
# From the repository root
pytest tests/ -v
# With the Next.js app running on port 5174
node --test web/tests/portal-api.test.mjs
# With both Next.js and Python FastAPI backend running
node --test web/tests/python-langgraph-e2e.test.mjs
```
Historical test snapshot: **483 / 483 PASSED** across Python unit and scenario suites (`OMP_NUM_THREADS=1 .venv/bin/pytest -q`) and **52 / 52 PASSED** in `web` unit tests (`npm run test:unit`, plus `typecheck`, `lint`, and `build`; verified December 2026). Architecture scope and honest blocker boundaries are documented in [R05 scope and architecture](docs/R05_SCOPE_AND_ARCHITECTURE.md), benchmark outputs in [evaluation report](eval/results/evaluation_report.md), frontend checks in [frontend verification](docs/frontend_verification/README.md), and individual logs in [Faizan's completion evidence](docs/FAIZAN_WORK_COMPLETION_SUMMARY.md) and [Samriddhi's completion evidence](docs/SAMRIDDHI_WORK_COMPLETION_SUMMARY.md).

### Run Evaluation Suite
```bash
python -m eval.run_eval
```
The executed fixture benchmark, four-query synthetic challenge, 20-task protocol, 10 injected failures and per-claim audits are in [the evaluation report](eval/results/evaluation_report.md). These software results do not establish real student time savings or user satisfaction.

---

## 📚 Implementation Notes for Team HumanBot

Detailed task-by-task documentation and integration guides authored by **Mohd Faizan Khan**:
- [Master Work Completion Summary](docs/FAIZAN_WORK_COMPLETION_SUMMARY.md)
- [Task 1: Repository Initialization & Shared Schemas](docs/NOTES_TASK1_SETUP.md)
- [Task 2: Deterministic Eligibility Verification Engine](docs/NOTES_TASK2_ELIGIBILITY.md)
- [Task 3: Heuristic Scam-Signal Detection Engine](docs/NOTES_TASK3_SCAM_CHECK.md)
- [Task 4: Hybrid Matching & Transparent Ranking Engine](docs/NOTES_TASK4_RANKER.md)
- [Task 5: Grounded Document Generator & Claim Verifier](docs/NOTES_TASK5_DOCGEN_VERIFIER.md)
- [Task 6: Evaluation Benchmarks, Harness & Scenario Tests](docs/NOTES_TASK6_EVALUATION.md)
- [Evaluation Report Markdown](eval/results/evaluation_report.md)


### Full Python workflow and pilot collection

The complete verification and approval graph is available through POST /api/agent/run on the optional Python backend. It streams actual node results, pauses for packet review, and records a confirmed decision through SQLite. See [Application pipeline](docs/APPLICATION_PIPELINE.md) for the Python schemas and resume endpoint.

The pilot harness can generate blank counterbalanced records and analyze supplied measurements. The repository's pilot results use synthetic sessions. Actual participant sessions are still required. See [Pilot study collection protocol](docs/PILOT_STUDY_PROTOCOL.md).

Final currency-safety increment `a01415b`: foreign-currency stipends cannot pass or fail a monthly INR hard minimum without verified comparable evidence. Both low and high foreign amounts require review. The local full suite passed 576 tests; hosted and Linux evidence are recorded separately.
