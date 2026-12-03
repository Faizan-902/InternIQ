# Vercel release candidate - not deployed

`vercel.candidate.json` is a reviewable configuration for a repository-root deployment. It is intentionally outside the live root configuration. It passed the current official Vercel JSON schema on 3 December 2026; a schema pass is not a Vercel build or hosted runtime result.

The candidate composes the Next.js website, a private container API and one continuous workflow daemon. Only the frontend has a public rewrite. A runtime service binding supplies `INTERNIQ_BACKEND_URL`; the existing service-key authentication remains required. Services, Container Runtime and Daemons are beta features. Daemons require Linux AMD64 and external durable storage, have no preview instances, and have plan-dependent quotas. The AMD64 CPU image passed 552 tests under local Docker emulation, with networking disabled; this is not native Vercel execution.

## Release changes requiring the user's approval

1. Review and commit the focused source changes, then publish the branch. Keep private environment files, user databases, model caches and original personal PDFs out of commits.
2. Change the Vercel project root to the repository root and activate the reviewed candidate as root `vercel.json`. Retain the frontend route handlers and retention cron. Do not deploy the obsolete `render.yaml`: it describes a deterministic-only single service and does not satisfy this release architecture.
3. Configure production server variables privately: `ENV=production`, `INTERNIQ_INLINE_WORKER=0`, `PORT=8000`, the verified Gemini provider/model/key, `LLM_MAX_OUTPUT_TOKENS=2400`, `LLM_TIMEOUT_SECONDS=30`, exact allowed frontend origins, a shared backend service key, and matching engine/worker Neon storage. Set `SQLITE_DB_PATH=/tmp/interniq-engine.db` only as an ephemeral cache prefix; Neon must be the actual relational/checkpoint backend. Keep model secrets out of `NEXT_PUBLIC_*`.
4. Remove stale manually configured `INTERNIQ_ENGINE_URL` and `INTERNIQ_ENGINE_SECRET` overrides. The engine adapter derives `/verification` from the binding and uses the shared backend key. A binding grants network access; it does not replace application authentication. Verify the actual binding URL passes the existing HTTPS policy; do not relax transport checks speculatively.
5. Quiesce older API/worker writers and review/apply the current schema initialization and source reservation-ledger migration against a controlled backup. A read-only Neon inventory found 28 public tables, including workflow/checkpoint/workspace tables, but **no `source_request_reservations` table**. No migration was executed here. Table names alone do not establish compatible columns, indexes, triggers or privileges.
6. Confirm beta availability, runtime/image limits, resource settings and region against the actual account. Candidate region `iad1` and 2 GiB worker memory are proposed initial settings; choose the region near the verified Neon database and evaluate cost and memory. Hobby quotas may stop a continuous daemon before month end. Do not represent that as uninterrupted production availability.
7. Deploy, then execute live acceptance and observe strict readiness. Preview runs cannot prove daemon behavior. Record actual image/deployment IDs and fresh counts.

## Required hosted acceptance after deployment

Use consented synthetic data to test upload/quote review, profile confirmation, two goals, source traces, eligibility and unknown handling, canonical ranking, grounded drafting, unsupported edits, explicit approval, duplicate approval, tracker reload and preparation. Verify cross-workspace isolation and managed deletion, provider failure, changed/expired sources, worker restart/lease recovery, readiness degradation and load limits. Run and observe a real scheduled retention pass. Check ephemeral FAISS cache reconstruction against persisted workspace data; local disk must never be the sole durable record in Vercel.

Shared SQL tombstones block closed-workspace access immediately. Each process now sweeps up to 128 local vector scopes per five-minute maintenance cycle, rotating through larger caches. Revoked, expired or unowned cache entries are deleted and compacted. Separate-cache tests verify removal after another instance closes a workspace, active-scope preservation, disk reload and safe handling of database outages. Physical cache deletion across hosts is therefore eventual, not a synchronous global acknowledgement; verify sweeps on every deployed instance and document the observed completion interval.

Adzuna stays disabled because the user has no account. Current employer API coverage is scoped to configured boards and their documented filters; model-generated query text does not turn those feeds into universal search. The latest two-goal receipt returned 35 internships, all without deadlines, with 19 unknown and 16 ineligible for the synthetic profile. No live eligible-packet success is claimed from that run.

Participant timings, independent relevance labels, confirmed team contributions and full individual AI-use disclosures remain separate outstanding evidence. The 90% recovery target is not achieved by the synthetic protocol's 7/10 full recoveries; three safe escalations are reported separately.

## Official contracts checked

- [Services configuration](https://vercel.com/docs/services/config-reference) and [service bindings](https://vercel.com/docs/services/bindings): roots, container entrypoints, private routing and runtime URLs.
- [Container Runtime](https://vercel.com/docs/functions/runtimes/container): Docker packaging, port configuration and scale-down behavior.
- [Daemon configuration](https://vercel.com/docs/daemons/config-reference) and [limits](https://vercel.com/docs/daemons/limits): worker command, shutdown grace, architecture, beta restrictions and quotas.
- [uv PyTorch integration](https://docs.astral.sh/uv/guides/integration/pytorch/): official CPU wheel index and backend selection. Both Linux locks retain hashed packages and PyTorch 2.15.0+cpu.

No external configuration, migration, commit, push or deployment was performed while preparing this candidate.
