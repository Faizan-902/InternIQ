# Completion audit — 3 December 2026

This audit preserves the full InternIQ objective: a working, authorized, evidence-grounded internship agent and a truthful academic submission. A passing software check is not proof of every product, research or institutional requirement. Initial audit revision: `1d760c8`; current runtime revision: `2dbd562`. Later receipts and changes are recorded below and in CURRENT_STATUS.md.

The previous goal turn made progress: it changed provider failure handling, deployed the change, obtained a new 17-check hosted receipt and published reproducible fixture evidence. This audit inspected the current worktree, receipt, declared failure scenarios and blank collection files.

## Requirement-by-requirement evidence

| Requirement | Authoritative current evidence | Finding and boundary |
|---|---|---|
| Website uses the real bounded graph | `backend/workflows.py`, `backend/worker.py`, `agent/pipeline.py`; `evidence/production-acceptance-model-fallback.json` | Hosted worker reached human review, resumed after approval and recorded once. This is an actual integration check with synthetic applicants/opportunities. |
| Live opportunity discovery without invented jobs | `tools/fetchers/`, `deployment/README.md`, `evidence/CURRENT_COMPLETION_AUDIT.json` | Ten configured employer boards and Himalayas keyword search. Deployed actual-résumé run retrieved 73 postings and nine skills candidates. These counts are a dated observation, not a guaranteed inventory. |
| Source authorization and platform constraints | Source registry, policy and fetcher contracts | Adzuna disabled without account access; no LinkedIn/Glassdoor or AICTE collection. Public interfaces do not grant arbitrary scraping rights. |
| Résumé parsing and profile confirmation | Parser regressions, live actual-PDF observation and hosted extraction receipt | Supplied PDF produced grouped projects and graduation year 2029; extracted evidence still needs student confirmation. A representative, independently audited résumé set is missing. |
| Canonical eligibility and ranking | `tools/eligibility.py`, `tools/ranker.py`, pinned model configuration; final fixture outputs | Actual website routes use the Python implementation. Missing evidence remains unknown. Forty-two authored eligibility fixtures pass; this does not establish real-world accuracy. |
| Relevant opportunities for the supplied profile | Dated actual-résumé run and per-candidate reasons | Nine skills-based candidates were displayed; complete eligibility was not verified. No successful real eligible-packet workflow is claimed. Independent real-listing relevance review remains missing. |
| Claim verification and human approval | Current hosted receipt | Unsupported edited claim blocked, zero early writes, restored packet approved, duplicate approval rejected. No automatic application submission. |
| Hosted model capability | Current hosted receipt; separate structured-draft and planner calls | Gemini inference succeeded. Secondary model configured only for transient HTTP failures within two attempts. Actual invocation of the alternate is not proved by the hosted receipt. |
| Durable storage and workspace isolation | Current hosted receipt, migrations and queue/checkpoint tests | Real Neon records, worker checkpoints, isolation and exactly-once approval writes exercised. Sustained availability and every crash timing are not established. |
| Privacy, retention and deletion | Hosted deletion/retention checks and lifecycle implementation | Two test workspaces deleted. Manual retention and persistent maintenance passed. Daily scheduler events remain unobserved; physical vector-cache erasure across replicas is eventual. External downloaded copies cannot be removed by the application. |
| Software verification and reproducibility | 578 Python tests; 78 frontend tests; `eval/results/batched_erasure_2026_12_03/` | Fixture source/dataset hashes, model revision, weights, preprocessing and runtime recorded. Manifest truthfully notes documentation changes in the working tree. Historical results are not silently reassigned to a different release. |
| At least 60% time saving and participant benefit | Blank participant worksheets; collection guide | Missing real observations. Nothing has been measured or achieved for actual participants. |
| Independently supported P@10 and eligibility/claim/task targets | Authored fixture outputs; blank review worksheet | Fixture results have explicit sample counts and baselines. Independent relevance labels and representative real-world validation are missing. |
| At least 90% full failure recovery | Ten declared fault cases in final fixture output | Seven recoveries, three safe escalations: 70% recovery, target not met. All ten were handled safely under that protocol; safe handling is a different metric. |
| Market hypotheses validated through research | `docs/research_collection/README.md` | Planned 2–3 exploratory interviews and 15–20-student survey remain unverified. Do not present them as completed or the market gap as proved. |
| Accurate report and presentation | Final three-page report per the user’s supplied requirement; preserved eight-slide presentation and earlier reports | Three report pages rendered and inspected; originals preserved. Representative contribution commits verified against authorship and ancestry. Full personal AI-use statements and independent authorship confirmation remain outside this audit. |

