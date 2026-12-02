# R02 Hosted Neon Privacy & Retention Cascade Verification

**Owners:** Sadiqua Parween & Samriddhi Singh (Team HumanBot)  
**Date:** 2026-12-02

## 1. Live Neon Database Migrations (`001`–`003`)

Executed `cd web && npm run db:migrate` against the configured hosted Neon `DATABASE_URL`, completing `Neon workspace migration complete.` for:
- `001_workspace.sql` (`interniq_workspaces`, `interniq_approvals`, `interniq_tracker_events` with `ON DELETE CASCADE`)
- `002_authoritative_tracker.sql` (`interniq_tracker_records`, `interniq_tracker_operations` with `ON DELETE CASCADE`)
- `003_fixed_session_expiry.sql` (`interniq_keep_session_identity()` trigger `interniq_fixed_session_expiry`)

## 2. Live Neon Immutability & Cascade Deletion Verification

Verified directly against hosted Neon Postgres (using ephemeral synthetic `sha256` workspace identity cleaned up immediately after verification):
- Verified all 5 tables exist: `interniq_approvals`, `interniq_tracker_events`, `interniq_tracker_operations`, `interniq_tracker_records`, `interniq_workspaces`.
- Verified trigger `interniq_fixed_session_expiry` is active and raises `workspace_identity_and_expiry_are_immutable` (`P0001`) if `UPDATE interniq_workspaces` attempts to alter `expires_at` or `session_hash`.
- Verified expired row detection (`expires_at <= now()`) and cascading deletion across `interniq_workspaces`, `interniq_tracker_records`, and `interniq_approvals` (`0` orphan rows remaining).

## 3. Built Retention Route & Scheduler Configuration

- **Built Next.js Route Check (`web/scripts/verify-retention-route.mjs`):** Executed against `next build` production bundle; confirmed unauthenticated GET returns `401` with `Cache-Control: no-store`, and authenticated calls without complete backend/DB configuration fail closed with `503` without leaking `CRON_SECRET`. Receipt stored at [session-retention-next-local.json](session-retention-next-local.json).
- **Schedulers:** `web/vercel.json` schedules `/api/internal/retention` daily at `0 3 * * *` UTC; `.github/workflows/retention.yml` adds a fallback daily & `workflow_dispatch` runner checking HTTP `200` with `CRON_SECRET`.

## 4. Open Remote Infrastructure Boundary

- Live end-to-end execution of the scheduled cron trigger against the remote hosted Vercel deployment + Render backend instance (with `CRON_SECRET`, `INTERNIQ_FRONTEND_ORIGIN`, and `INTERNIQ_BACKEND_API_KEY` set in cloud project dashboards) must be verified by an operator with cloud dashboard credentials.
