# Historical local team verification — 3 December 2026

This snapshot predates authorized publication and deployment. Its remaining-work table is historical. Use [current release status](../CURRENT_STATUS.md) and [current completion audit](CURRENT_COMPLETION_AUDIT.json) for present status. Original test scope and failures below remain preserved.

Scope: local unpublished work on `codex/production-agent-local`, based on `2e15848f9854f44b3d9b431d30c25563cc13b23e`. This increment did not commit, push, migrate a hosted database or deploy. The existing stash backup and original PDFs remain preserved. Assigned team responsibilities are not independently verified individual contributions.

## Implemented and checked

- Canonical Python eligibility, evidence-aware ranking and independent claim verification are used by the durable website workflow. Three-state evidence, confirmed profile, eligibility/risk gates and approval checks remain server-enforced.
- Source freshness operations now consume the execution budget. Approval refetches the supported ATS payload and blocks changed or unavailable sources.
- Next.js HTML transport rejects unsafe DNS/IP answers, pins public IP connections with TLS hostname checks, revalidates redirects and bounds bytes, response types and elapsed time.
- Custom Greenhouse corroboration requires exact links in actual HTML attributes; bare IDs and lookalikes fail. Qualified observations survive Python mapping, packet seals, edits and tracker storage. Employer identity stays unverified.
- Aggregator resolution runs through the configured registered-provider path without a test client, only with required authorization/configuration. Destinations remain candidates. No AICTE integration, automated application submission or CAPTCHA bypass was added.
- Approved packets remain viewable after reload through a read-only historical viewer. This does not re-establish current eligibility or source freshness.
- Provider quota reservations are atomic; separate worker heartbeats, strict readiness and explicit checkpoint type allowlists are exercised. Retention workflow checks HTTP and structured failure status, with bounded runtime; hosted scheduler execution remains pending.
- Compose supports the intended Gemini provider and separate worker. Linux hash locks and a non-root image include the pinned embedding weights. Keys are never exposed to the browser.

## Executed verification

| Check | Actual evidence | Scope |
|---|---|---|
| macOS Python | **527/527 passed** | Latest full regression, Python 3.11.15 |
| ARM64 Linux Python | **527/527 passed** | Python 3.11.18, non-root, network disabled |
| Offline Linux embedding | **384 dimensions, finite output** | UID 10001; immutable MiniLM revision `1110a243fdf4706b3f48f1d95db1a4f5529b4d41` |
| Frontend tests | **65/65 passed** | Node 22; TypeScript, ESLint and production build passed |
| Combined services | **27/27 checks passed** | Actual local Next.js, Python, worker and disposable PostgreSQL; synthetic ATS transport and test Neon bridge |
| Browser | Upload→confirm→rank→edit/audit→explicit approval→tracker→reload | Synthetic data, deterministic generation; unsupported claim blocked; saved packet viewer read-only |
| Dependency audit | npm: 0; installed macOS Python: no known vulnerabilities; Linux ARM64 lock: 125 packages, no known vulnerabilities/skips | Time-specific scanner results; the lock audit is not a complete OS/image scanner |
| Targeted Ruff and whitespace | Passed | Listed current modules/scripts/evaluation changes; no claim of whole-repository lint cleanliness |
| Hosted acceptance | **Blocked; 0 requests, 0 successful checks** | No working local provider key/model selection; no simulated pass |

Raw logs: [local checks](team-completion-local/), [Linux run](linux-arm64-final-current/container-verification.json), [Linux suite](linux-arm64-final-current/pytest-linux.txt), [embedding probe](linux-arm64-final-current/embedding-offline.txt), [combined receipt](operations-readiness-local.json), [browser record](BROWSER_COMPLETION_2026_12_03.md), [hosted receipt](hosted-acceptance-current/hosted-acceptance.json).

The native image is `sha256:0c6be8a9946171145332ce60511a5fea423abbbe2b245e3371a0c8c91c3593d5`, approximately **10.46 GB** locally, including Linux Torch accelerator dependencies. Application inference uses CPU. AMD64 dependency hashes are resolved, but no AMD64 execution is claimed. This size, cold starts and the eventual host's limits require review.

## Synthetic evaluation, not participant results

[Fresh final artifacts](../../../eval/results/team_completion_final_2026_12_03/) include source/dataset hashes, actual runtime/dependencies, frozen prompts, weights and model revision. The manifest identifies a dirty working tree, not a published release commit.

- Eligibility: 42/42 authored cases (24 eligible, 16 ineligible, 2 unknown). False-eligible share is 0/24 predicted eligible; false-positive rate is 0/16 actually ineligible. Unknown false eligibility is separately 0/2.
- Frozen original P@10: 10/10. Four-query macro P@10: hybrid 1.00, keyword/rules 1.00, embedding-only 0.95. These authored labels have not been independently reviewed.
- Claims: 0/100 unsupported assertions in generated fixture drafts; 2/2 deliberately unsupported controls rejected.
- Scripted tasks: 20/20. Injected faults: **7/10 fallback/exclusion recoveries plus 3/10 safe escalations**; all 10 were safely handled. **Recovery alone is 70%, below the proposed 90% target.** The six passing software gates include a clearly named safe-handling gate; they do not claim the recovery target was achieved. `failure_recovery_rate` is retained only as a documented legacy combined field; use `full_recovery_rate` for recovery alone.
- Proposed targets remain unchanged: 60% less shortlist time, P@10 ≥0.70, eligibility accuracy ≥90%, zero unsupported claims, task completion ≥85%, recovery ≥90%. None is an empirical claim about real students. Small authored samples cannot establish generalization.

## Failed attempts retained

The first Linux full run timed out because tests assumed inline workers/live DNS. A subsequent run passed 525 tests and failed two remaining DNS-dependent tests. Scoped synthetic DNS fixtures fixed those tests without disabling production URL checks. Docker later became unavailable during image inspection; it was reopened and the final network-isolated suite passed. Earlier failed receipts remain in `linux-arm64-current/` and `linux-arm64-final/` and are superseded only for the specifically repeated checks.

A CPU-only dependency route was not retained: the available older candidate had audit findings. The final image uses the existing pinned Torch version and records its larger footprint. No vulnerable downgrade is claimed as a solution.

## Exact remaining work by assigned responsibility

| Member | Remaining acceptance work |
|---|---|
| Samriddhi Raj | Connect the reviewed current API/worker and frontend in the authorized hosted environment; configure Gemini privately; prove full hosted browser, preparation, restart/recovery and operational flow. Review image footprint before selecting the backend host. |
| Sadiqua Parween | Supply/review authorized live query-source access; verify real source results/attribution and extraction against consented independently audited résumés; execute target-host retention/deletion and scheduler checks. |
| Mohd Faizan Khan | Re-run integrated live-provider/source acceptance on the final release; publish current reproducibility/counts only after actual execution; analyze real participant timings and independent labels after team implementation. Investigate the three safe escalations only where safe task recovery is actually possible; never weaken fail-closed behavior to inflate recovery. |
| All members | Confirm actual contributions and AI-use statements, the final report-length rule and institutional acceptance; review the release. Real participant collection and independent labeling are not available yet. |

The local implementation gaps addressed here are complete for their tested scope. The entire project is **not** declared complete: live model/source acceptance, authorized publication/deployment, target-host operations and real research evidence remain open. See [release runbook](../RELEASE_RUNBOOK.md).
