"""
InternIQ Evaluation Harness & Benchmark Suite
Owner: Mohd Faizan Khan (Team HumanBot)
Domain: Evaluation and Verification

Implements Section 9 specifications:
1. Precision@10 comparison: Hybrid Ranker vs Keyword-only vs Embedding-only baselines.
2. Eligibility Evaluation: 3x3 confusion matrix, class-wise precision/recall,
   false-eligible rate (FP / (TP + FP)), and actual-ineligible FPR (FP / (FP + TN)).
3. Truthfulness Audit: Verification of zero unsupported claims on generated drafts.
4. Scam-signal Detection Metrics.
5. Emits structured outputs to eval/results/.
"""

import csv
import json
import sys
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

# Ensure repository root is on sys.path
REPO_ROOT = Path(__file__).resolve().parent.parent
RESULTS_DIR = REPO_ROOT / "eval" / "results"
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from agent.verifier import ClaimVerifier
from tools.docgen import generate_application_draft
from tools.eligibility import check_eligibility
from tools.ranker import (
    RANKER_VERSION,
    calculate_skills_factor,
    score_opportunity,
    semantic_backend,
    semantic_factor_details,
)
from tools.scam_check import check_scam_signals
from tools.schemas import (
    ClaimStatus,
    Education,
    EligibilityVerdict,
    EvidenceFact,
    Listing,
    Preference,
    Profile,
    Project,
    WorkMode,
)


