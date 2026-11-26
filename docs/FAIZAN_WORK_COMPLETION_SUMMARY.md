# Mohd Faizan Khan — Evaluation and verification status

The code audit and fresh test run cover eligibility, scam signals, hybrid ranking, grounded drafting, evaluation, and the scenario suite.

## Verified implementation

| Deliverable | Implementation | Evidence |
| --- | --- | --- |
| Three-state eligibility | tools/eligibility.py | Deadlines, missing data, academic constraints across one credential, strict work modes |
| Scam signals | tools/scam_check.py | Fee, urgency, sensitive-data, email, identity, and hosting checks with supporting snippets |
| Hybrid ranking | tools/ranker.py | Skills, semantic similarity, preferences, deadline, renormalization, skill gaps |
| Claim verification and repair | agent/verifier.py and tools/docgen.py | Unsupported assertions rejected, grounded templates, malformed or unavailable model fallback |
| Optional Python draft API | backend/main.py | Uploaded evidence, edited claim audits, approval gate, retained edits, no fabricated parse fallback |
| Benchmark | eval/run_eval.py and eval/labelled_listings.csv | 42 labelled fixtures at frozen reference date 2026-11-15 |
| Scenario suite | tests/scenarios/test_scenarios.py | 13 scripted scenarios pass |
| Full Python suite | tests/ | 181 tests pass |
| Pilot analysis | eval/pilot_study.py | Synthetic examples labeled, imported measurements supported, invalid records rejected |

## Current benchmark

The fixture benchmark produced eligibility accuracy 42/42, hybrid Precision@10 of 1.00, scam recall 6/6, and zero unsupported claims across 100 audited claims. Both deliberately unsupported control assertions were rejected. These results describe the frozen fixture corpus.

The cached MiniLM model was available for this run. The scorer supports a TF-IDF fallback when its optional local model is unavailable.

## Corrections from the audit

- Whitespace-only profile fields and empty job text now produce an unavailable semantic factor.
- Failed resume parsing returns an error. It previously returned invented profile details.
- Python draft retrieval uses the uploaded profile and rejects missing profiles or unknown listings.
- Edited claims are audited before approval. Rejected approvals retain the previous draft.
- Pilot results identify their provenance. Nonfinite times, repeated participant IDs, invalid orders, and invalid survey values are rejected.

## Remaining empirical work

The repository contains eight synthetic pilot sessions. Their timing reductions and satisfaction scores demonstrate the analysis. Real participant observations have not been supplied or independently collected, so the real pilot study remains pending.

Collect paired task times, session order, discipline, participant ID, and the four survey responses. Import a JSON array using the same fields as the examples in eval/pilot_study.py. The input is treated as supplied measurements. Its provenance depends on the collector.

## Reproduce

Run the following commands from the repository root.

    .venv/bin/pytest tests/ -q
    .venv/bin/python eval/run_eval.py
    .venv/bin/python eval/pilot_study.py
    .venv/bin/python eval/pilot_study.py --input /path/to/measured-sessions.json --output-dir /tmp/interniq-measured-study

The default pilot command writes simulation results with real_participant_collection_pending status. Actual sessions must be collected before reporting measured pilot outcomes.

## Integration limits

The Next.js portal has its own server routes. The Python stream now uses agent/pipeline.py to execute the complete nine-stage workflow, interrupt for human approval, recheck evidence and deadlines on resume, and persist confirmed events. The original search-only graph remains available. Thirteen pipeline regressions plus a streamed API integration test cover pause/resume, rejected decisions, cross-run approvals, expiry, and duplicate resumes. A separate regression covers stopping an exhausted planner. See APPLICATION_PIPELINE.md for setup and integration details. The Python service is intended for local single-user use and uses process-local checkpoints by default.
