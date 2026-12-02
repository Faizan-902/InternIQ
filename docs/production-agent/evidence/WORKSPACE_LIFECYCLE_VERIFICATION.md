# Workspace closure and retention — 2 December 2026

Follow-up: [session expiry alignment](SESSION_EXPIRY_VERIFICATION.md) documents the subsequent frontend deadline binding, idle-cleanup configuration and newer test evidence. Remaining limits below describe this earlier increment.

Local and uncommitted. No production migration, deployment, commit or push was performed. These engineering checks do not establish legal compliance or production readiness.

## Implemented controls

Database triggers protect profile, preference, opportunity, draft, approval, tracker, feedback, audit, preparation, quota and workflow writes. Closure or expiry rejects late inserts/updates. Writes cannot renew the fixed backend 30-day deadline. Only internal global quota rows bypass workspace expiry. PostgreSQL guards hold a shared row lock within the write transaction; closure upserts also wait for an uncommitted first write. SQLite serializes write transactions.

Deletion acquires the graph-writer lease, closes the workspace before cleanup and revokes separate SQLite checkpoint registry/thread writes. Shared-backend checkpoint cleanup includes exact `workspace:run` identifiers and older raw run IDs. Cleanup failure leaves a closed, retryable workspace. Closed/expired owned requests receive HTTP 410, and cannot recreate that identity.

Minimal lifecycle and thread-revocation metadata remain to reject stale identities. They contain no resume, goal, draft, answer or credential. Their retention/policy review remains required. Empty vector `.lock` files remain for stable lock identity and contain no user content.

Shared-disk vector operations now hold reentrant thread and Unix advisory file locks. Semantic insertion checks the database lifecycle while holding that lock. Deletion refreshes the committed snapshot before compaction. A delayed vector writer was rejected after closure in the tested race. This does not implement multi-host vector storage or a cross-store transaction.

Persistent API/worker maintenance and `python -m backend.maintenance --once` now clean expired backend workspaces, relational data, checkpoints, semantic/legacy vectors, preparation and quotas. Public source-cache responses expire after six hours; provider counters older than seven days are pruned without requiring a new query. Busy workers defer cleanup. The persistent loop retries every five minutes; serverless requests alone are not a durable scheduler.

Legacy workspaces without lifecycle rows use the earliest available stored timestamp. Missing/malformed/future timestamps use migration time as an explicit bounded policy, not a claimed original session date. Existing deadlines are never extended by backfill.

## Actual evidence

| Verification | Result | Scope |
|---|---|---|
| Full Python regression | 412 passed in 16.51 seconds | Engineering fixtures; external numerical-thread settings removed |
| Focused native-default run | 20 passed | Actual installed pinned model |
| API, separate worker and retention CLI | 8 checks passed | Actual local processes; offline generation and synthetic listings |
| Disposable PostgreSQL 15.19 | 7 checks passed | Unix socket only; no hosted Neon changes |
| New lifecycle/maintenance modules | Ruff passed | Not a lint audit of every historical Python file |

`workspace-closure-local-http.json` includes API/worker restart, explicit approval and one tracker event, cursor isolation, deletion of worker-written vectors, closed-workspace rejection, and actual standalone retention CLI cleanup of expired synthetic records/cache data.

`workspace-postgres-local.json` rejects closed inserts, expired edits and namespaced checkpoint writes, preserves another workspace, and verifies closure waits for both an existing-workspace transaction and an uncommitted first write before erasure. Later resurrection writes fail. The temporary server was stopped. These checks exercise PostgreSQL SQL/locks, not Neon's HTTP transport or hosted schema privileges.

An earlier targeted run without numerical limits crashed in native OpenMP synchronization on macOS arm64. The application now configures bounded pools before loading native libraries and uses the documented PyTorch/FAISS thread APIs. The default is one thread. No `KMP_DUPLICATE_LIB_OK` or duplicate-runtime suppression is enabled. The final full regression passed with external OMP/MKL/OpenBLAS settings removed. Higher settings and the Linux container remain unverified.

## Commands and configuration

Use the same private `SQLITE_DB_PATH` or `INTERNIQ_DATABASE_URL`/`DATABASE_URL` as the API/worker, and keep `INTERNIQ_SOURCE_CACHE_DB` on persistent shared disk. `INTERNIQ_NUMERICAL_THREADS=1` is the verified macOS arm64 setting and default.

```sh
.venv/bin/python -m backend.maintenance --once
.venv/bin/python scripts/verify_durable_local.py --output docs/production-agent/evidence/workspace-closure-local-http.json
PYTHONPATH=. .venv/bin/python scripts/verify_workspace_postgres.py
```

## Remaining limits

Frontend Neon session expiry and backend first-write expiry are not yet one authoritative deadline. Frontend cleanup on access does not prove scheduled cleanup of idle frontend sessions. Hosted Neon transport/migration privileges, revocation-metadata policy and complete combined hosted acceptance remain unverified. Separately managed backups, platform logs/filesystem snapshots and downloaded copies cannot be assumed erased by this receipt. Successful hosted AI, live source authorization and real-user evaluation remain separate acceptance requirements.

Primary interfaces: [SQLite triggers](https://www.sqlite.org/lang_createtrigger.html), [PostgreSQL 15 row locks](https://www.postgresql.org/docs/15/explicit-locking.html#LOCKING-ROWS), [Python 3.11 file locks](https://docs.python.org/3.11/library/fcntl.html#fcntl.flock), [PyTorch thread limits](https://docs.pytorch.org/docs/2.15/generated/torch.set_num_threads.html), and [FAISS threading](https://github.com/facebookresearch/faiss/wiki/Threads-and-asynchronous-calls).
