"""The reviewer workflow cannot mistake empty worksheets for collected evidence."""

import csv
import json

import pytest

from eval.review_labels import analyze_review, export_template


def small_fixture(tmp_path):
    path = tmp_path / "fixture.json"
    path.write_text(
        json.dumps(
            {
                "queries": [{"query_id": "q", "goal": "Find Python roles"}],
                "listings": [
                    {
                        "listing_id": "a",
                        "title": "Python Intern",
                        "description": "Python APIs",
                    },
                    {
                        "listing_id": "b",
                        "title": "Sales Intern",
                        "description": "Sales outreach",
                    },
                ],
            }
        )
    )
    return path


def test_blank_review_is_rejected_and_template_is_not_overwritten(tmp_path):
    fixture = small_fixture(tmp_path)
    path = tmp_path / "review.csv"
    export_template(path, fixture)
    with pytest.raises(FileExistsError):
        export_template(path, fixture)
    with pytest.raises(ValueError):
        analyze_review(path, fixture)


def test_supplied_review_reports_disagreement_and_rejects_same_reviewer(tmp_path):
    fixture = small_fixture(tmp_path)
    path = tmp_path / "review.csv"
    export_template(path, fixture)
    with path.open(newline="") as stream:
        rows = list(csv.DictReader(stream))
    for i, row in enumerate(rows):
        row.update(
            reviewer_a="reviewer-A",
            reviewer_b="reviewer-B",
            label_a=str(1 - i),
            label_b="1",
            adjudicated_label=str(1 - i),
            adjudication_note="Test-only synthetic review; resolve against stated role goal",
        )

    def save():
        with path.open("w", newline="") as stream:
            writer = csv.DictWriter(stream, fieldnames=rows[0].keys())
            writer.writeheader()
            writer.writerows(rows)

    save()
    result = analyze_review(path, fixture)
    assert result["agreement"] == 0.5 and result["pair_count"] == 2
    assert result["resolved_labels"][1]["disagreement"]
    rows[0]["reviewer_b"] = "reviewer-A"
    save()
    with pytest.raises(ValueError):
        analyze_review(path, fixture)
