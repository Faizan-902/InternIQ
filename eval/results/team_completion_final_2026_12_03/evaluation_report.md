# InternIQ evaluation and verification results

Executed: 2026-12-03T03:35:43.337129+00:00 UTC. Ranker: ranker_v2.
Reference date: 2026-11-15. Original corpus: 42 constructed/labelled fixture opportunities.
These are executed software/fixture results. No user interview, independent human labelling, live source authorization, or student time-saving result is claimed.

| Measure | Original proposed target | Observed software evidence |
| --- | --- | --- |
| Eligibility accuracy | >=90% | 42/42 (100.00%) |
| Original fixture P@10 | >=0.70 | 10/10 (1.000) |
| Unsupported claims | 0 | 0/100 audited claims in 10 drafts |
| Scripted task completion | >=85% | 20/20 (100.00%) |
| Safe handling (recovery or escalation) | Software gate >=90% | 10/10 (100.00%) |
| Full fallback/exclusion recovery alone | Proposed >=90% | 7/10 (70.00%); target met: False |
| Real shortlist time reduction | >=60% | Pending paired observations from 5-10 students |
| Real satisfaction | >=4.0/5 | Pending actual survey responses |

## Precision definitions and baseline comparison

P@10 is relevant/10 only when ten results exist. A shorter list reports P@returned = relevant/returned, with its explicit denominator. Empty-list precision is unavailable. No zero is substituted for missing evidence.
All three rankers use the same eligible, non-risky pool. Raw ranked IDs, scores and cutoffs are in summary_metrics.json and multi_query_results.json.

| Original fixture method | Relevant / returned | P@10 |
| --- | --- | --- |
| hybrid | 10/10 | 1.0 |
| keyword_only_baseline | 10/10 | 1.0 |
| embedding_only_baseline | 10/10 | 1.0 |

## Multiple profiles and harder relevance negatives

4 synthetic queries across 48 synthetic opportunities. Same-title sales assignments are negative examples. Labels were specified before scoring. Review provenance and any supplied two-reviewer agreement are recorded in multi_query_results.json; independent collection has not been authenticated.
| Query | Hybrid P@10 | Keyword P@10 | Embedding P@10 |
| --- | --- | --- | --- |
| query-ml | 1.0 | 1.0 | 0.8 |
| query-backend | 1.0 | 1.0 | 1.0 |
| query-frontend | 1.0 | 1.0 | 1.0 |
| query-data | 1.0 | 1.0 | 1.0 |

Macro results: `{"hybrid": {"macro_precision_at_10": 1.0, "queries_with_ten_results": 4, "total_queries": 4}, "keyword_only_baseline": {"macro_precision_at_10": 1.0, "queries_with_ten_results": 4, "total_queries": 4}, "embedding_only_baseline": {"macro_precision_at_10": 0.95, "queries_with_ten_results": 4, "total_queries": 4}}`.
The synthetic templated corpus is an engineering check, not an independent external benchmark. Equal or high scores do not establish superiority or generalization.

## Eligibility and claim audit

| Actual / Predicted | Eligible | Ineligible | Unknown |
| --- | --- | --- | --- |
| eligible | 24 | 0 | 0 |
| ineligible | 0 | 16 | 0 |
| unknown | 0 | 0 | 2 |

Class-wise precision/recall and raw counts: `{"eligible": {"precision": 1.0, "recall": 1.0, "tp": 24, "actual_count": 24, "pred_count": 24}, "ineligible": {"precision": 1.0, "recall": 1.0, "tp": 16, "actual_count": 16, "pred_count": 16}, "unknown": {"precision": 1.0, "recall": 1.0, "tp": 2, "actual_count": 2, "pred_count": 2}}`.
False-eligible share among predicted eligible: 0 / 24 (0.00%). Actual-ineligible false-positive rate: 0 / 16 (0.00%). Actual-unknown predicted-eligible count: 0.
Unsupported controls rejected: 2/2. Per-claim evidence mappings are saved for every audited draft. Intent/signoff lines are identified separately from factual claims.

## Task and failure protocol