## Why three failure cases cannot count as completed recovery

| Declared case | Observed result | Required external condition or fresh action |
|---|---|---|
| F04: all sources return no opportunities | `no_reviewable_matches`, zero tracker writes | A real new opportunity or a student-provided authorized source. The system must not invent jobs to satisfy a success count. |
| F08: tool budget exhausted before retrieval | `no_reviewable_matches`, zero tracker writes | A separate bounded run initiated after the previous run stops. Silently extending the declared budget would violate the execution-limit requirement. |
| F10: packet expires during review | `approval_expired`, zero tracker writes | Re-fetch, rebuild and fresh human review. The old approval must not authorize changed or expired content. |

This inspection found expected safe stops rather than a basis for weakening the controls. The 90% recovery target remains unmet. A separately designed, predeclared protocol may distinguish recoverable faults from terminal conditions, but it must retain these results and may not retroactively turn escalations into completed tasks.

## Collection gate verification in this audit

The existing blank pilot worksheet was passed to `eval/pilot_study.py`. It exited 1 with `Missing discipline for P01`; it did not produce measured results. The blank relevance worksheet was passed to `eval.review_labels`. It exited 1 with `Two distinct reviewer identifiers are required`; no review-analysis output was created. These are expected rejection checks, not completed research.

## Exact work still requiring people or external observations

The assignment map below follows the documented division of responsibilities; it does not authenticate individual authorship.

- **Samriddhi Raj:** observe scheduled retention and sustained hosted/worker behavior; record any real availability incidents and recovery. Confirm agent/UI contributions and personal AI-use disclosure.
- **Sadiqua Parween:** independently review a consented résumé set and real-source extraction/relevance evidence; retain source attribution and access restrictions. Review the documented retained revocation identifiers and privacy policy with the team/institution. Confirm connector/parser contributions and personal AI-use disclosure.
- **Mohd Faizan Khan:** analyze actual paired timings and independent labels after collection; report raw counts, uncertainty, baselines and missed targets. Keep the 7/10 recovery outcome distinct from safe handling. Confirm verification/evaluation contributions and personal AI-use disclosure.
- **All members:** conduct actual recruitment, interviews/survey and paired pilot sessions under the institution's applicable process; obtain independent reviewers; follow the supplied 2–3-page report format and confirm contribution statements and AI-use disclosures. No result should be filled from a simulation.

Software cannot supply genuine participant observations, independent human judgments, institutional decisions or personal contribution declarations on the team's behalf. Full completion remains unproven until those records exist and have been evaluated. Current collection instructions and blank worksheets are in `docs/research_collection/`.

## Follow-up software gaps closed after the resumed goal

The full report/PPT comparison found that the website did not expose the existing Python feedback capability. Discovery now saves and reloads optional private assessments. Profile offers an off-by-default opt-in for bounded eligible/review-result feedback weighting. The latest judgment per role supplies one signal with content-versioned provenance. Owned run checkpoints authorize assessments before packet approval; no tracker write is required. A 22-check live backend receipt covers feedback persistence, export, isolation and deletion. Browser testing also found that reload discarded searched results and fetched generic replacements; a separate correction restores the saved query result with a saved-results notice and preserves fresh server checks for packet actions. The browser retest is recorded separately. The deletion transport allowance is now bounded at thirty seconds to cover observed cold starts. These are executed software changes, not student evaluation or independently reviewed labels.

Final integration: canonical Python scores now cover safe UNKNOWN roles as decision support while generation IDs remain strictly ELIGIBLE. Ineligible/risky roles stay unranked, and the résumé filter preserves authoritative ordering. A fresh 22-check hosted receipt and seven-check actual-résumé browser receipt passed. Native Linux CI passed 576 Python and 78 frontend tests, plus fixture gates and the production build. Observed generation metadata confirms the configured hosted-model alternate. Remaining human/operational evidence above is unchanged.

Batched erasure follow-up: revision 07824db passed all 578 Python tests, including two new deletion tests; native Linux CI also passed. The scoped content erasure uses one atomic delete batch after early checkpoint revocation. Timing and request-count evidence is in BATCHED_ERASURE.md. Hosted checks remain independently scoped. Human research and operating observations above remain required.

Privacy clarification: deletion retains minimal pseudonymous closure/revocation identifiers to reject late writes; there is no automatic removal policy for those guard rows. The receipt/export/UI wording now discloses this and does not claim legal compliance. Desktop/mobile notice and scoped SQL checks passed. Privacy-policy confirmation remains pending; no new participant evidence was collected.
