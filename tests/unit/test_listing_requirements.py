"""Explicit source requirements and uncertainty survive normalization and persistence."""

from datetime import date

import pytest

from tools.eligibility import check_eligibility
from tools.listing_requirements import is_internship, normalize_listing_requirements
from tools.schemas import Education, EligibilityVerdict, Listing, Profile


def listing(text, **extra):
    return Listing(
        listing_id="live-role",
        source_id="lever",
        source_record_id="id",
        canonical_url="https://jobs.lever.co/example/id",
        title="Software Intern",
        organization="Example",
        description=text,
        **extra,
    )


def profile(score=3.5, scale=4):
    return Profile(
        profile_id="synthetic",
        full_name="Synthetic",
        email="",
        education=[
            Education(
                degree="B.Tech", branch="Computer Science", cgpa=score, max_cgpa=scale
            )
        ],
    )


def test_explicit_deadline_gpa_years_and_skill_quotes():
    item = normalize_listing_requirements(
        listing(
            "Apply by 2030-01-01\nMinimum GPA 3.2/4\nGraduation 2027 or 2028\nRequired skills: Python, SQL"
        )
    )
    assert item.deadline == "2030-01-01"
    assert item.min_gpa == 3.2 and item.min_gpa_scale == 4
    assert item.eligible_years == [2027, 2028]
    assert item.required_skills == ["Python", "SQL"]
    assert "Requirement quote: Minimum GPA 3.2/4" in item.source_evidence


def test_same_explicit_four_point_scale_compares_without_conversion():
    item = normalize_listing_requirements(
        listing("Apply by 2030-01-01\nMinimum GPA 3.2/4")
    )
    assert (
        check_eligibility(item, profile(), current_date=date(2026, 12, 3)).verdict
        == EligibilityVerdict.ELIGIBLE
    )
    assert (
        check_eligibility(item, profile(3.1), current_date=date(2026, 12, 3)).verdict
        == EligibilityVerdict.INELIGIBLE
    )
    assert (
        check_eligibility(
            item, profile(8.8, 10), current_date=date(2026, 12, 3)
        ).verdict
        == EligibilityVerdict.UNKNOWN
    )


def test_no_inferred_scale_or_posting_date_deadline():
    item = normalize_listing_requirements(
        listing("Updated 2026-12-03. Interns start January 2027.\nMinimum GPA 3.2")
    )
    assert item.deadline is None and item.min_gpa == 3.2 and item.min_gpa_scale is None
    assert item.eligible_years == []
    assert check_eligibility(item, profile()).verdict == EligibilityVerdict.UNKNOWN


@pytest.mark.parametrize(
    "clause",
    [
        "Must be pursuing a PhD degree.",
        "Work authorization is required.",
        "No sponsorship available.",
    ],
)
def test_unhandled_academic_and_authorization_clauses_require_review(clause):
    item = normalize_listing_requirements(listing("Apply by 2030-01-01\n" + clause))
    assert item.requirements_review_required
    assert check_eligibility(item, profile()).verdict == EligibilityVerdict.UNKNOWN


def test_conflicting_deadlines_and_invalid_dates_are_not_guessed():
    item = normalize_listing_requirements(
        listing("Apply by 2030-01-01\nDeadline: 2030-02-01")
    )
    assert item.deadline is None and item.requirements_review_required
    assert (
        normalize_listing_requirements(listing("Deadline: 2030-02-31")).deadline is None
    )


def test_intern_is_not_internal_and_source_commitment_can_disambiguate():
    assert not is_internship(
        listing("").model_copy(update={"title": "AI Engineer, Internal Tools"})
    )
    assert is_internship(
        listing("").model_copy(
            update={
                "title": "Engineer",
                "source_evidence": ["Source commitment: Internship"],
            }
        )
    )


def test_preferred_skills_are_not_hard_requirements():
    item = normalize_listing_requirements(
        listing("Experience with Python required.\nSQL skills preferred, not required.")
    )
    assert item.required_skills == ["Python"] and item.preferred_skills == ["SQL"]


def test_review_flag_and_quotes_survive_sqlite(tmp_path):
    from tools.tracker import ApplicationTracker

    tracker = ApplicationTracker(tmp_path / "owned.db")
    item = normalize_listing_requirements(listing("Must be pursuing a degree."))
    tracker.save_opportunity(item, workspace_id="owned")
    restored = tracker.get_opportunity(item.listing_id, workspace_id="owned")
    assert (
        restored.requirements_review_required
        and restored.source_evidence == item.source_evidence
    )


def test_equal_opportunity_statement_is_not_an_authorization_requirement():
    statement = "Equal opportunity regardless of race, age, citizenship, marital status."
    item = normalize_listing_requirements(listing(statement))
    result = check_eligibility(item, profile())
    assert result.unknown_factors == ["Deadline is unspecified in listing"]
    mixed = normalize_listing_requirements(listing(statement + " Work authorization is required."))
    assert mixed.requirements_review_required
