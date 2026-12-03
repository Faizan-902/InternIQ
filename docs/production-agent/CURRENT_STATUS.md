# Current InternIQ status — 3 December 2026

## Verified software evidence

- Runtime revision `2dbd562` is deployed on Vercel. The separate acceptance-tool revision `b20d9aa` adds an explicit normal text-parser mode without weakening the default strict hosted-extraction check. Documentation and evidence have their own commits.
- **578 Python tests and 78 frontend tests passed.** Native Ubuntu 24.04 AMD64 GitHub CI also passed all 578 Python tests, the authored-fixture gates, Node 22 typecheck, lint, unit tests, production build and npm audit. [Executed CI run](https://github.com/Faizan-902/InternIQ/actions/runs/47160409025). The initial workflow-context error remains in historical evidence.
- **Normal website parsing plus hosted-agent acceptance passed all 22 checks.** The resume was parsed from document text; actual Gemini 2.5 Flash generated the packet and preparation material. Checks covered feedback, unsupported edited claims, approval, exactly-once records, isolation and retention. Both synthetic test workspaces deleted through the website with HTTP 200 in 1.158s and 0.859s; no manual recovery. Receipt: `evidence/production-acceptance-batched-erasure-text-workflow.json`.
- The separate strict hosted-extraction attempt failed its extractor assertion after four checks. Its test workspace deleted with HTTP 200 in 0.960s. The startup attempt had returned 503 before creating a workspace; later health was 200 with worker and Neon ready. These failures remain separate receipts and are not counted as passing full acceptance.
- Workspace content erasure now commits legacy/namespaced checkpoint revocation before counting, collects counts together and deletes scoped records in one atomic batch. One local-to-Neon comparison used 32 versus six SQL HTTP requests, taking 6.763s versus 0.976s. These individual observations are not latency percentiles or proof of the earlier HTTP failure cause. See `BATCHED_ERASURE.md`.
- The earlier actual-resume browser check retrieved **73 live postings**, scored **50 safe review-needed roles** and displayed **nine skill matches**, all preserved after reload. Feedback restored; mobile layout had no overflow; its workspace was deleted. This is dated software evidence, not independently judged relevance or nine verified eligible internships. Receipt: `evidence/browser-review-scoring.json`.
- Fresh authored-fixture evaluation is in `eval/results/batched_erasure_2026_12_03/`: 42 eligibility cases, 100 claim assertions, 20 scripted tasks and 10 injected faults. Full recovery remains 7/10; three safe escalations are separate. The proposed 90% full-recovery target is not met. Source, dependency, model and weight evidence is revision-scoped in the manifests.
- Python advisory audits found no known vulnerabilities in 105 installed macOS packages and 105 auditable Linux-lock entries. The separate `torch 2.15.0+cpu` distribution was not found in the PyPI advisory lookup and is excluded from that claim; its official wheel is hash-pinned. See `evidence/dependency-audit-summary.json`. These audits do not establish complete application security.

## Implemented behavior and boundaries

Discovery uses four configured Greenhouse and six Lever boards plus authorized Himalayas keyword search. Country, internship, expiry, rate and quota controls apply. Original application links and Himalayas attribution remain visible. Adzuna is disabled without an authorized account. No LinkedIn, Glassdoor or AICTE collection is enabled.

Eligible and clean review-needed roles receive canonical Python relevance scores, with separate groups. Only eligible, risk-cleared IDs enter generation. Unknown skill evidence is distinct from explicit absence. Foreign-currency amounts require review under a monthly INR hard minimum; no conversion is invented. A high relevance score cannot override unknown or failed eligibility.

The resume filter preserves Python ordering. Saved results retain work-mode, availability and source metadata and are marked as saved until refreshed. Packet preparation and approval require fresh server checks.

Optional feedback is owner-scoped and included in export/deletion. Weight adjustment is off by default, bounded and based on the latest assessment per role, with content-versioned provenance. It is uncalibrated feedback, not independent research evidence.

The deployed graph has a 90-second active budget and bounded candidates/tools; local defaults remain 30 seconds. Production generation does not silently replace failed hosted AI with deterministic prose. Hosted resume extraction is separate and may visibly fall back to document-text parsing when its evidence or provider checks fail. Profile confirmation remains required. Students submit applications manually.

## Remaining evidence and operating limits

Real paired student timings, independent relevance/extraction reviews, exploratory interviews/surveys, personal contribution and full AI-use confirmations remain missing. Software tests and synthetic feedback cannot supply them.

Manual retention and maintenance passed. Daily schedules are configured, but an automatic daily event has not been observed; the GitHub retention receipt is workflow_dispatch. Sustained provider/hosting reliability and consistently successful optional hosted extraction remain unproven. A continuous 2 GiB worker consumes 48 GB-hours/day and may exhaust Hobby allowances before month end; no paid upgrade is authorized.

SQL closure blocks access before eventual per-instance vector-cache erasure. Minimal pseudonymous closure/checkpoint-revocation identifiers remain to block late writes, without an automatic expiry policy. The receipt, export and website notice disclose this; content-erasure claims do not cover those rows. Privacy review remains pending. Downloaded copies and provider-managed backups retain external deletion limits. The original HTTP cleanup failure and its precisely scoped recovery remain documented. Successful later deletion checks do not erase that failure.

See `COMPLETION_REQUIREMENTS_AUDIT.md` for remaining work by member. Full project completion remains unproven.

Latest deployed notice verification: desktop/mobile privacy details and the content-deletion action passed browser checks; its empty test workspace deleted with HTTP 200. SQL confirmed no frontend snapshot/profile records and a retained deleted closure guard. A separate direct Gemini extraction succeeded with verified quotes after a website probe fell back for model_provider_unavailable. That component success does not establish website end-to-end or sustained extraction reliability.

Final wrap-up submission follows the user-supplied maximum 2–3-page requirement: deliverables/InternIQ_Final_Submission/InternIQ_Project_Report_3_Pages.pdf. Exactly three pages were rendered and inspected. Representative commits for all members were verified in the current branch history. The existing longer reports remain preserved.
