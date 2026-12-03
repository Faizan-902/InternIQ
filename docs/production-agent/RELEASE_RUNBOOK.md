# Release and live acceptance runbook

Operational runbook, updated 3 December 2026. The user authorized the reviewed release; commits, pushes, the backed-up Neon schema migration and Vercel activation have been performed. See `HOSTED_RELEASE.md` for actual evidence. The procedural notes below describe future repeatable operations; historical local counts are not the current deployed acceptance result. Keep private keys out of chat, repository files and command output.

## 1. Configure the intended provider privately

Use an untracked environment file, with restrictive file permissions. Set `LLM_PROVIDER=gemini`, an account-accessible `LLM_MODEL`, and `GEMINI_API_KEY`. The example model in `.env.example` is not proof of current account access. The adapter uses Google's documented OpenAI-compatible endpoint. Never set secrets in `NEXT_PUBLIC_*`. Production mode (`ENV=production` or `INTERNIQ_RUNTIME_MODE=production`) disallows deterministic planner/generator fallback. Local Ollama is not a hosted service.

Run the bounded component acceptance with synthetic profile text before uploading personal data:

```sh
.venv/bin/python scripts/verify_hosted_acceptance.py --env-file .env --output-dir docs/production-agent/evidence/hosted-acceptance-live
```

A passed component receipt is necessary but insufficient: also verify the entire website flow. Missing keys produce a blocked receipt, not a simulated success. The runner caps provider requests at 14 and never runs a hosted database migration.

## 2. Authorize discovery

Set `ADZUNA_APP_ID` and `ADZUNA_APP_KEY` only for an authorized account and permitted use. Configure approved employer board/site identifiers for Greenhouse/Lever. Those APIs provide individual employer postings, not universal search. Keep AICTE off. Keep optional providers disabled until their restrictions and attribution UI are reviewed. Enable aggregator inspection only for a reviewed provider through `INTERNIQ_AUTHORIZED_REDIRECT_PROVIDERS`; a redirect candidate does not prove employer identity.

```sh
.venv/bin/python scripts/verify_hosted_acceptance.py --env-file .env --include-live-search --output-dir docs/production-agent/evidence/hosted-source-acceptance-live
```

The runner uses a temporary local source cache, with no hosted database writes. Verify two distinct live goals, source outcomes, attribution and bounded adaptive re-planning in the integrated website as well.

## 3. Package and connect API and worker

The Dockerfile pins the Python base, installer and platform dependency hashes and includes the immutable MiniLM revision. Both Linux locks select the official PyTorch 2.15.0+cpu build using `uv --torch-backend cpu`; the macOS lock remains unchanged. Non-root, network-disabled suites passed 550 tests on ARM64 and emulated AMD64. Image sizes are approximately 2.54 GB and 688 MB respectively, with application-source probes matching the current tree. Emulated AMD64 execution is not native target-host acceptance. Check account limits, cold starts and runtime memory before release.

The reviewable [Vercel candidate](../../deployment/README.md) composes the frontend, private container API and continuous daemon, now activated as root `vercel.json`. The reviewed Neon migration has now installed the reservation ledger; backup and migration receipts are retained. The old `render.yaml` is obsolete and must not be used for this release.

Set a private shared `INTERNIQ_BACKEND_API_KEY`, exact `INTERNIQ_ALLOWED_ORIGINS`, `LLM_PROVIDER`, `LLM_MODEL` and provider key. Compose starts separate API/worker processes sharing a persistent single-host SQLite volume; it does not deploy the frontend, provision TLS or migrate Neon. Do not use separate unshared SQLite disks across replicas. For a separately provisioned PostgreSQL backend set `DATABASE_URL`/`INTERNIQ_DATABASE_URL` consistently in API and worker and verify its migrations and access isolation first.

After release authorization:

```sh
docker compose --env-file .env -f docker-compose.production.yml build
docker compose --env-file .env -f docker-compose.production.yml up -d
```

Configure the frontend's server-only `INTERNIQ_BACKEND_URL` to the HTTPS API origin and use the same service key. The API binds to local port 8001 in this Compose definition; put the approved TLS ingress in front of it. The frontend's Neon workspace database remains separate from this optional local engine volume.

Before upgrading provider reservations, stop older API/worker writers; mixed old/new quota ledgers are unsupported. Preserve a controlled backup, apply reviewed migrations once, then start current workers. Verify ownership, deletion and quota concurrency on the actual target. Backups need a documented expiry policy and application-controlled deletion procedure.

## 4. Verify full release behavior

- `/api/live` proves process liveness only. Strict backend `/api/health?strict=true` and propagated website health must show usable storage, the pinned embedding backend, and a fresh worker heartbeat. Provider health is explicitly configuration-only; perform the bounded actual inference acceptance separately.
- With consented synthetic data: upload, inspect quote evidence, confirm profile, submit two goals, inspect actual graph/tool trace and eligible results, draft, add an unsupported claim, save and verify approval rejection. Restore supported content, explicitly approve, verify exactly one record, reload and open the read-only saved packet.
- Verify changed source payload, expired/ineligible case, unknown eligibility, exhausted budget, provider outage and stopped/restarted worker. A safe escalation is not successful recovery unless the metric definition explicitly says so.
- Check packet source evidence survives mapping, edits, seal and storage; domain corroboration must not become an employer identity claim. Manual applications remain user actions.
- Run managed export and deletion across frontend/backend relational records, vector IDs/index files, checkpoints, caches and generated files. Inspect application-managed backups too. Previously downloaded copies are outside application control.

## 5. Verify scheduled retention

Set private `CRON_SECRET` and the exact `INTERNIQ_FRONTEND_ORIGIN`; configure the host scheduler and GitHub variable/secret only after authorization. The updated GitHub workflow bounds runtime and requires HTTP 200 plus `failed == 0` and a valid deletion count. A YAML check is not an executed scheduler. Record a real scheduled pass and retry behavior without logging student data or bearer tokens. The persistent engine maintenance runner is `python -m backend.maintenance --once`; its storage configuration must match the current API/worker.

## 6. Rollback and evidence

Keep the previous image and schema-compatible backup under the approved retention policy. On failed acceptance, remove public traffic from the new backend and restore the known deployment; do not resume old quota writers against a partly upgraded ledger. Record actual commit plus dirty-source hashes, image digest, model revision, prompts, weights, source/dataset hashes, dependencies, counts and failures. Do not reuse earlier passing logs as proof of a changed release.

After implementation, collect consented participant timings and independent reviewed relevance labels using `docs/research_collection/`. The proposed research targets remain unachieved until those observations exist. Team contributions, AI-use statements and the final report-length rule still require confirmation.

Official contracts: [Gemini compatibility](https://ai.google.dev/gemini-api/docs/openai), [Greenhouse](https://docs.greenhouse.io/job-board.html), [Lever](https://github.com/lever/postings-api), [Adzuna](https://developer.adzuna.com/overview), [Docker multi-platform builds](https://docs.docker.com/build/building/multi-platform/), [OWASP SSRF](https://cheatsheetseries.owasp.org/cheatsheets/Server_Side_Request_Forgery_Prevention_Cheat_Sheet.html).
