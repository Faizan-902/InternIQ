# Mohd Faizan Khan: local implementation and verification update

Date: 27 November 2026. Team HumanBot. S-VYASA University × Newton School of Technology. Course: Agentic AI (AI-IA). Instructors: Venkata Gopal E and Mahfooz Ali.

## Status

The implementable software items FK-01 through FK-04 are delivered and verified locally. The full requested goal is not yet 100% complete: actual student pilot observations and independently reviewed relevance labels do not exist, as confirmed by the user. Their collection cannot be replaced by synthetic data. The user subsequently authorized multiple commits and publication to GitHub on 27 November 2026. This report records pre-publication verification; Git history records the published changes. Existing team changes were preserved.

## Requirement-by-requirement evidence

| Item | Delivered behavior | Verification |
| --- | --- | --- |
| FK-01 | Required skills distinguish confirmed presence, explicit absence and unknown. Weighted score excludes unknown evidence; weighted coverage and separate lists are shown. Schema rejects contradictory evidence and invalid weights. SQLite preserves evidence and metadata through additive migration. | Skill-evidence, profile UI, packet and persistence regressions; full suite |
| FK-02 | Real application graph executes twenty task cases and ten injected failures. Every task requires five safe eligible ranked roles, a grounded packet, real approval pause and correct final event behavior. P@10 and short-list P@returned use correct denominators; empty metrics remain unavailable. | 20/20 tasks; 10/10 failure handling cases, comprising 7 recoveries and 3 safe escalations |
| FK-03 | The primary Python graph, Streamlit path and Python draft API use a configured real local model. Schema, complete-claim verification, bounded retries with feedback and labelled fallback remain mandatory. Rejection does not create an event. | Actual Ollama generation passed without fallback for both rejected and approved decisions; per-draft text, claims, metadata and event counts retained |
| FK-04 | Immutable MiniLM revision; CPU; versioned preprocessing, weights, normalization and prompt; exact environment lock; source/dataset hashes; four synthetic queries, 48 synthetic listings, raw ranked IDs/scores and baselines; two-reviewer collection/import tooling. | Runtime manifest and per-query results; independent human review remains pending |

## Executed results

- Python suite: 252 tests, 0 failures/errors. Evidence: `docs/faizan_completion/pytest_results.xml` and `pytest_output.txt`.
- Targeted lint checks: passed. Dependency compatibility: all installed packages compatible. These are not vulnerability certification.
- Original frozen fixture: 42/42 eligibility verdicts; hybrid P@10 1.0; zero unsupported assertions in 100 audited claim lines across 10 drafts. Intent/signoff lines are classified separately. Both deliberately unsupported controls were rejected.
- Four-query synthetic challenge: hybrid macro P@10 1.0; keyword 1.0; embedding 0.95. No superiority or population-level claim follows from this small authored corpus.
- Real local model: `{'executed': True, 'passed': True, 'evidence': 'live_model_results.json'}`. No application was submitted.
- The software evidence gate passed. The human-study gate intentionally fails without actual observations and reviewed labels.

## Reproduce

```bash
.venv/bin/python -m pytest -q --junitxml=docs/faizan_completion/pytest_results.xml
.venv/bin/python -m eval.run_eval --live-model --check
LLM_PROVIDER=ollama .venv/bin/streamlit run app/ui.py
```

The model service must already be running locally. Default model is `qwen2.5-coder:3b` at digest `f72c60cabf6237b07f6e632b2c48d533cef25eda2efbd34bed21c5e9c01e6225`. Export variables explicitly or use an approved dotenv launcher. Default generation is deterministic; model use is opt-in. The Next.js website has a separate workflow and is not silently changed into the Python graph.

MiniLM revision: `1110a243fdf4706b3f48f1d95db1a4f5529b4d41`. Ranker: `ranker_v2`. Source fingerprint: `d1453fec734a4d3f37fb8245bb702b75174e17a17b2a5c4f26ca8aaea39fc7d1`. The Git base is `0bdb8ca2fb68e15e791b30f65c9afdb37568394b` with existing uncommitted team changes; source hashes identify the actual local implementation. The platform lock captures Python 3.11.15 on arm64 and should be used on a matching platform.

## Research and documentation handoff

Blank paired-session and relevance-review worksheets, validation and import commands are in `docs/research_collection/`. With actual data, run the combined `--pilot-data`, `--review-labels` and `--require-human-study` command described there. The original proposal's exploratory interviews and broader survey are also unverified. Do not claim measured time savings, real satisfaction, independent human review, source authorization or legal compliance from these software tests.

The original project report and presentation are preserved. Their proposal-era statements that no implementation or tests exist are superseded for Faizan's modules by this update and the generated implementation addendum. Their proposed targets remain proposed outside the specifically executed fixture/protocol evidence. The original 3-5-page submission-length question and team-wide final report compilation require the current course rules; they are not invented here.

## Files and interfaces changed for this delivery

- `tools/schemas.py`, `tools/ranker.py`: evidence states, weights, versioning and backend provenance.
- `tools/llm.py`, `tools/docgen.py`, `agent/verifier.py`: genuine local structured drafting, independent audit, retry/fallback and evidence IDs.
- `agent/pipeline.py`, `agent/graph.py`, `backend/main.py`, `app/ui.py`, `tools/packet.py`: focused drafting/evidence integration, retaining existing orchestration and approval behavior.
- `tools/tracker.py`: additive migrations and persistence for the new evidence/provenance fields.
- `eval/acceptance.py`, `multi_query.py`, `reproducibility.py`, `review_labels.py`, `live_model.py`, `run_eval.py`: executable evidence protocols and gated reporting.
- Regression tests, environment templates, `requirements.lock.txt`, current module notes and README.

Source-driven API references: https://docs.ollama.com/api/generate ; https://docs.ollama.com/capabilities/structured-outputs ; https://sbert.net/docs/package_reference/sentence_transformer/model.html .
