# P07 — Production Operations Verification

## Implemented Hardening
- **Shared multi-host source cache & provider quotas (`tools/fetchers/job_search.py`, `backend/maintenance.py`):**
  - `QueryCache` now supports shared `SQLiteBackend` and `NeonPostgresBackend` (auto-selected when `INTERNIQ_DATABASE_URL` or `DATABASE_URL` is configured and no explicit SQLite path is forced), using PostgreSQL/SQLite-compatible `INSERT ... ON CONFLICT(...) DO UPDATE` so multiple API/worker instances share cached public responses, daily quotas, and minimum provider request intervals atomically.
- **Truthful runtime readiness (`GET /api/health`) & operational telemetry (`GET /api/ops/metrics`):**
  - `GET /api/health` checks database connectivity (`SELECT 1`), production service auth (`INTERNIQ_BACKEND_API_KEY`), hosted model readiness (`hosted_provider_status()`), local pinned MiniLM embedding availability (`embedding_ready`), worker liveness (inline or active lease TTL in `workflow_worker_lease`), and durable checkpointer status (`postgres_durable` / `sqlite_durable` vs `in_memory`). Reports `"status": "degraded"` when any production gate fails and returns HTTP `503` under `/api/health?strict=true`.
  - `GET /api/ops/metrics` (protected by `_verify_service_key`) exposes PII-free `workflow_jobs` status counts, active worker lease TTL, `service_quotas` reservation counts, and HTTP request/error/average-latency telemetry.
- **Container packaging validation:** `tests/unit/test_api.py` asserts `docker-compose.production.yml` (`backend` + `worker` sharing `/data`, `INTERNIQ_INLINE_WORKER=0`) and `backend/Dockerfile` (`HEALTHCHECK`, offline MiniLM weights verification) consistency.

## Verification & External Limits
- Executed `.venv/bin/pytest tests/unit/test_job_search.py tests/unit/test_durable_jobs.py tests/unit/test_api.py tests/unit/test_workflows_api.py tests/unit/test_semantic_memory.py -q` (**60 passed**).
- Note: Local Docker Desktop daemon is unavailable (`docker_unavailable`), so live Linux container image builds/runs and live Neon/Render telemetry must be executed in CI or on the target container host.


## Follow-up correction after cac6291

The original interval read/check/write was not atomic under concurrent clients.
[The operations correction](OPERATIONS_CORRECTION_VERIFICATION.md) supersedes that
claim with one conditional reservation UPSERT, actual PostgreSQL concurrency
checks, observed idle-worker heartbeats and strict website readiness propagation.
Its larger 506/53/24 software check set remains separate from live hosted acceptance.
