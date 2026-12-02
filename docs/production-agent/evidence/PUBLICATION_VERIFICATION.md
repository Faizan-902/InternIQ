# GitHub publication verification — 2 December 2026

Publication branch: `codex/production-agent-local` in `Faizan-902/InternIQ`.
The runtime and website changes are separate commits, followed by a reconciliation
merge and this documentation/evidence update. The reconciliation with `origin/main`
needed no conflict resolution and produced no staged code difference. The checked
code commit is `62a9041f74fd342ae24895c80106faed18fd94ba`; the publication manifest lists source/dependency hashes.
No force push, manual deployment or hosted database migration is part of publication.

## Current checks

| Check | Observed result | Evidence |
|---|---|---|
| Python regression | 473 passed | `publication-python.txt` |
| Frontend unit suite | 52 passed | `publication-web-tests.txt` |
| Frontend lint | Passed | `publication-lint.txt` |
| Frontend production build | Passed | `publication-build.txt` |
| Combined built Next.js + Python worker + PostgreSQL | 18 passed | `source-freshness-local.json` |
| Native npm lockfile audit | Zero vulnerabilities | `publication-npm-audit.json` |
| Changed/new file credential-pattern scan | No findings in 199 files at the first scan | Local pre-publication scan; no secret values printed |

The combined command was:

```sh
node web/scripts/verify-combined-local.mjs --verify-source-freshness
```

It uses disposable real PostgreSQL, a built Next.js server, Python HTTPS API and a
separate worker. Source/provider transport and applicant data are explicitly synthetic;
model generation uses development rules. The synthetic source changed after review:
recording was rejected without writing either tracker store. New preparation and
explicit approval then succeeded. This is software acceptance, not live AI proof.

## Included changes

Hosted model adapters and structured tool calls; goal-dependent query adapters;
evidence-grounded résumé extraction; canonical ranking and claim verification;
durable worker/checkpoint/event recovery; owned semantic memory and expiry/deletion;
private interview preparation; website review/approval integration; source-bound
production approval and conservative ATS failure classification; migration/container
configuration and current verification evidence.

## Outstanding acceptance and operational work

- Successful hosted AI planning/extraction/drafting/preparation. The last observed
  Vercel Gateway request required customer verification; no completion was produced.
- Authorized live search configuration and distinct-goal end-to-end acceptance.
- Custom Greenhouse-domain binding, aggregator-to-original source resolution and
  employer/domain ownership verification. Unsupported live-source cases remain gated.
- Container/Linux execution, hosted migrations and cleanup scheduling, production
  monitoring/scaling validation and final hosted browser acceptance.
- Real participant timings and independently reviewed labels. No proposed report
  target is presented as achieved.

Historical evidence elsewhere records earlier source snapshots and smaller test
suites. Use this record and `publication-source-manifest.json` for this publication's
checks; older manifests are not proofs of the current build. The broader implementation
goal remains paused independently of this authorized GitHub publication.
