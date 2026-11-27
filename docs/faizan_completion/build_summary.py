import json
from pathlib import Path
from hashlib import sha256
import xml.etree.ElementTree as ET

root=Path(__file__).resolve().parents[2]
s=json.loads((root/'eval/results/summary_metrics.json').read_text())
m=json.loads((root/'eval/results/runtime_manifest.json').read_text())
xml=ET.parse(root/'docs/faizan_completion/pytest_results.xml').getroot()
suites=xml.findall('testsuite') or [xml]
tests=sum(int(x.get('tests',0)) for x in suites);failures=sum(int(x.get('failures',0))+int(x.get('errors',0)) for x in suites)
rows=[
 {'id':'FK-01','requirement':'Three-state weighted skill evidence and persistence','software_status':'verified','evidence':['tools/schemas.py','tools/ranker.py','tools/packet.py','app/ui.py','tools/tracker.py','tests/unit/test_skill_evidence.py','tests/unit/test_evidence_persistence.py']},
 {'id':'FK-02','requirement':'20-task/10-failure protocols, raw counts and correct short-list metrics','software_status':'verified','evidence':['eval/acceptance.py','eval/run_eval.py','eval/results/acceptance_results.json','tests/unit/test_evaluation_protocols.py']},
 {'id':'FK-03','requirement':'Real local model generation in the primary workflow, bounded repair and no-write rejection','software_status':'verified','evidence':['tools/llm.py','tools/docgen.py','agent/pipeline.py','agent/verifier.py','eval/results/live_model_results.json']},
 {'id':'FK-04','requirement':'Pinned model, reproducible runs, multi-query baselines and human review import','software_status':'verified; external independent review pending','evidence':['requirements.lock.txt','eval/reproducibility.py','eval/multi_query.py','eval/review_labels.py','eval/results/runtime_manifest.json','eval/results/multi_query_results.json']},
]
originals={}
for f in ['InternIQ_Project_Report.pdf','AI_InternIQ_Presentation.pdf']:
 p=root/'docs'/f;q=Path('/tmp/interniq-github-review-20261127/docs')/f
 originals[f]={'sha256':sha256(p.read_bytes()).hexdigest(),'matches_reviewed_github_snapshot':q.exists() and p.read_bytes()==q.read_bytes()}
audit={'objective':'Complete Faizan work with verified evidence and publish in multiple focused GitHub commits as now authorized','initial_objective':'do not push to github just do all remaining work of Mohd Faizan Khan completely 100%',
 'date':'2026-11-27','local_repository':str(root),'git_base':m['git_head'],'push_performed_at_evaluation':False,'publication_authorization':'User authorized multiple commits and a GitHub push after local verification, on 27 November 2026',
 'overall_status':'software_work_verified; real empirical evidence unavailable; full goal remains open',
 'requirement_audit':rows,'tests':{'executed':tests,'failed_or_errored':failures},'software_gates':s['verification_gates'],
 'source_fingerprint':m['source_fingerprint'],'original_documents':originals,
 'external_pending':[{'item':'Actual paired observations and survey responses from 5-10 students','status':'not available; confirmed by user on 27 November 2026'},
 {'item':'Independent two-reviewer relevance annotations','status':'not available; confirmed by user on 27 November 2026'}]}