def load_labelled_benchmark(
    csv_path: str | Path = REPO_ROOT / "eval" / "labelled_listings.csv",
) -> list[dict[str, Any]]:
    """Loads benchmark entries with metadata and labels."""
    with open(csv_path, mode="r", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def parse_benchmark_listings(
    raw_records: list[dict[str, Any]],
) -> list[tuple[Listing, dict[str, Any]]]:
    """Converts CSV dicts to typed Listing objects paired with ground-truth labels."""
    parsed = []
    for row in raw_records:
        years = []
        if row.get("eligible_years"):
            for y in row["eligible_years"].replace(";", ",").split(","):
                try:
                    years.append(int(y.strip()))
                except ValueError:
                    pass

        branches = [
            b.strip()
            for b in row.get("eligible_branches", "").replace(";", ",").split(",")
            if b.strip()
        ]
        req_skills = [
            s.strip() for s in row.get("required_skills", "").split(",") if s.strip()
        ]
        pref_skills = [
            s.strip() for s in row.get("preferred_skills", "").split(",") if s.strip()
        ]
        locations = [
            l.strip() for l in row.get("locations", "").split(",") if l.strip()
        ]

        min_gpa = None
        if row.get("min_gpa"):
            try:
                min_gpa = float(row["min_gpa"])
            except ValueError:
                min_gpa = None

        stipend = None
        if row.get("stipend"):
            try:
                stipend = float(row["stipend"])
            except ValueError:
                stipend = None

        work_mode_str = row.get("work_mode", "unknown").lower()
        try:
            wm = WorkMode(work_mode_str)
        except ValueError:
            wm = WorkMode.UNKNOWN

        listing = Listing(
            listing_id=row["listing_id"],
            source_id=row.get("source_id", "benchmark"),
            source_record_id=row.get("source_record_id", row["listing_id"]),
            canonical_url=row["canonical_url"],
            title=row["title"],
            organization=row["organization"],
            description=row["description"],
            locations=locations,
            work_mode=wm,
            start_date=row.get("start_date"),
            deadline=row.get("deadline") or None,
            eligibility_text=row.get("eligibility_text") or None,
            min_gpa=min_gpa,
            eligible_branches=branches,
            eligible_years=years,
            required_skills=req_skills,
            preferred_skills=pref_skills,
            stipend=stipend,
            currency=row.get("currency", "INR"),
            retrieved_at=datetime.now(UTC),
        )
        parsed.append((listing, row))
    return parsed


def evaluate_eligibility(
    items: list[tuple[Listing, dict[str, Any]]],
    profile: Profile,
    preference: Preference,
    reference_date: date,
) -> dict[str, Any]:
    """
    Computes 3x3 confusion matrix (Eligible, Ineligible, Unknown) and performance metrics.
    """
    classes = ["eligible", "ineligible", "unknown"]
    confusion_matrix: dict[str, dict[str, int]] = {
        actual: {pred: 0 for pred in classes} for actual in classes
    }

    correct_count = 0
    per_case = []
    total = len(items)

    for listing, label_dict in items:
        actual = label_dict.get("ground_truth_eligibility", "unknown").strip().lower()
        res = check_eligibility(
            listing, profile, preference, current_date=reference_date
        )
        pred = res.verdict.value.lower()

        if actual not in classes:
            actual = "unknown"
        if pred not in classes:
            pred = "unknown"

        per_case.append(
            {
                "listing_id": listing.listing_id,
                "actual": actual,
                "predicted": pred,
                "correct": actual == pred,
                "reasons": res.reasons,
                "unknown_factors": res.unknown_factors,
            }
        )
        confusion_matrix[actual][pred] += 1
        if actual == pred:
            correct_count += 1

    accuracy = correct_count / total if total > 0 else 0.0

    # Class-wise metrics
    class_metrics = {}
    for c in classes:
        tp = confusion_matrix[c][c]
        pred_positives = sum(confusion_matrix[a][c] for a in classes)
        actual_positives = sum(confusion_matrix[c][p] for p in classes)

        precision = tp / pred_positives if pred_positives > 0 else 0.0
        recall = tp / actual_positives if actual_positives > 0 else 0.0
        class_metrics[c] = {
            "precision": round(precision, 4),
            "recall": round(recall, 4),
            "tp": tp,
            "actual_count": actual_positives,
            "pred_count": pred_positives,
        }

    # Binary risk view: False-eligible share FP / (TP + FP) where actual is ineligible but predicted eligible
    false_eligible_count = confusion_matrix["ineligible"]["eligible"]
    all_pred_eligible = sum(confusion_matrix[a]["eligible"] for a in classes)
    false_eligible_share = (
        false_eligible_count / all_pred_eligible if all_pred_eligible > 0 else 0.0
    )

    # Actual ineligible FPR: false_eligible / all_actual_ineligible
    all_actual_ineligible = sum(confusion_matrix["ineligible"][p] for p in classes)
    actual_ineligible_fpr = (
        false_eligible_count / all_actual_ineligible
        if all_actual_ineligible > 0
        else 0.0
    )

    return {
        "per_case": per_case,
        "unknown_actual_predicted_eligible": confusion_matrix["unknown"]["eligible"],
        "false_eligible_definition": "actual ineligible and predicted eligible; actual unknown is reported separately",
        "accuracy": accuracy,
        "total_evaluated": total,
        "correct_predictions": correct_count,
        "confusion_matrix": confusion_matrix,
        "class_metrics": class_metrics,
        "false_eligible_raw": false_eligible_count,
        "false_eligible_share": round(false_eligible_share, 4),
        "false_eligible_share_formula": f"{false_eligible_count} / {all_pred_eligible}",
        "actual_ineligible_fpr": round(actual_ineligible_fpr, 4),
        "actual_ineligible_fpr_formula": f"{false_eligible_count} / {all_actual_ineligible}",
    }


def evaluate_ranking_and_baselines(
    items: list[tuple[Listing, dict[str, Any]]],
    profile: Profile,
    preference: Preference,
    reference_date: date,
    k: int = 10,
) -> dict[str, Any]:
    """
    Compares Precision@k between:
    1. Proposed Hybrid Ranker (Ranker_v1)
    2. Keyword/Rules-only Baseline
    3. Embedding-only Baseline
    """
    if k < 1:
        raise ValueError("Ranking cutoff must be positive")
    # Filter only eligible listings for ranking per Table 7
    eligible_items = []
    for listing, label_dict in items:
        is_scam = check_scam_signals(listing).is_suspicious
        elig = check_eligibility(
            listing, profile, preference, current_date=reference_date
        )
        if elig.verdict == EligibilityVerdict.ELIGIBLE and not is_scam:
            eligible_items.append((listing, label_dict))

    # 1. Proposed Hybrid Ranker
    hybrid_scored = []
    hybrid_breakdowns = {}
    backends_used = set()
    for listing, label_dict in eligible_items:
        sb = score_opportunity(
            listing, profile, preference, current_date=reference_date
        )
        hybrid_breakdowns[listing.listing_id] = sb.model_dump(mode="json")
        backends_used.add(sb.semantic_backend)
        score = sb.total_score
        hybrid_scored.append((listing, label_dict, score))
    hybrid_scored.sort(key=lambda x: x[2] if x[2] is not None else -1, reverse=True)

    # 2. Keyword-only Baseline (Skills overlap only)
    keyword_scored = []
    for listing, label_dict in eligible_items:
        score, _, _, _ = calculate_skills_factor(listing, profile)
        keyword_scored.append((listing, label_dict, score))
    keyword_scored.sort(key=lambda x: x[2] if x[2] is not None else -1, reverse=True)

    # 3. Embedding-only Baseline (Semantic similarity only)
    embedding_scored = []
    for listing, label_dict in eligible_items:
        score, backend = semantic_factor_details(listing, profile, preference)
        backends_used.add(backend)
        embedding_scored.append((listing, label_dict, score))
    embedding_scored.sort(key=lambda x: x[2] if x[2] is not None else -1, reverse=True)

    def metric(ranked_list):
        # Unavailable factors remain unranked, never artificial zero scores.
        unavailable_count = sum(score is None for _, _, score in ranked_list)
        ranked_list = [row for row in ranked_list if row[2] is not None]
        cutoff = min(k, len(ranked_list))
        relevant = sum(
            int(labels.get("ground_truth_relevance", 0)) == 1
            for _, labels, _ in ranked_list[:cutoff]
        )
        return {
            "metric_name": f"P@{k}" if cutoff == k else "P@returned",
            "precision_at_k": relevant / cutoff if cutoff else None,
            "precision_at_10": relevant / 10 if k == 10 and cutoff == 10 else None,
            "relevant_count": relevant,
            "cutoff": cutoff,
            "denominator": cutoff,
            "requested_k": k,
            "unranked_missing_evidence_count": unavailable_count,
            "ranked_ids": [listing.listing_id for listing, _, _ in ranked_list],
            "ranked_scores": [score for _, _, score in ranked_list],
        }

    hybrid_metric, keyword_metric, embedding_metric = map(
        metric, [hybrid_scored, keyword_scored, embedding_scored]
    )

    top_sample_titles = [
        l.title for l, _, _ in hybrid_scored[: min(5, len(hybrid_scored))]
    ]

    return {
        "k": k,
        "eligible_candidate_pool": len(eligible_items),
        "configured_semantic_backend": semantic_backend(),
        "semantic_backend": ", ".join(
            sorted(backend for backend in backends_used if backend)
        )
        or "unavailable",
        "semantic_backends_used": sorted(
            backend for backend in backends_used if backend
        ),
        "score_breakdowns": hybrid_breakdowns,
        "hybrid": {
            **hybrid_metric,
            "ranker_version": RANKER_VERSION,
            "top_titles": top_sample_titles,
        },
        # Legacy key is an API alias; ranker_version states the actual algorithm.
        "hybrid_ranker_v1": {
            **hybrid_metric,
            "ranker_version": RANKER_VERSION,
            "top_titles": top_sample_titles,
        },
        "keyword_only_baseline": keyword_metric,
        "embedding_only_baseline": embedding_metric,
    }


def evaluate_scam_detection(
    items: list[tuple[Listing, dict[str, Any]]],
) -> dict[str, Any]:
    """Evaluates scam-signal heuristic detector against benchmark."""
    tp, fp, tn, fn = 0, 0, 0, 0
    scam_cases = []

    for listing, label_dict in items:
        actual_scam = int(label_dict.get("ground_truth_is_scam", 0)) == 1
        res = check_scam_signals(listing)
        pred_scam = res.is_suspicious

        if actual_scam and pred_scam:
            tp += 1
            scam_cases.append(
                {
                    "id": listing.listing_id,
                    "title": listing.title,
                    "result": "TP",
                    "flags": [f.code for f in res.flags],
                }
            )
        elif not actual_scam and pred_scam:
            fp += 1
            scam_cases.append(
                {
                    "id": listing.listing_id,
                    "title": listing.title,
                    "result": "FP",
                    "flags": [f.code for f in res.flags],
                }
            )
        elif actual_scam and not pred_scam:
            fn += 1
            scam_cases.append(
                {"id": listing.listing_id, "title": listing.title, "result": "FN"}
            )
        else:
            tn += 1

    precision = tp / (tp + fp) if (tp + fp) > 0 else 0.0
    recall = tp / (tp + fn) if (tp + fn) > 0 else 0.0
    accuracy = (tp + tn) / len(items) if len(items) > 0 else 0.0

    return {
        "accuracy": round(accuracy, 4),
        "precision": round(precision, 4),
        "recall": round(recall, 4),
        "tp": tp,
        "fp": fp,
        "tn": tn,
        "fn": fn,
        "total_scam_postings": tp + fn,
        "scam_cases": scam_cases,
    }


def evaluate_truthfulness_claims(
    profile: Profile,
    items: list[tuple[Listing, dict[str, Any]]],
    reference_date: date,
) -> dict[str, Any]:
    """Audits generated application drafts across benchmark opportunities for unsupported claims."""
    total_audited_claims = 0
    unsupported_claims_found = 0
    draft_count = 0
    audited_drafts = []
    rejected_controls = 0
    controls = (
        "I received a national award at age 12.",
        "I reduced system latency by 97.63%.",
    )
    verifier = ClaimVerifier(profile)
    for index, control in enumerate(controls, 1):
        audit = verifier.verify_sentence(control, f"negative_control_{index}")
        rejected_controls += audit.status == ClaimStatus.UNSUPPORTED

    eligible = [
        listing
        for listing, _ in items
        if check_eligibility(listing, profile, current_date=reference_date).verdict
        == EligibilityVerdict.ELIGIBLE
        and not check_scam_signals(listing).is_suspicious
    ]
    for listing in eligible[:10]:
        draft = generate_application_draft(listing, profile)
        audited_drafts.append(
            {
                "listing_id": listing.listing_id,
                "draft_id": draft.draft_id,
                "is_fully_grounded": draft.is_fully_grounded,
                "claims": [claim.model_dump(mode="json") for claim in draft.claims],
            }
        )
        draft_count += 1
        total_audited_claims += len(draft.claims)
        unsupported_claims_found += draft.unsupported_claim_count

    return {
        "drafts_audited": draft_count,
        "draft_claim_audits": audited_drafts,
        "total_claims_audited": total_audited_claims,
        "unsupported_claims_count": unsupported_claims_found,
        "unsupported_claim_rate": (
            unsupported_claims_found / total_audited_claims
            if total_audited_claims > 0
            else 0.0
        ),
        "unsupported_controls_rejected": rejected_controls,
        "unsupported_controls_total": len(controls),
        "target_met": (
            total_audited_claims > 0
            and unsupported_claims_found == 0
            and rejected_controls == len(controls)
        ),
    }


def run_full_evaluation(
    output_dir: Path = RESULTS_DIR,
    *,
    live_model: bool = False,
    review_labels: Path | None = None,
    pilot_data: Path | None = None,
) -> dict[str, Any]:
    """Executes the complete evaluation protocol and persists reports."""
    ref_date = date(2026, 11, 15)

    profile = Profile(
        profile_id="prof_benchmark_faizan",
        full_name="Mohd Faizan Khan",
        email="faizan@example.edu",
        education=[
            Education(
                degree="B.Tech Computer Science & Engineering",
                institution="S-VYASA University",
                branch="Computer Science",
                graduation_year=2026,
                cgpa=8.8,
                is_verified=True,
            )
        ],
        skills=["Python", "Machine Learning", "PyTorch", "SQL", "Git"],
        projects=[
            Project(
                title="Agentic Workflow Assistant",
                description="Engineered verifiable multi-agent pipeline with deterministic validation",
                skills_used=["Python", "LangGraph", "Git"],
            )
        ],
        confirmed_facts=[
            EvidenceFact(
                fact_id="fact_b1",
                fact_type="skill",
                text="Proficient in Python and machine learning architectures",
                source_doc="resume.pdf",
                confidence=1.0,
                confirmed_by_user=True,
            ),
            EvidenceFact(
                fact_id="fact_b2",
                fact_type="project_achievement",
                text="Engineered verifiable multi-agent pipeline with deterministic validation",
                source_doc="resume.pdf",
                confidence=1.0,
                confirmed_by_user=True,
            ),
        ],
    )

    preference = Preference(
        profile_id="prof_benchmark_faizan",
        target_roles=[
            "Machine Learning Intern",
            "AI Engineer Intern",
            "Data Science & AI Intern",
        ],
        domains=["Artificial Intelligence", "Machine Learning", "NLP"],
        locations=["Bangalore", "Hyderabad"],
        work_modes=[WorkMode.REMOTE, WorkMode.HYBRID],
        min_stipend=30000.0,
    )

    raw_records = load_labelled_benchmark()
    items = parse_benchmark_listings(raw_records)

    eligibility_metrics = evaluate_eligibility(items, profile, preference, ref_date)
    ranking_metrics = evaluate_ranking_and_baselines(
        items, profile, preference, ref_date, k=10
    )
    scam_metrics = evaluate_scam_detection(items)
    truthfulness_metrics = evaluate_truthfulness_claims(profile, items, ref_date)

    summary = {
        "timestamp": datetime.now(UTC).isoformat(),
        "benchmark_dataset": "eval/labelled_listings.csv",
        "sample_size": len(items),
        "reference_date": ref_date.isoformat(),
        "model_version": ranking_metrics["semantic_backend"],
        "ranker_version": RANKER_VERSION,
        "eligibility_metrics": eligibility_metrics,
        "ranking_metrics": ranking_metrics,
        "scam_metrics": scam_metrics,
        "truthfulness_metrics": truthfulness_metrics,
    }

    from eval.acceptance import run_acceptance
    from eval.multi_query import evaluate_queries
    from eval.reproducibility import file_hash, runtime_manifest
    from tools.llm import PROMPT_VERSION

    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    acceptance = run_acceptance(output_dir)
    queries = evaluate_queries(review_labels=review_labels)
    manifest = runtime_manifest()
    manifest["actual_semantic_backends_used"] = sorted(
        set(ranking_metrics["semantic_backends_used"])
        | {
            backend
            for query in queries["queries"]
            for backend in query["semantic_backends_used"]
        }
    )
    manifest.update(
        reference_date=ref_date.isoformat(),
        benchmark_sha256=file_hash(REPO_ROOT / "eval" / "labelled_listings.csv"),
        challenge_dataset_sha256=queries["dataset_sha256"],
        command=".venv/bin/python -m eval.run_eval"
        + (" --live-model" if live_model else ""),
    )
    summary.update(
        provenance="frozen_fixture_benchmark_not_live_or_user_study",
        acceptance_metrics={
            key: value
            for key, value in acceptance.items()
            if key not in {"tasks", "failures"}
        },
        multi_query_metrics={
            key: value for key, value in queries.items() if key != "queries"
        },
        runtime_manifest="runtime_manifest.json",
        prompt_version=PROMPT_VERSION,
        real_pilot_status="pending_real_participant_measurements",
    )
    if pilot_data is not None:
        from eval.pilot_study import analyze_pilot_study

        participant_records = json.loads(Path(pilot_data).read_text())
        if not isinstance(participant_records, list):
            raise ValueError(
                "Pilot input must be an array of supplied participant records"
            )
        pilot = analyze_pilot_study(participant_records, data_source="measured")
        summary["real_pilot_status"] = (
            "measured_data_supplied_not_independently_authenticated"
        )
        summary["pilot_metrics"] = pilot
        (output_dir / "supplied_pilot_analysis.json").write_text(
            json.dumps(pilot, indent=2)
        )
    summary["review_status"] = queries["independent_human_review"]
    if live_model:
        from eval.live_model import run_live_model_evaluation

        model_result = run_live_model_evaluation()
        summary["live_model"] = {
            "executed": True,
            "passed": model_result["passed"],
            "evidence": "live_model_results.json",
        }
        (output_dir / "live_model_results.json").write_text(
            json.dumps(model_result, indent=2)
        )
    else:
        summary["live_model"] = {
            "executed": False,
            "status": "not_run_in_this_invocation",
        }
    summary["verification_gates"] = verification_gates(summary)
    for filename, value in [
        ("summary_metrics.json", summary),
        ("confusion_matrix.json", eligibility_metrics["confusion_matrix"]),
        ("multi_query_results.json", queries),
        ("runtime_manifest.json", manifest),
    ]:
        (output_dir / filename).write_text(json.dumps(value, indent=2))
    (output_dir / "evaluation_report.md").write_text(
        render_report(summary, acceptance, queries, manifest)
    )
    return summary


def verification_gates(summary, *, require_human_study=False):
    """Software gates and optional supplied-evidence gates are visibly separate."""
    ranking = summary["ranking_metrics"]["hybrid"]
    acceptance = summary["acceptance_metrics"]
    gates = {
        "eligibility_fixture_target": summary["eligibility_metrics"]["accuracy"] >= 0.9,
        "ranking_fixture_target": ranking["precision_at_10"] is not None
        and ranking["precision_at_10"] >= 0.7,
        "claim_audit_target": summary["truthfulness_metrics"]["target_met"],
        "task_protocol_target": acceptance["task_attempts"] == 20
        and acceptance["task_completion_rate"] >= 0.85,
        "safe_handling_protocol_target": acceptance["injected_failures"] == 10
        and acceptance["safe_handling_rate"] >= 0.9,
        "multi_query_target": all(
            method["macro_precision_at_10"] is not None
            and method["macro_precision_at_10"] >= 0.7
            for name, method in summary["multi_query_metrics"]["macro"].items()
            if name == "hybrid"
        ),
    }
    if summary["live_model"]["executed"]:
        gates["actual_local_model_without_fallback"] = summary["live_model"]["passed"]
    if require_human_study:
        pilot = summary.get("pilot_metrics")
        gates["supplied_paired_student_sessions"] = bool(
            pilot
            and pilot["data_source"] == "measured"
            and 5 <= pilot["timing_metrics"]["sample_size"] <= 10
            and pilot["counterbalanced"]
        )
        gates["measured_time_reduction_target"] = bool(
            pilot
            and pilot["data_source"] == "measured"
            and pilot["timing_metrics"]["target_met"]
        )
        gates["measured_satisfaction_target"] = bool(
            pilot
            and pilot["data_source"] == "measured"
            and pilot["survey_metrics"]["target_met"]
        )
        gates["supplied_two_reviewer_labels"] = (
            summary.get("review_status") == "supplied_not_authenticated"
        )
    return gates


def render_report(summary, acceptance, queries, manifest):
    pilot = summary.get("pilot_metrics")
    time_evidence = (
        f"Supplied {pilot['timing_metrics']['sample_size']} sessions; median {pilot['timing_metrics']['median_reduction_percentage']}%"
        if pilot
        else "Pending paired observations from 5-10 students"
    )
    satisfaction_evidence = (
        f"Supplied observations; mean {pilot['survey_metrics']['overall_mean_satisfaction']}/5"
        if pilot
        else "Pending actual survey responses"
    )
    e = summary["eligibility_metrics"]
    r = summary["ranking_metrics"]
    t = summary["truthfulness_metrics"]
    lines = [
        "# InternIQ evaluation and verification results",
        "",
        f"Executed: {summary['timestamp']} UTC. Ranker: {summary['ranker_version']}.",
        f"Reference date: {summary['reference_date']}. Original corpus: {summary['sample_size']} constructed/labelled fixture opportunities.",
        "These are executed software/fixture results. No user interview, independent human labelling, live source authorization, or student time-saving result is claimed.",
        "",
        "| Measure | Original proposed target | Observed software evidence |",
        "| --- | --- | --- |",
        f"| Eligibility accuracy | >=90% | {e['correct_predictions']}/{e['total_evaluated']} ({e['accuracy']:.2%}) |",
        f"| Original fixture P@10 | >=0.70 | {r['hybrid']['relevant_count']}/{r['hybrid']['denominator']} ({r['hybrid']['precision_at_k']:.3f}) |",
        f"| Unsupported claims | 0 | {t['unsupported_claims_count']}/{t['total_claims_audited']} audited claims in {t['drafts_audited']} drafts |",
        f"| Scripted task completion | >=85% | {acceptance['task_successes']}/{acceptance['task_attempts']} ({acceptance['task_completion_rate']:.2%}) |",
        f"| Safe handling (recovery or escalation) | Software gate >=90% | {acceptance['recovered_or_escalated']}/{acceptance['injected_failures']} ({acceptance['safe_handling_rate']:.2%}) |",
        f"| Full fallback/exclusion recovery alone | Proposed >=90% | {acceptance['full_fallback_recoveries']}/{acceptance['injected_failures']} ({acceptance['full_recovery_rate']:.2%}); target met: {acceptance['full_recovery_target_met']} |",
        f"| Real shortlist time reduction | >=60% | {time_evidence} |",
        f"| Real satisfaction | >=4.0/5 | {satisfaction_evidence} |",
        "",
        "## Precision definitions and baseline comparison",
        "",
        "P@10 is relevant/10 only when ten results exist. A shorter list reports P@returned = relevant/returned, with its explicit denominator. Empty-list precision is unavailable. No zero is substituted for missing evidence.",
        "All three rankers use the same eligible, non-risky pool. Raw ranked IDs, scores and cutoffs are in summary_metrics.json and multi_query_results.json.",
        "",
        "| Original fixture method | Relevant / returned | P@10 |",
        "| --- | --- | --- |",
    ]
    for method in ["hybrid", "keyword_only_baseline", "embedding_only_baseline"]:
        m = r[method]
        lines.append(
            f"| {method} | {m['relevant_count']}/{m['denominator']} | {m['precision_at_10']} |"
        )
    lines += [
        "",
        "## Multiple profiles and harder relevance negatives",
        "",
        f"{queries['query_count']} synthetic queries across {queries['listing_count']} synthetic opportunities. Same-title sales assignments are negative examples. Labels were specified before scoring. Review provenance and any supplied two-reviewer agreement are recorded in multi_query_results.json; independent collection has not been authenticated.",
        "| Query | Hybrid P@10 | Keyword P@10 | Embedding P@10 |",
        "| --- | --- | --- | --- |",
    ]
    for q in queries["queries"]:
        lines.append(
            f"| {q['query_id']} | {q['hybrid']['precision_at_10']} | {q['keyword_only_baseline']['precision_at_10']} | {q['embedding_only_baseline']['precision_at_10']} |"
        )
    lines += [
        "",
        f"Macro results: `{json.dumps(queries['macro'])}`.",
        "The synthetic templated corpus is an engineering check, not an independent external benchmark. Equal or high scores do not establish superiority or generalization.",
        "",
        "## Eligibility and claim audit",
        "",
        "| Actual / Predicted | Eligible | Ineligible | Unknown |",
        "| --- | --- | --- | --- |",
    ]
    for actual, row in e["confusion_matrix"].items():
        lines.append(
            f"| {actual} | {row['eligible']} | {row['ineligible']} | {row['unknown']} |"
        )
    lines += [
        "",
        f"Class-wise precision/recall and raw counts: `{json.dumps(e['class_metrics'])}`.",
        f"False-eligible share among predicted eligible: {e['false_eligible_share_formula']} ({e['false_eligible_share']:.2%}). Actual-ineligible false-positive rate: {e['actual_ineligible_fpr_formula']} ({e['actual_ineligible_fpr']:.2%}). Actual-unknown predicted-eligible count: {e['unknown_actual_predicted_eligible']}.",
        f"Unsupported controls rejected: {t['unsupported_controls_rejected']}/{t['unsupported_controls_total']}. Per-claim evidence mappings are saved for every audited draft. Intent/signoff lines are identified separately from factual claims.",
        "",
        "## Task and failure protocol",
        "",
        acceptance["task_definition"],
        acceptance["recovery_definition"],
        f"Recovery breakdown: {acceptance['full_fallback_recoveries']} fallback/exclusion recoveries and {acceptance['safe_escalations']} safe escalations. An escalation is not full task completion.",
        "| Case | Description | Outcome | Passed |",
        "| --- | --- | --- | --- |",
    ]
    for case in acceptance["tasks"] + acceptance["failures"]:
        lines.append(
            f"| {case['id']} | {case['description']} | {case['outcome']} | {case['passed']} |"
        )
    lines += [
        "",
        "Each case invokes the real LangGraph pipeline with temporary SQLite storage. Clock, source failures and unavailable/invalid model outputs are controlled fixtures. A safe review decline is counted only after a valid shortlist, grounded packet and real approval pause exist. Per-case traces, final states and event counts are in acceptance_results.json.",
        "",
        "## Model-backed generation",
        "",
        f"Live local-model invocation in this run: `{json.dumps(summary['live_model'])}`.",
        "The Ollama adapter generates complete JSON bullets and a cover letter from supplied evidence. Independent claim verification gates every assertion. At most two model attempts occur per draft; invalid or unsupported outputs use a labelled repaired/template fallback. Live evidence distinguishes genuine model output from fallback and covers both rejected and approved review decisions.",
        "",
        "## Reproducibility",
        "",
        f"Git base: {manifest['git_head']}; working tree dirty: {manifest['working_tree_dirty']}. Source fingerprint: {manifest['source_fingerprint']}.",
        f"Embedding: {manifest['embedding_model']} at immutable revision {manifest['embedding_revision']}; actual backend: {manifest['actual_semantic_backend']}.",
        "runtime_manifest.json freezes source/dataset hashes, installed versions, preprocessing, weight and normalization policy, CPU device and prompt version. requirements.lock.txt captures the verified platform's exact environment. Model weights remain a separate pinned cache artifact.",
        "",
        "## External evidence still needed",
        "",
        "Actual student sessions, independent label review, source-specific access authorization and any institutional rules must be supplied by their owners. Synthetic pilot outputs remain explicitly synthetic and cannot establish the time-saving or satisfaction targets. No application was submitted during this evaluation.",
        "",
    ]
    return "\n".join(lines)


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(
        description="Execute fixture, multi-query, task and failure protocols"
    )
    parser.add_argument("--output-dir", type=Path, default=RESULTS_DIR)
    parser.add_argument(
        "--live-model",
        action="store_true",
        help="Also execute the installed local Ollama model on synthetic profiles",
    )
    parser.add_argument(
        "--review-labels",
        type=Path,
        help="Completed two-reviewer CSV from eval.review_labels",
    )
    parser.add_argument(
        "--pilot-data",
        type=Path,
        help="Supplied anonymized paired-session JSON; never synthesized",
    )
    parser.add_argument(
        "--check",
        action="store_true",
        help="Exit nonzero if the software evidence gates fail",
    )
    parser.add_argument(
        "--require-human-study",
        action="store_true",
        help="Also require supplied participant data and reviewed labels; implies --check",
    )
    args = parser.parse_args()
    results = run_full_evaluation(
        args.output_dir,
        live_model=args.live_model,
        review_labels=args.review_labels,
        pilot_data=args.pilot_data,
    )
    print(
        json.dumps(
            {
                "eligibility": results["eligibility_metrics"]["accuracy"],
                "acceptance": results["acceptance_metrics"],
                "live_model": results["live_model"],
            },
            indent=2,
        )
    )

    if args.check or args.require_human_study:
        gates = verification_gates(
            results, require_human_study=args.require_human_study
        )
        print(json.dumps({"gates": gates, "all_passed": all(gates.values())}, indent=2))
        raise SystemExit(0 if all(gates.values()) else 1)
