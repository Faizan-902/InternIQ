# InternIQ web verification integration

Team HumanBot · Mohd Faizan Khan's verification scope · 1 December 2026.

The website now calls canonical Python ranking, eligibility, risk checking, drafting and claim verification. The separate TypeScript 50/30/20 ranker and claim checker were removed from its execution path. This delivery does not deploy the entire LangGraph state machine, planner or FAISS memory online.

## Delivered behavior

- `backend/portal_engine.py` adapts portal input to the canonical tools. Weights remain skills 0.35, semantic fit 0.35, preference fit 0.20 and deadline 0.10. Missing factors are excluded and remaining weights renormalized. Ineligible/risky cases are excluded before scoring; unknown cases remain review-only.
- The portal displays positive, explicitly absent and unknown skill evidence, coverage, raw factors, effective weights, ranking version and actual semantic backend/revision.
- Parsed profile facts are editable and require explicit student confirmation before drafting. Recognized PDF page-number footers are excluded from project evidence.
- `tools/docgen.py` and `agent/verifier.py` generate/audit packets. Unsupported edits remain visible and block approval, without silent rewriting. Claim audits and generation provenance are visible.
- `/api/tracker/record` loads the current workspace/listing, rechecks eligibility/risk and audits exact packet text before an explicitly confirmed write. Browser snapshot approval flags cannot create records. Packet seals bind text and provenance to their workspace/profile/listing.
- Neon holds server-owned tracker records and an atomic idempotency ledger. Concurrent duplicate confirmations produce one current entry. Changed-content key reuse and replay of deleted operations are rejected. Entry deletion erases its ledger content; a content-free tombstone remains until workspace deletion/expiry. Full workspace deletion cascades through all child rows.
- Legacy client-written tracker entries are preserved separately in JSON exports, not treated as confirmed evidence. The verification service has no database, fetching tools or submission endpoint. Cookies remain on Next.js and service credentials remain server-only.

## Runtime and reproducibility

Website: Vercel Node.js 22. Database: Neon `interniq-db`. Verification: Vercel project `interniq-verification`, Singapore region, observed Python **3.12.16**. The local complete project remains Python **3.11.15**.

`scripts/package_verification.py` builds a minimal ignored bundle from canonical modules and records SHA-256 hashes. Every deployed module hash was compared with its repository source. Rebuild/redeploy this bundle after canonical changes; a normal Next.js push does not update the separate service automatically.

The hosted bundle excludes torch/MiniLM weights. Actual semantic backend: **TF-IDF fallback**. Local MiniLM uses revision `1110a243fdf4706b3f48f1d95db1a4f5529b4d41`; its results are kept separate from fallback results. Hosted generation is explicitly **deterministic, profile-grounded**. No hosted LLM invocation or use of laptop Ollama is claimed.

Profile confirmation honours `profileConfirmed` over the legacy field. Work-mode and stipend preferences become hard rules only through explicit controls; an unstated hard-minimum stipend remains review-only.

Private configuration: `INTERNIQ_ENGINE_URL`, `INTERNIQ_ENGINE_SECRET`, `DATABASE_URL`. No secret values appear in committed evidence. `/runtime` requires service authentication and reports installed versions and module hashes.

## Executed checks

Evidence: `eval/web_integration_results/`. All datasets/decisions below are synthetic engineering fixtures, not participant observations.

| Check | Result and scope |
|---|---|
| Python regression | **285 passed**, including 15 new portal contract/authentication/verification checks. |
| Web API integration | **2 passed**, with assertions for deployed Python calls, real Neon persistence, unsupported edits, forged flags, ownership isolation, conflicts, concurrent duplicates, changed-content key reuse, fresh deadline checks, deletion and replay. These are not 20 website participant tasks. |
| Python graph protocol | **20/20** scripted tasks; **10/10** injected failures safely handled: 7 full fallback recoveries and 3 safe escalations. This exercises the Python graph, not full hosted graph orchestration. |
| Eligibility fixture | **42/42** correct; false-eligible share **0/24**; actual-ineligible false-positive rate **0/16**. Full confusion matrix and class-wise metrics retained. |
| Claim fixture | **0/100** unsupported audited assertions across 10 drafts; **2/2** unsupported controls rejected. Sample-limited evidence only. |
| Four-query challenge, local MiniLM | Macro P@10: hybrid **1.00**, keyword **1.00**, embedding-only **0.95**, on 48 authored listings/four synthetic profiles. |
| Four-query challenge, TF-IDF fallback | Macro P@10: hybrid **1.00**, keyword **1.00**, embedding-only **1.00**. Separately recorded under `hosted_fallback/`. This protocol runs locally; online contract calls separately verify service integration. |
| Frontend | Production build, type checking and lint pass; build also checked with Node.js 22. |
| npm audit | Zero known findings after updating transitive development dependency `cross-spawn` to patched **7.1.2**. |
| Browser | Sample résumé → confirmation → canonical scores/unknown-skill coverage → draft → unsupported edit rejected with a visible explanation. No application submitted. |

Local macOS verification used `OMP_NUM_THREADS=1`. An unrestricted first run crashed inside native model execution; this setting allowed the full suite to finish. It is recorded in the runtime manifests, rather than counted as an initial passing run.

The perfect/tied scores do not establish general accuracy or hybrid superiority. No live online model call is claimed. Runtime manifests retain source/dataset hashes, preprocessing, prompt, weights, dependency versions and actual backends. Previous `eval/results/` artifacts are preserved.

Browser verification also found and fixed an editor loading-state race after packet generation. Approval flags are now applied only from the server-confirmed record. The profile screen identifies feedback-based weight adjustment as unavailable in this hosted interface.

The integrated source includes team planner/budget, local FAISS/checkpoint and expanded profile commits through `bc0b156`. Regression verification found and fixed an early-timeout graph result that omitted its iteration default; no budget checks were removed.

## Remaining boundaries

Real student timings, independent relevance labels, interviews and survey responses remain absent. Proposed real-world targets are not achieved results. Online LangGraph pause/resume, planner and memory integration, authorized live feeds and connector hardening remain their owners' tasks; local FAISS/checkpoint implementations have been merged. Fixed website progress messages are not proof of a deployed graph.

Non-comparable/non-10-point GPA requirements remain review-only rather than guessed. Catalog dates/requirements are illustrative. Heuristic warnings and a checked source URL are not proof of employer legitimacy or a current vacancy.

Browser sessions are not identity-verified cross-device accounts. Wider use still needs account/quota design. Expired workspace rows use lazy cleanup; provider backups and downloaded files have separate deletion limits. Existing report/PPT files were not rewritten by this coding task and still need team reconciliation.

## Reproduce

```bash
OMP_NUM_THREADS=1 .venv/bin/python -m pytest -q
OMP_NUM_THREADS=1 .venv/bin/python -m eval.run_eval --output-dir /tmp/interniq-fresh-evidence --check
.venv/bin/python scripts/package_verification.py
# Link/configure the generated bundle, then deploy it to the verification project.
# Inside web/, pull private Vercel environment variables, then:
npm ci
npm run db:migrate
npm run build
npm run start
INTERNIQ_TEST_ORIGIN=http://127.0.0.1:5174 npm run test:api
```

Primary interface sources: [Vercel Python runtime](https://vercel.com/docs/functions/runtimes/python), [Neon driver](https://neon.com/docs/serverless/serverless-driver), [Next.js cookies](https://nextjs.org/docs/app/api-reference/functions/cookies), [cross-spawn advisory](https://github.com/advisories/GHSA-ghv9-86vm-4v8m).
