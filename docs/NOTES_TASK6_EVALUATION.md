# Task 6: executed evaluation and remaining external evidence

The command `.venv/bin/python -m eval.run_eval --live-model --check` now executes:

1. The original 42-opportunity frozen fixture benchmark, with eligibility case rows, confusion matrix, class metrics, false-eligible denominators and full claim audits.
2. Keyword-only, embedding-only and hybrid comparisons on the same eligible pool, including missing-evidence counts and actual ranking lists.
3. Four additional synthetic query/profile cases over 48 fictional listings, including same-title sales negatives. Per-query and macro results are saved. These authored labels are not independently human reviewed.
4. Exactly twenty task cases through the real LangGraph application workflow, requiring at least five safe eligible ranked roles, a grounded packet, an actual approval pause and correct event behavior.
5. Exactly ten injected failures. Recovery through fallback/exclusion is separated from safe escalation. Unexpected exceptions fail the case.
6. Actual local-model generation through the graph, followed by rejection and approval; fallback cannot satisfy the genuine-model gate.
7. Source/dataset hashes, pinned model revisions, prompt/normalization/preprocessing versions, CPU device and installed dependency versions.

`P@10` is reported only for ten returned results, with denominator ten. Shorter lists use `P@returned`, relevant/returned, and empty metrics are unavailable. Raw values are retained without premature rounding. Each ranker exposes unranked missing-evidence counts rather than inventing zero scores.

`--check` gates software evidence only and exits nonzero on failure. `--require-human-study` additionally requires supplied paired measurements and two-reviewer labels. It cannot pass on the existing synthetic pilot examples. A missed empirical target must be reported honestly.

## Evidence files

- `eval/results/summary_metrics.json`
- `eval/results/acceptance_results.json`
- `eval/results/multi_query_results.json`
- `eval/results/live_model_results.json`
- `eval/results/runtime_manifest.json`
- `eval/results/evaluation_report.md`
- `docs/faizan_completion/pytest_results.xml`

## External collection remains pending

The user confirmed that real participant measurements and independently reviewed labels do not yet exist. Nothing in the software run is evidence of a 60% real time reduction, real user satisfaction, independent review, live-source authorization or regulatory compliance. The blank collection worksheets and import/validation commands are in `docs/research_collection/README.md`.

A follow-up audit also ensures that the standalone simulation report labels its values as synthetic calculations and exposes no achieved empirical target. Formatting-noise grounding and non-finite embedding regressions are included in the full suite.
