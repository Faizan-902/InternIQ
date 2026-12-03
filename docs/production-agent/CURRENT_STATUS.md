# Current release status — 3 December 2026

Live portal: https://interniq-sigma.vercel.app. Next.js connects to the private Python engine, a separate Singapore workflow daemon and shared Neon records, checkpoints, cache and quotas. No paid plan change was made. Original PDFs remain unchanged.

## Current verification

- **576 Python tests and 78 frontend tests pass.** GitHub Actions also passed all 576 tests on native Ubuntu 24.04 AMD64 with Python 3.11.15 and hash-pinned CPU dependencies; the Node 22 job passed typecheck, lint, unit tests, the production build and npm audit. [CI run](https://github.com/Faizan-902/InternIQ/actions/runs/47156105711) was triggered by a push to main. The initial workflow context error was corrected before this successful run.
- Runtime revision `a55e9b5` passed **22 actual hosted checks** using disposable synthetic applicants/opportunities: extraction, worker generation, private feedback before approval, edit auditing, approval, exactly-once records, isolation, interview preparation, retention and cleanup. Both test workspaces were deleted. Receipt: `evidence/production-acceptance-review-scoring.json`.
- That hosted receipt records actual generation by **Gemini 3.5 Flash-Lite** after a transient primary-provider response. Gemini 2.5 Flash remains configured primary. The two-attempt limit remains in force; `fallback: false` means no deterministic template fallback, while `actual_model`, `fallback_model` and `fallback_reason` identify the alternate hosted model.
- The actual supplied-résumé browser run retrieved **73 live postings**, scored **50 safe review-needed roles**, and displayed **nine skills-based matches**. All nine remained after reload; saved feedback restored; mobile layout had no horizontal overflow; workspace deletion returned HTTP 200. These are not nine verified eligible roles or independently judged relevance labels. Receipt: `evidence/browser-review-scoring.json`.
- Fresh authored-fixture outputs and source hashes are in `eval/results/final_integration_2026_12_03/`. They record 42 eligibility cases, 100 audited claims, 20 scripted tasks and 10 injected faults. Full recovery is 7/10; three safe escalations are separate. The proposed 90% full-recovery target is not met.
- Fresh Python advisory audits found no known vulnerabilities in 105 installed macOS packages and 105 auditable Linux-lock entries. The separate `torch 2.15.0+cpu` distribution was not found in the PyPI advisory lookup and is explicitly excluded from that claim; its official wheel remains hash-pinned. See `evidence/dependency-audit-summary.json`. These checks do not establish complete application security.

## Implemented behavior and boundaries

Discovery uses four configured Greenhouse and six Lever boards plus authorized Himalayas keyword search. Country, internship, expiry, rate and quota filters apply. Original application links and Himalayas attribution are preserved. Adzuna is disabled without an authorized account; no LinkedIn, Glassdoor or AICTE collection is enabled.

Eligible and clean review-needed roles receive canonical Python relevance scores. The interface retains eligible and review groups separately; only eligible, risk-cleared IDs enter draft generation. A high relevance score cannot override unknown or failed eligibility. The résumé filter preserves the Python ordering. Saved results retain work-mode, availability and source metadata, and are marked as saved until refreshed. Preparing/approving packets still requires fresh server checks.

Private feedback is optional, scoped to the owner and owned discovery run before approval, included in export/deletion and retained only with the workspace. Weight adjustment is off by default and uses one latest assessment per role with content-versioned provenance. The heuristic is bounded and uncalibrated; feedback is not independent research evidence. See `FEEDBACK_SPEC.md`.

Hosted graph execution has a 90-second active budget and bounded candidates/tools; local defaults remain 30 seconds. Production does not silently replace failed hosted generation with deterministic prose. Applications are submitted manually by the student.

## Remaining external evidence and operating limits

Real paired student timings, independent relevance/extraction reviews, exploratory interviews/survey records, individual contribution/AI-use confirmations and institutional report-format guidance remain missing. None may be filled using simulations or test feedback.

Manual retention and persistent maintenance have passed. Daily GitHub/Vercel schedules are configured, but their automatic daily events have not been observed. Sustained provider availability and uninterrupted hosting are not established. A continuous 2 GiB worker consumes 48 GB-hours/day and may exhaust Hobby allowances before month end; no paid upgrade is authorized.

SQL closure blocks workspace access before eventual per-instance vector-cache erasure. Downloaded copies and provider-managed backups retain the documented external deletion limits. See `COMPLETION_REQUIREMENTS_AUDIT.md` for the full requirement map and assigned remaining work.

Final currency-safety increment `a01415b`: foreign-currency stipends cannot pass or fail a monthly INR hard minimum without verified comparable evidence. Both low and high foreign amounts require review. The local full suite passed 576 tests; hosted and Linux evidence are recorded separately.

Final currency revision a01415b passed all 22 hosted functional checks using actual Gemini 2.5 Flash. One of two HTTP cleanup requests failed; exactly that synthetic workspace was identified and erased with scoped backend/frontend deletion, with zero workspace/profile/feedback records verified. The receipt retains failed_cleanup and records recovery separately: evidence/production-acceptance-final-integration.json. This is a genuine operating reliability limitation, not a fully clean acceptance pass.