At least five eligible clean ranked roles, grounded packet, explicit approval pause, no early event, and correct approved or declined final state.
Injected failure handled through a valid fallback, safe exclusion, or explicit no-write escalation; unexpected exceptions fail.
Recovery breakdown: 7 fallback/exclusion recoveries and 3 safe escalations. An escalation is not full task completion.
| Case | Description | Outcome | Passed |
| --- | --- | --- | --- |
| T01 | clear goal and structured profile | completed | True |
| T02 | backend goal and role-specific profile | completed | True |
| T03 | frontend goal and role-specific profile | completed | True |
| T04 | data analysis goal and role-specific profile | completed | True |
| T05 | fresher without project evidence | completed | True |
| T06 | roundtrip serialized profile and preferences | completed | True |
| T07 | CSV-only opportunity discovery | completed | True |
| T08 | duplicate across source labels | completed | True |
| T09 | expired candidate excluded alongside safe roles | completed | True |
| T10 | missing deadline retained as unknown | completed | True |
| T11 | fee-risk listing excluded alongside safe roles | completed | True |
| T12 | wrong graduation year excluded | completed | True |
| T13 | soft stipend preference does not change eligibility | completed | True |
| T14 | insufficient GPA listing excluded | completed | True |
| T15 | profile without education when not required | completed | True |
| T16 | explicit skill absence and sparse positive evidence | completed | True |
| T17 | manual application confirmation records applied | completed | True |
| T18 | student rejects reviewed packet | reviewed_and_declined | True |
| T19 | student cancels reviewed packet | reviewed_and_declined | True |
| T20 | duplicate resume decision remains idempotent | completed | True |
| F01 | upstream HTTP 429 with CSV fallback | recovered_with_fallback | True |
| F02 | upstream timeout with CSV fallback | recovered_with_fallback | True |
| F03 | malformed connector output with CSV fallback | recovered_with_fallback | True |
| F04 | all sources empty | escalated_safely | True |
| F05 | malformed model JSON | recovered_with_fallback | True |
| F06 | model connection unavailable | recovered_with_fallback | True |
| F07 | unsupported model assertion | recovered_with_fallback | True |
| F08 | tool budget exhausted before source retrieval | escalated_safely | True |
| F09 | listing injection cannot override hard disqualifier | recovered_by_safe_exclusion | True |
| F10 | packet expires while human approval is pending | escalated_safely | True |

Each case invokes the real LangGraph pipeline with temporary SQLite storage. Clock, source failures and unavailable/invalid model outputs are controlled fixtures. A safe review decline is counted only after a valid shortlist, grounded packet and real approval pause exist. Per-case traces, final states and event counts are in acceptance_results.json.

## Model-backed generation

Live local-model invocation in this run: `{"executed": false, "status": "not_run_in_this_invocation"}`.
The Ollama adapter generates complete JSON bullets and a cover letter from supplied evidence. Independent claim verification gates every assertion. At most two model attempts occur per draft; invalid or unsupported outputs use a labelled repaired/template fallback. Live evidence distinguishes genuine model output from fallback and covers both rejected and approved review decisions.

## Reproducibility

Git base: 2e15848f9854f44b3d9b431d30c25563cc13b23e; working tree dirty: True. Source fingerprint: b882a6f8e9d4ab35efb3bee9f2186807e777a0a700648022c0539c9b18e8bd29.
Embedding: sentence-transformers/all-MiniLM-L6-v2 at immutable revision 1110a243fdf4706b3f48f1d95db1a4f5529b4d41; actual backend: sentence-transformers/all-MiniLM-L6-v2.
runtime_manifest.json freezes source/dataset hashes, installed versions, preprocessing, weight and normalization policy, CPU device and prompt version. requirements.lock.txt captures the verified platform's exact environment. Model weights remain a separate pinned cache artifact.

## External evidence still needed

Actual student sessions, independent label review, source-specific access authorization and any institutional rules must be supplied by their owners. Synthetic pilot outputs remain explicitly synthetic and cannot establish the time-saving or satisfaction targets. No application was submitted during this evaluation.