(root/'docs/faizan_completion/completion_audit.json').write_text(json.dumps(audit,indent=2))
text=f'''# Mohd Faizan Khan: local implementation and verification update

Date: 27 November 2026. Team HumanBot. S-VYASA University × Newton School of Technology. Course: Agentic AI (AI-IA). Instructors: Venkata Gopal E and Mahfooz Ali.

## Status

The implementable software items FK-01 through FK-04 are delivered and verified locally. The full requested goal is not yet 100% complete: actual student pilot observations and independently reviewed relevance labels do not exist, as confirmed by the user. Their collection cannot be replaced by synthetic data. The user subsequently authorized multiple commits and publication to GitHub on 27 November 2026. This report records pre-publication verification; Git history records the published changes. Existing team changes were preserved.

## Requirement-by-requirement evidence

| Item | Delivered behavior | Verification |
| --- | --- | --- |
| FK-01 | Required skills distinguish confirmed presence, explicit absence and unknown. Weighted score excludes unknown evidence; weighted coverage and separate lists are shown. Schema rejects contradictory evidence and invalid weights. SQLite preserves evidence and metadata through additive migration. | Skill-evidence, profile UI, packet and persistence regressions; full suite |
| FK-02 | Real application graph executes twenty task cases and ten injected failures. Every task requires five safe eligible ranked roles, a grounded packet, real approval pause and correct final event behavior. P@10 and short-list P@returned use correct denominators; empty metrics remain unavailable. | {s['acceptance_metrics']['task_successes']}/20 tasks; {s['acceptance_metrics']['recovered_or_escalated']}/10 failure handling cases, comprising {s['acceptance_metrics']['full_fallback_recoveries']} recoveries and {s['acceptance_metrics']['safe_escalations']} safe escalations |
| FK-03 | The primary Python graph, Streamlit path and Python draft API use a configured real local model. Schema, complete-claim verification, bounded retries with feedback and labelled fallback remain mandatory. Rejection does not create an event. | Actual Ollama generation passed without fallback for both rejected and approved decisions; per-draft text, claims, metadata and event counts retained |
| FK-04 | Immutable MiniLM revision; CPU; versioned preprocessing, weights, normalization and prompt; exact environment lock; source/dataset hashes; four synthetic queries, 48 synthetic listings, raw ranked IDs/scores and baselines; two-reviewer collection/import tooling. | Runtime manifest and per-query results; independent human review remains pending |

## Executed results

- Python suite: {tests} tests, {failures} failures/errors. Evidence: `docs/faizan_completion/pytest_results.xml` and `pytest_output.txt`.
- Targeted lint checks: passed. Dependency compatibility: all installed packages compatible. These are not vulnerability certification.
- Original frozen fixture: {s['eligibility_metrics']['correct_predictions']}/{s['eligibility_metrics']['total_evaluated']} eligibility verdicts; hybrid P@10 {s['ranking_metrics']['hybrid']['precision_at_10']}; zero unsupported assertions in {s['truthfulness_metrics']['total_claims_audited']} audited claim lines across {s['truthfulness_metrics']['drafts_audited']} drafts. Intent/signoff lines are classified separately. Both deliberately unsupported controls were rejected.
- Four-query synthetic challenge: hybrid macro P@10 {s['multi_query_metrics']['macro']['hybrid']['macro_precision_at_10']}; keyword {s['multi_query_metrics']['macro']['keyword_only_baseline']['macro_precision_at_10']}; embedding {s['multi_query_metrics']['macro']['embedding_only_baseline']['macro_precision_at_10']}. No superiority or population-level claim follows from this small authored corpus.
- Real local model: `{s['live_model']}`. No application was submitted.
- The software evidence gate passed. The human-study gate intentionally fails without actual observations and reviewed labels.

## Reproduce

```bash
.venv/bin/python -m pytest -q --junitxml=docs/faizan_completion/pytest_results.xml
.venv/bin/python -m eval.run_eval --live-model --check
LLM_PROVIDER=ollama .venv/bin/streamlit run app/ui.py
```

The model service must already be running locally. Default model is `qwen2.5-coder:3b` at digest `f72c60cabf6237b07f6e632b2c48d533cef25eda2efbd34bed21c5e9c01e6225`. Export variables explicitly or use an approved dotenv launcher. Default generation is deterministic; model use is opt-in. The Next.js website has a separate workflow and is not silently changed into the Python graph.

MiniLM revision: `{m['embedding_revision']}`. Ranker: `{m['ranker_version']}`. Source fingerprint: `{m['source_fingerprint']}`. The Git base is `{m['git_head']}` with existing uncommitted team changes; source hashes identify the actual local implementation. The platform lock captures Python {m['python']} on {m['machine']} and should be used on a matching platform.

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
'''
(root/'docs/FAIZAN_WORK_COMPLETION_SUMMARY.md').write_text(text)
print(tests,failures,audit['overall_status'])
