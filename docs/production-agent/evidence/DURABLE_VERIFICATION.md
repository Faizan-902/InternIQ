# Durable execution verification — 2 December 2026

Local, uncommitted implementation. No deployment, push or hosted-model success is implied.

## Implemented behavior

Initial inputs and validated approval commands are committed to a private durable queue. An independent worker executes LangGraph with synchronous checkpoints. HTTP subscribers read ordered events and may disconnect without cancelling execution. Production defaults to a separate worker; development can explicitly enable the inline worker.

Expired review locks recover to awaiting approval. A live editor retains its lease, old tokens cannot unlock a new editor, and expired jobs cannot be relocked or resumed. Expired worker leases cannot publish completion even before another worker claims the job. Queued approvals bind to a server-computed SHA-256 identity of the opportunity, draft version, cover letter and resume bullets. Changed packet text is rejected even when the version number remains the same. Eligibility, scam signals and factual claims are rechecked before recording.

The retry cap permits three graph execution attempts; a fourth administrative claim records exhaustion before graph access. Persisted automated time survives recovery; human review waiting is excluded. An abrupt crash can leave a heartbeat-sized accounting gap. Unfinished nodes can repeat model/tool calls. The local checks do not establish distributed checkpoint fencing or exactly-once external side effects.

## Actual evidence

- The final Python regression passed **392 tests** in 12.39 seconds after the recovery and packet-binding changes. These are software tests, not participant measurements or hosted-model acceptance.
- `durable-local-http.json`: five passed checks from actual local API and separate worker processes, including disconnected subscriber, API restart, persisted approval, worker restart, one tracker event, cursor replay and cross-workspace denial. Synthetic fixtures and explicit deterministic development generation were used; no real application was submitted.
- `tests/unit/test_durable_jobs.py`: nine passed tests, covering the above ownership/recovery requirements, stale review recovery, expired worker rejection, expired job visibility, retry exhaustion and carried runtime.
- `tests/unit/test_pipeline.py`: actual graph tests reject changed content with an unchanged version and accept an unchanged content-bound packet. These are offline engineering fixtures.
- Frontend TypeScript, lint, production build and 21 unit tests passed after the durable stream changes. This is not a full final browser acceptance run.

## Running a dedicated worker

Use Python 3.11. The API and worker must share database/checkpoint configuration, service authentication, hosted model configuration and locally available pinned model files. For a persistent local disk setup:

```sh
export INTERNIQ_INLINE_WORKER=0
export SQLITE_DB_PATH=/absolute/private/data/interniq_app.db
export INTERNIQ_SOURCE_CACHE_DB=/absolute/private/data/source_cache.sqlite3
# Set ENV, LLM_PROVIDER, LLM_MODEL and provider credentials explicitly.
.venv/bin/python -m uvicorn backend.main:app --host 127.0.0.1 --port 8001
# In another terminal with the same environment:
.venv/bin/python -m backend.worker
```

`docker-compose.production.yml` defines an API and one worker with a shared persistent volume. It requires explicit service key, frontend origin, hosted model ID and gateway key. The image uses Python 3.11 and downloads the immutable MiniLM revision during image construction, then checks offline loading and 384 dimensions. Source cache also lives on the shared volume. Do not run this SQLite/FAISS layout across separate hosts. PostgreSQL support alone does not make local vector files shared.

Compose configuration validation passed using clearly artificial validation-only values. The local Docker daemon is unavailable, so the changed image has **not** been built or executed. Python dependency resolution in the container uses `requirements.txt`; the existing macOS arm64 lock is not a validated Linux image lock. A Linux image dependency manifest and image acceptance checks remain required.

## Remaining acceptance work

Hosted AI access still requires customer verification or another configured working provider. Live goal-dependent tool calls, final browser reconnect/approval flows, shared quota behavior under multi-host load, full retention/deletion concurrency, and final release reproducibility remain unverified. Real participant measurements and independently reviewed relevance labels are unavailable.
