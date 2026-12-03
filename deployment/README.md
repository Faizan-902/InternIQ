# InternIQ Vercel deployment

Activated with the user's release authorization on 3 December 2026, on the existing Hobby plan. No paid upgrade was made. Root `vercel.json` matches `vercel.candidate.json`.

- Public frontend: https://interniq-sigma.vercel.app
- Private engine: container service, accessible through the frontend's runtime service binding and authenticated shared key.
- Continuous workflow daemon: Linux AMD64, 2 GiB, one instance in `sin1`.
- Durable application, job, checkpoint, quota and public-source cache storage: shared Neon PostgreSQL in `ap-southeast-1`. Local FAISS files are derived caches.
- Gemini `gemini-2.5-flash` is configured server-side. `LLM_FALLBACK_MODEL=gemini-3.5-flash-lite` selects a second model only after a transient HTTP failure, within two total attempts; metadata records the actual model. Both models passed real structured-output requests. Production rejects silent deterministic generation.
- Retention: daily Vercel cron and daily GitHub workflow, plus five-minute maintenance on the persistent runtime with a shared quota. GitHub manual dispatch passed; an automatic GitHub schedule event has not been observed.

The production-only legacy engine URL/secret overrides were removed. Packet signing accepts the shared backend key when no separate signing key is configured. Preview deployments are disabled to avoid sharing production data. Configure separate isolated preview resources before enabling them. The old `interniq-verification` project remains paused after cutover.

A private schema-only backup and reviewed, repeatable migrations were completed before cutover. Backup receipts and migration evidence are in `docs/production-agent/evidence/`; private backups and credentials remain under ignored `.local-runtime/`. The obsolete `render.yaml` must not be used for this architecture.

## Verification and operations

See [hosted release record](../docs/production-agent/HOSTED_RELEASE.md) for exact deployment revisions, actual checks, failures and remaining limitations. Health is runtime/configuration readiness, not proof of a successful provider inference. `scripts/verify_production_release.py` uses only synthetic workspaces it creates, and deletes those workspaces after the run. Its optional `--restart-worker` exercises an actual daemon replacement after a durable human-review checkpoint; it does not claim an in-flight node crash test.

Services, Container Runtime and Daemons are beta products with plan quotas. A 2 GiB always-on worker consumes 48 GB-hours/day; a 420 GB-hour allowance would cover about 8.75 days if entirely available. Actual account usage and shared allowances determine availability. This deployment does not promise uninterrupted month-long hosting on Hobby. Monitor Vercel usage and provider quotas; no paid upgrade is authorized.

Shared SQL tombstones block closed-workspace access immediately. Every process sweeps up to 128 local vector scopes per five-minute maintenance cycle, rotating larger caches. Physical cache removal across instances is eventual; downloaded copies are outside application control. Keep application-managed backup retention documented.

For rollback, pause the new worker before restoring a previous schema-compatible deployment. Do not resume legacy quota writers against a partly migrated ledger. Preserve the controlled schema backup; it contains no applicant table rows and cannot restore deleted applicant data. Never expose the private engine or weaken URL transport checks as a workaround.

Adzuna remains disabled. Public keyword search uses the keyless Himalayas API with India and internship filters, a shared daily request budget, attribution, unchanged application URLs and expiry checks. Discovery queries the configured Greenhouse boards (HackerRank, Enterpret, Rubrik and Figma) and Lever boards (Wayground, Drivetrain, Hevo Data, Merkle Science, Weekday and Palantir). Set the board slugs in `INTERNIQ_GREENHOUSE_BOARDS` and `INTERNIQ_LEVER_SITES`. These values select feeds whose openings are read at runtime. Coverage depends on the employers and their published openings. Live postings may lack deadlines or explicit academic requirements and remain unknown/ineligible rather than producing a fabricated eligible result. Participant research, independent relevance labels, contribution confirmation and full AI-use statements remain outstanding.

## Official contracts checked

- [Services configuration](https://vercel.com/docs/services/config-reference) and [service bindings](https://vercel.com/docs/services/bindings): roots, container entrypoints, private routing and runtime URLs.
- [Container Runtime](https://vercel.com/docs/functions/runtimes/container): Docker packaging, port configuration and scale-down behavior.
- [Daemon configuration](https://vercel.com/docs/daemons/config-reference) and [limits](https://vercel.com/docs/daemons/limits): worker command, shutdown grace, architecture, beta restrictions and quotas.
- [uv PyTorch integration](https://docs.astral.sh/uv/guides/integration/pytorch/): official CPU wheel index and backend selection. Both Linux locks retain hashed packages and PyTorch 2.15.0+cpu.

The candidate became the authorized production deployment on 3 December 2026; the release evidence separates earlier preparation from applied changes.
