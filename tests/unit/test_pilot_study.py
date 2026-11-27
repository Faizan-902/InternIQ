"""Regression coverage for study provenance and invalid measurements."""
from copy import deepcopy
import json

import pytest

from eval.pilot_study import PILOT_STUDY_PARTICIPANTS, analyze_pilot_study, run_pilot_study


def test_demo_records_are_explicitly_synthetic(tmp_path):
    result = run_pilot_study(output_dir=tmp_path)
    assert result["data_source"] == "simulation"
    assert result["study_status"] == "real_participant_collection_pending"
    assert "simulation" in (tmp_path / "evaluation_report.md").read_text()


def test_imported_measurements_are_analyzed(tmp_path):
    trials = deepcopy(PILOT_STUDY_PARTICIPANTS[:2])
    trials[0]["manual_time_minutes"] = 10
    trials[0]["interniq_time_minutes"] = 5
    trials[1]["manual_time_minutes"] = 20
    trials[1]["interniq_time_minutes"] = 10
    source = tmp_path / "measurements.json"
    source.write_text(json.dumps(trials))
    result = run_pilot_study(source, tmp_path)
    assert result["data_source"] == "measured"
    assert result["timing_metrics"]["median_reduction_percentage"] == 50
    assert not result["timing_metrics"]["target_met"]
    assert result["counterbalanced"]


@pytest.mark.parametrize("value", [float("inf"), float("nan"), -1, True, "10", None])
@pytest.mark.parametrize("field", ["manual_time_minutes", "interniq_time_minutes"])
def test_invalid_trial_times_are_rejected(field, value):
    trials = deepcopy(PILOT_STUDY_PARTICIPANTS[:1])
    trials[0][field] = value
    with pytest.raises(ValueError):
        analyze_pilot_study(trials)


def test_duplicate_participants_are_rejected():
    with pytest.raises(ValueError):
        analyze_pilot_study([PILOT_STUDY_PARTICIPANTS[0]] * 2)


@pytest.mark.parametrize("value", [True, 1.0, 0, 6])
def test_survey_requires_integer_likert_scores(value):
    trials = deepcopy(PILOT_STUDY_PARTICIPANTS[:1])
    trials[0]["satisfaction_scores"]["Q1_transparency"] = value
    with pytest.raises(ValueError):
        analyze_pilot_study(trials)


def test_simulation_report_never_labels_synthetic_values_as_measured(tmp_path):
    result=run_pilot_study(output_dir=tmp_path)
    report=(tmp_path/'evaluation_report.md').read_text()
    assert 'Synthetic calculation (not measured)' in report
    assert 'Measured Result' not in report
    assert 'Illustrative calculation only' in report
    assert result['timing_metrics']['empirical_target_met'] is None
    assert result['survey_metrics']['empirical_target_met'] is None
