# Evaluation verification record

The refreshed ownership and evidence record is in FAIZAN_WORK_COMPLETION_SUMMARY.md. The current full Python suite passes 181 tests, including 13 scenario tests.

The frozen 42-listing benchmark produced 100% eligibility agreement, hybrid Precision@10 of 1.00, scam recall of 6/6, and zero unsupported claims across 100 audited claims. These metrics are specific to the fixture dataset.

The pilot harness includes eight synthetic sessions. Earlier results described reductions and satisfaction scores from those examples as empirical achievements. The regenerated JSON and report explicitly identify simulation provenance. A real participant study remains pending.

Use eval/pilot_study.py --input measured-sessions.json to analyze collected session records. The script validates finite task times, unique participant IDs, valid session orders, and integer survey responses. It reports whether the session order is counterbalanced.

Run .venv/bin/pytest tests/ -q, .venv/bin/python eval/run_eval.py, and .venv/bin/python eval/pilot_study.py to reproduce the current evidence.
