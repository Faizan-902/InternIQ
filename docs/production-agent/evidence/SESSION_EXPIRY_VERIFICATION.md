# Session expiry alignment — 2 December 2026

Local, uncommitted work. No hosted migration, commit, push, deployment or schedule activation occurred.

## Behavior

The frontend database workspace row owns the browser deadline. Owned server-to-server calls now read that row and send `X-InternIQ-Workspace-Expires-At` with the existing private service key and scoped identity. The value is rounded down to integer epoch seconds, so the backend can expire up to one second earlier. Browser body fields are not accepted as authority.

The backend authenticates before processing this header, validates the deadline, and stores the earlier of the existing and supplied deadlines. Later calls cannot extend it or reopen a closed workspace. Production owned API requests require the trusted deadline; authenticated deletion can still clean legacy identities without it. Direct non-browser production integrations must provide the same server-owned deadline contract.

Migration `003_fixed_session_expiry.sql` makes frontend identity, creation time and expiry immutable while allowing normal snapshot/revision updates. Explicit statement markers keep its PL/pgSQL function intact in the migration runner. The migration was tested on disposable local PostgreSQL 15.19, not applied to Neon.

Opening a new browser session no longer bulk-deletes expired frontend rows before backend erasure. A protected cleanup endpoint selects at most 20 expired sessions per pass, calls Python erasure first, then conditionally deletes each still-expired frontend row. Foreign keys cascade approval/tracker data. Failed, deferred and unattempted sessions remain available as retry targets. Responses contain counts, not identities or private snapshots; incomplete work returns 503, never a success claim.

`web/vercel.json` configures a daily UTC schedule at 03:00. Actual scheduling is not verified by a local build. The persistent backend loop can also trigger cleanup every five minutes when configured; a shared database quota limits it to one trigger per five-minute window. This drains backlogs that exceed a daily bounded pass. Its origin must match `INTERNIQ_ALLOWED_ORIGINS`, credentials are server-only, redirects are rejected and response size/counts are validated. Provider-managed backups, filesystem snapshots, logs and downloaded copies remain separate retention boundaries.

## Verification

| Check | Result | Evidence limits |
|---|---|---|
| Complete Python regression | 417 passed in 16.04 seconds | Engineering fixtures; not live hosted generation |
| Frontend unit tests | 26 passed | Includes expiry validation, cleanup ordering/failure, cron auth and migration boundaries |
| Frontend lint, TypeScript/build | Passed | Local production build; no deployed runtime proof |
| Actual backend API/worker/maintenance processes | 9 checks passed | Includes authenticated deadline binding and no extension; synthetic offline fixtures |
| Actual built Next.js cleanup route | 2 checks passed | Unauthorized rejection and configured-secret failure with storage disabled |
| Disposable PostgreSQL | 10 checks passed | Includes immutable frontend expiry/identity and deletion cascades; not hosted Neon transport |
| New Python modules and Compose config | Ruff/config validation passed | Container image not executed |

Machine-readable receipts: `session-expiry-backend-http.json`, `session-retention-next-local.json`, `workspace-postgres-local.json`. Worker callback tests use an explicitly injected mock HTTP transport to exercise error/redirect limits; they are not evidence of actual hosted cron execution.

## Configuration and commands

Set the frontend's server-only `CRON_SECRET` to a random 32–256 character value. To enable the persistent worker trigger, configure the same `CRON_SECRET`, `INTERNIQ_FRONTEND_ORIGIN` and matching `INTERNIQ_ALLOWED_ORIGINS` on the backend. Retain the existing `INTERNIQ_BACKEND_URL` and `INTERNIQ_BACKEND_API_KEY` on the frontend. Secrets must never use `NEXT_PUBLIC_`.

Apply the reviewed frontend migration to the intended database before enabling this release; this command is documented, **not executed against the user's Neon database**:

```sh
cd web
npm run db:migrate
```

The Vercel project must use `web` as its Root Directory for this `vercel.json`. No root directory, cron secret or deployment setting was changed remotely. Other hosting can invoke the same protected GET endpoint with `Authorization: Bearer <server-only secret>` on a persistent scheduler.

Local verification:

```sh
.venv/bin/python -m pytest -q
node web/scripts/verify-retention-route.mjs
PYTHONPATH=. .venv/bin/python scripts/verify_workspace_postgres.py
```

The local route verifier requires a prior frontend production build, uses Node 22, disables external database/backend access, and stops only its own local server. It does not exercise successful Next.js→Neon→Python cleanup.

## Remaining acceptance

Successful combined Next.js→database→Python cleanup, real Neon HTTP transport/migration privileges, deployed scheduler invocation, operational backlog monitoring and the minimal revocation-record retention policy remain unverified. Hosted model access, authorized broad search, final browser acceptance and real participant/independent relevance evaluation remain separate requirements. No production-readiness or achieved user-study target is claimed.

Vercel schedule/auth pattern: [official Cron management documentation](https://vercel.com/docs/schedules/cron-jobs/manage-cron-jobs). The deployment guidance skill was used only for local configuration; no release action was taken.
