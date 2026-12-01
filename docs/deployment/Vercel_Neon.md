# InternIQ hosting: Vercel and Neon

The Next.js application runs on Vercel Node.js 22. Neon stores private workspaces and server-owned tracker records. Ranking, eligibility, risk checks, drafting and edited-claim verification call the authenticated stateless Python service at `interniq-verification.vercel.app`, built from canonical repository modules. Hosted Python is 3.12; the complete local project remains Python 3.11. The hosted service explicitly uses TF-IDF semantic fallback and deterministic generation. It does not run laptop Ollama or the full LangGraph workflow. See [verification integration](../FAIZAN_WEB_INTEGRATION.md). Demo listings remain illustrative.

## Resources and configuration

- Team: `faizans-projects-786`; project: `interniq`; GitHub repository: `Faizan-902/InternIQ`; root directory: `web`.
- Neon resource: `interniq-db`, provisioned through Vercel Marketplace on `free_v3` in `sin1`.
- `INTERNIQ_ENGINE_URL` and `INTERNIQ_ENGINE_SECRET` configure stateless server-to-server verification (`backend/portal_engine.py`).
- `INTERNIQ_BACKEND_URL` and `INTERNIQ_BACKEND_API_KEY` connect Next.js server routes (`web/src/server/pythonBackend.ts`) to the full Python LangGraph workflow service (`render.yaml` / `backend/Dockerfile`) via `X-InternIQ-Service-Key` and `X-InternIQ-Workspace` isolation. Never expose secrets through `NEXT_PUBLIC_` variables.
- Durable LangGraph checkpoints (`HybridSqliteCheckpointer`) survive Python restarts; deleting a workspace (`DELETE /api/workspace`) cascades to `DELETE /api/workspaces/{workspace_id}` to purge SQLite checkpoints, workspace run records, and scoped FAISS vectors.
- `DATABASE_URL` is server-only and supplied by the integration for development, preview and production. No connection strings belong in Git or client code.
- Local setup: `vercel link --project interniq --scope faizans-projects-786`, `vercel env pull .env.local --yes`, `npm ci`, `npm run db:migrate`, `npm run dev` (inside `web`).
- Migrations `web/migrations/001_workspace.sql` and `002_authoritative_tracker.sql` are repeatable and do not reset application data. Run migrations before shipping code that depends on them. Preview/development currently share the connected resource; tests use fresh anonymous sessions and delete their own rows.

## Data boundary

`POST /api/workspace` opens/resumes a session; `GET` retrieves its snapshot; `PUT` validates and conditionally updates its revision; `DELETE` deletes its row and session cookie. All responses prohibit caching. Mutations require a matching browser Origin/Host and reject cross-site requests. Session credentials are random 256-bit values in HTTP-only, SameSite=Strict, HTTPS-secure cookies. Only SHA-256 hashes are stored in the database. Ownership comes exclusively from that cookie, never a request body identifier. There is no account login or cross-device recovery: clearing the cookie loses access. Other users of the same browser session share its workspace.

Browser snapshots cannot create approval records. Server-issued packet seals bind verified text and provenance to the current workspace/profile/listing. Fresh Python checks and explicit confirmation precede consequential tracker writes. Atomic operation keys prevent duplicate confirmations; deleted records leave content-free operation tombstones. Full workspace deletion cascades through tracker records and operations. Legacy client-written entries are retained separately in workspace exports, not promoted to approved evidence.

Saved fields: parsed profile and preferences, imported listings, ranked opportunities, packet text and student-confirmed tracker records. Uploaded original résumé bytes are processed in memory and are not stored in Neon. Snapshots are capped at 1 MB; arrays and fields have explicit schema limits. A revision compare-and-update returns 409 rather than silently overwriting another tab. Offline edits remain in memory with a visible error and navigation warning; successful retry saves them. The portal no longer writes personal data to localStorage. Legacy localStorage snapshots are removed when a workspace opens and are not silently migrated to Neon.

These records are working state, not independent evidence of skill, application submission, real-world eligibility, or research outcomes. The application never submits applications. Students review packets and confirm actions; third-party applications stay on official employer sites.

## Retention and deletion

Session access has a fixed 30-day expiry. Expired rows are inaccessible and are purged when a new workspace is created. This is lazy cleanup, not a guaranteed time-of-deletion service: add a scheduled purge before adopting a contractual retention SLA. “Clear private workspace” deletes the active relational snapshot (including profile, listings, packets and tracker) and its cookie. The hosted app creates no vector index, checkpoints, persistent files or extra application backups. Provider-managed backup recovery windows remain controlled by Neon; downloaded documents are outside the application's deletion control. No claim of instant deletion from provider backups is made.

## Verification and rollback

- `npm run build` includes type checking and linting.
- With the built app running locally, `INTERNIQ_TEST_ORIGIN=http://127.0.0.1:5174 npm run test:api` exercises real Neon storage, isolation, CSRF rejection, malformed/oversized data, revision conflicts, read-after-delete, and the existing discovery/draft flow. Test records are synthetic and cleaned up.
- `npm audit` checks the authoritative npm lockfile.
- Browser QA checks sample-profile upload, discovery, reload persistence and deletion. These are software checks, not human-pilot evaluation results.
- Roll back application code to a previously successful Vercel deployment if needed. Keep the additive database schema; do not drop workspaces to roll back UI code. No secrets or student data should appear in deployment logs.

## Boundaries before wider public use

Anonymous sessions are suitable for this course prototype, not identity-verified multi-device accounts. Add an account authentication flow, per-account quotas and abuse controls before an unrestricted public launch. Vercel deployment protection should remain enabled for previews. Monitor Vercel and Neon free-tier allowances; no paid plan was selected. Full LangGraph website hosting still needs scoped run transport, durable checkpoints and cleanup. Rebuild/redeploy the separate verification service after canonical module changes; ordinary Next.js pushes do not update its bundle automatically.

Primary implementation sources: [Neon serverless driver](https://neon.com/docs/serverless/serverless-driver), [Neon Vercel integration](https://neon.com/docs/guides/vercel-native-integration), [Next.js cookies](https://nextjs.org/docs/app/api-reference/functions/cookies).
