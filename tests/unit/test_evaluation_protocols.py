from datetime import date
from unittest.mock import patch

import pytest

from eval.acceptance import FAILURES, TASKS, run_acceptance
from eval.run_eval import evaluate_ranking_and_baselines
from tools.schemas import Listing, Preference, Profile


def item(index, relevant):
    listing = Listing(
        listing_id=str(index),
        source_id="fixture",
        source_record_id=str(index),
        canonical_url="",
        title="Python Intern",
        organization="Fixture",
        description="Python tools.",
        deadline="2026-12-01",
        required_skills=["Python"],
    )
    return listing, {"ground_truth_relevance": relevant}


@pytest.mark.parametrize(
    "labels,expected,denominator,metric",
    [
        ([1, 1, 0], 2 / 3, 3, "P@returned"),
        ([], None, 0, "P@returned"),
        ([1] * 7 + [0] * 3, 0.7, 10, "P@10"),
    ],
)
def test_precision_denominator_is_the_returned_cutoff(
    labels, expected, denominator, metric
):
    p = Profile(profile_id="p", full_name="", email="", skills=["Python"])
    with patch("tools.ranker._get_embedding_model", return_value=None):
        result = evaluate_ranking_and_baselines(
            [item(i, x) for i, x in enumerate(labels)],
            p,
            Preference(profile_id="p"),
            date(2026, 11, 15),
        )
    for method in ["hybrid", "keyword_only_baseline", "embedding_only_baseline"]:
        assert result[method]["denominator"] == denominator
        assert (
            result[method]["precision_at_k"] == pytest.approx(expected)
            if expected is not None
            else result[method]["precision_at_k"] is None
        )
        assert result[method]["metric_name"] == metric
        if denominator < 10:
            assert result[method]["precision_at_10"] is None


def test_real_graph_acceptance_protocol_has_exact_raw_denominators():
    with patch("tools.ranker._get_embedding_model", return_value=None):
        result = run_acceptance()
    assert len(TASKS) == 20 and len(FAILURES) == 10
    assert result["task_attempts"] == 20 and result["injected_failures"] == 10
    assert result["task_successes"] == 20
    assert result["recovered_or_escalated"] == 10
    assert all(
        "approve" in case["trace"] and case["no_event_before_approval"]
        for case in result["tasks"]
    )
    assert result["safe_escalations"] == 3
    assert result["safe_handling_rate"] == 1
    assert result["full_recovery_rate"] == .7
    assert not result["full_recovery_target_met"]


def test_human_evidence_gate_cannot_be_satisfied_by_synthetic_sessions():
    from eval.run_eval import verification_gates

    summary = {
        "ranking_metrics": {"hybrid": {"precision_at_10": 1}},
        "eligibility_metrics": {"accuracy": 1},
        "truthfulness_metrics": {"target_met": True},
        "acceptance_metrics": {
            "task_attempts": 20,
            "task_completion_rate": 1,
            "injected_failures": 10,
            "failure_recovery_rate": 1,
            "safe_handling_rate": 1,
        },
        "multi_query_metrics": {"macro": {"hybrid": {"macro_precision_at_10": 1}}},
        "live_model": {"executed": False},
        "pilot_metrics": {
            "data_source": "simulation",
            "counterbalanced": True,
            "timing_metrics": {"sample_size": 8, "target_met": True},
            "survey_metrics": {"target_met": True},
        },
        "review_status": False,
    }
    assert all(verification_gates(summary).values())
    gates = verification_gates(summary, require_human_study=True)
    assert not gates["supplied_paired_student_sessions"]
    assert not gates["measured_time_reduction_target"]
    assert not gates["measured_satisfaction_target"]
    assert not gates["supplied_two_reviewer_labels"]
