# R02 Hosted Neon Privacy & Retention Cascade Verification

**Owners:** Sadiqua Parween & Samriddhi Raj (Team HumanBot)  
**Date:** 2026-12-02

## 1. Live Neon Database Migrations (`001`–`003`) & Python Backend Schemas

Executed `cd web && npm run db:migrate` AND `backend.maintenance --once` against the configured hosted Neon `DATABASE_URL`, initializing and verifying all **28 public Neon PostgreSQL tables** across Next.js (`interniq_workspaces`, `interniq_approvals`, `interniq_tracker_events`, `interniq_tracker_records`, `interniq_tracker_operations`) and Python (`profiles`, `opportunities`, `preferences`, `drafts`, `approvals`, `tracker_events`, `feedback`, `audit_log`, `runs`, `workflow_events`, `workflow_jobs`, `workflow_worker_lease`, `lg_checkpoints`, `lg_checkpoint_blobs`, `lg_checkpoint_writes`, `revoked_checkpoint_threads`, `workspace_lifecycle`, `preparation_sessions`, `preparation_assessments`, `service_quotas`, `quota`, `provider_interval`, `responses`):
- Next.js migrations: `001_workspace.sql`, `002_authoritative_tracker.sql`, `003_fixed_session_expiry.sql` (`interniq_keep_session_identity()` trigger `interniq_fixed_session_expiry`).
- Python persistence & preparation guards: `ApplicationTracker`, `WorkflowService`, `PreparationService`, `QueryCache`, and `workspace_lifecycle` PL/pgSQL `interniq_guard_workspace()` triggers.

## 2. Live Neon Immutability, Closure Guard & Cascade Deletion Verification

Verified directly against hosted Neon Postgres (using ephemeral test workspace identities cleaned up immediately after verification):
- **Next.js Workspace Schema:** Confirmed `interniq_fixed_session_expiry` raises `workspace_identity_and_expiry_are_immutable` (`P0001`) when attempting to modify `expires_at`, and confirmed deletion of expired workspaces cascades across `interniq_workspaces`, `interniq_tracker_records`, and `interniq_approvals` (`0` orphan rows remaining).
- **Python Backend Schema (`tools/persistence.py`, `tools/tracker.py`, `tools/fetchers/job_search.py`, `tools/workspace_lifecycle.py`):** Confirmed `Profile` roundtrip save/load on `NeonPostgresBackend`, `QueryCache.reserve()` Postgres quota lock, PL/pgSQL trigger enforcement blocking post-closure writes (`WorkspaceClosed`), and `delete_all_user_data()` deletion (`remaining_profile=None`).

## 3. Built Retention Route & Scheduler Configuration

- **Built Next.js Route Check (`web/scripts/verify-retention-route.mjs`):** Executed against `next build` production bundle; confirmed unauthenticated GET returns `401` with `Cache-Control: no-store`, and authenticated calls without complete backend/DB configuration fail closed with `503` without leaking `CRON_SECRET`. Receipt stored at [session-retention-next-local.json](session-retention-next-local.json).
- **Schedulers:** `web/vercel.json` schedules `/api/internal/retention` daily at `0 3 * * *` UTC; `.github/workflows/retention.yml` adds a fallback daily & `workflow_dispatch` runner checking HTTP `200` with `CRON_SECRET`.

## 4. Live Hosted Vercel Probe (`https://interniq-sigma.vercel.app`) & Rollout Boundary

Probed the live Vercel portal (`https://interniq-sigma.vercel.app`) and engine (`https://interniq-verification.vercel.app/health`) on 2026-12-03:
- **`GET /api/health`:** HTTP `200` (`{"status":"healthy","engine":"Python ranker_v2 and claim verifier","verificationConfigured":true}`).
- **Workspace Privacy Lifecycle & Deletion Cascade:** `POST /api/workspace` (`200`), `GET /api/workspace` (`200`), `DELETE /api/workspace` (`200`, `{"deleted":true}`), followed by `GET /api/workspace` returning `401` (`"Open your private workspace first."`).
- **Fail-Closed & CSRF Protections:** Cross-origin `POST /api/workspace` (`Origin: https://evil.example`) rejected with `403`; unauthenticated `GET /api/internal/retention` rejected with `401` (`Cache-Control: private, no-store`); invalid `PUT /api/workspace` & `POST /api/tracker/record` payloads rejected with `422`.
- **Remaining Host Deployment Boundary:** `interniq-verification.vercel.app/health` currently reports commit `c0feef7`, and `https://interniq-sigma.vercel.app/api/agent/runs/nonexistent` returns `404`, indicating the Vercel projects have not yet redeployed recent commits (`main` @ `1a1933f+`) and `INTERNIQ_BACKEND_URL`/`INTERNIQ_BACKEND_API_KEY`/`CRON_SECRET` cron execution against live Render/Vercel still requires host dashboard configuration.
