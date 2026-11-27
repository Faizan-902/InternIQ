# InternIQ: Agentic Internship Assistant

> **Agentic AI Internship Discovery, Eligibility Verification, Ranking, and Application Preparation Assistant**
> *Team HumanBot — S-VYASA University × Newton School of Technology*

[![Python 3.11](https://img.shields.io/badge/python-3.11-blue.svg)](https://www.python.org/downloads/release/python-3110/)
[![Framework](https://img.shields.io/badge/orchestration-LangGraph-orange.svg)](https://github.com/langchain-ai/langgraph)
[![Validation](https://img.shields.io/badge/validation-Pydantic%20v2-green.svg)](https://docs.pydantic.dev/)
[![Embeddings](https://img.shields.io/badge/embeddings-all--MiniLM--L6--v2-purple.svg)](https://huggingface.co/sentence-transformers/all-MiniLM-L6-v2)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

---

## 👥 Team HumanBot Responsibilities

| Team Member | Domain & Modules | Key Ownership |
| :--- | :--- | :--- |
| **Mohd Faizan Khan** | **Evaluation & Verification** | **Deterministic Eligibility Engine** (`tools/eligibility.py`), **Transparent Hybrid Ranker** (`tools/ranker.py`), **Scam-Signal Detection** (`tools/scam_check.py`), **Document Generation & Claim Verifier** (`tools/docgen.py`, `agent/verifier.py`), **Evaluation Benchmarks & Scripts** (`eval/`, `tests/`) |
| **Samriddhi Raj** | **Agent Core & Interface** | LangGraph core workflow (`agent/graph.py`), Multi-source search planner (`agent/planner.py`), Execution limits & safety circuit breakers (`agent/limits.py`), Memory management (`agent/memory.py`), Streamlit UI (`app/ui.py`) |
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
│   ├── verifier.py         # Claim-level audit & zero-hallucination verifier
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

Use Node.js 22.3 or newer.

```bash
cd web
npm ci
npm run dev
```

Open [InternIQ](http://127.0.0.1:5174/) to explore Team HumanBot’s project, try the match demo, or open the student portal. The portal keeps your profile, preferences, drafts, and tracking data in this browser.

The Next.js service exposes API routes at `http://127.0.0.1:5174/api/`. Use `GET /api/opportunities` to read the practice catalog, `POST /api/profile/sample` to load a sample profile, or `POST /api/profile/upload` with a multipart PDF or DOCX file up to 5 MB. Route examples are in `web/tests/portal-api.test.mjs`.

The TypeScript routes run without API keys. The catalog includes illustrative requirements and dates plus labelled risk examples. The source importer accepts an HTTPS URL with optional posting text or a CSV. It reads public Greenhouse and Lever postings when their APIs are reachable. Missing eligibility requirements stay unverified. CSV headers include `title,company,url,description,location,deadline,required_skills,eligible_years,eligible_branches,min_gpa,gpa_scale`.

The résumé is parsed for the upload request. The Next.js service does not retain the uploaded file.

### Optional Python ranking service

Run the existing FastAPI backend locally:

```bash
source .venv/bin/activate
python -m uvicorn backend.main:app --host 127.0.0.1 --port 8000
```

Set `NEXT_PUBLIC_API_URL=http://127.0.0.1:8000` in `web/.env.local` and restart Next.js. The server may use the Python semantic ranking endpoint and falls back to the built-in scorer on failure. The HTTP API also runs without FastAPI.

### Production build and Vercel

```bash
cd web
npm run typecheck
npm run lint
npm run build
npm start
```

For Vercel, import the repository and set the Root Directory to `web`, the preset to **Next.js**, and the Node.js version to 22 or later. Configure `NEXT_PUBLIC_API_URL` only if a hosted FastAPI ranking service is available. Docker users can run `docker compose up --build` from the repository root and call [the catalog API on port 8000](http://127.0.0.1:8000/api/opportunities).

---

## 🧪 Verification Tests & Evaluation

### Run Test Suite
```bash
# From the repository root
pytest tests/ -v
# With the Next.js app running on port 5174
node --test web/tests/portal-api.test.mjs
```
Current local verification is recorded in [Faizan's completion evidence](docs/FAIZAN_WORK_COMPLETION_SUMMARY.md) and `docs/faizan_completion/pytest_results.xml`; use those dated artifacts rather than a stale fixed test count.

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


## Faizan's local completion update (27 November 2026)

Ranking now distinguishes confirmed presence, explicit absence and unknown skill evidence (`ranker_v2`). Coverage and unknown skills are displayed, and the new evidence fields survive SQLite reloads. MiniLM is pinned to an immutable revision; the actual backend and fallback are visible. See [ranking notes](docs/NOTES_TASK4_RANKER.md).

The complete Python workflow and draft API support real local-model generation with independent claim verification and bounded retry/fallback. The default stays offline and deterministic. To use the installed pinned Ollama model, export `LLM_PROVIDER=ollama` before starting Streamlit. See [drafting notes](docs/NOTES_TASK5_DOCGEN_VERIFIER.md). The separate Next.js workflow is not implicitly changed by this setting.

```bash
.venv/bin/python -m pytest -q
.venv/bin/python -m eval.run_eval --live-model --check
```

`requirements.lock.txt` captures the verified Python 3.11 macOS arm64 environment. Source/dataset hashes, preprocessing, weights, model revision, prompt version and actual runtime are saved in `eval/results/runtime_manifest.json`. Use `--output-dir` to keep another run separate.

Real participant collection and independent relevance review remain pending. Blank worksheets and the combined data-import command are in [the collection guide](docs/research_collection/README.md). `--require-human-study` intentionally fails until that evidence is supplied. The user subsequently authorized focused commits and publication of this verified update to GitHub.
