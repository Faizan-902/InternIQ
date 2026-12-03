"""
Unit Tests for Deterministic Eligibility Verification Engine
Owner: Mohd Faizan Khan (Team HumanBot)
"""

from datetime import date

import pytest

from tools.eligibility import check_eligibility
from tools.schemas import (
    Education,
    EligibilityVerdict,
    Listing,
    Preference,
    Profile,
    WorkMode,
)


@pytest.fixture
def base_profile():
    return Profile(
        profile_id="prof_faizan",
        full_name="Mohd Faizan Khan",
        email="faizan@example.edu",
        education=[
            Education(
                degree="B.Tech Computer Science & Engineering",
                institution="S-VYASA University",
                branch="Computer Science",
                graduation_year=2026,
                cgpa=8.8,
                max_cgpa=10.0,
                is_verified=True,
            )
        ],
        skills=["Python", "Machine Learning", "Pydantic", "SQL"],
    )


@pytest.fixture
def base_listing():
    return Listing(
        listing_id="opp_google_01",
        source_id="greenhouse",
        source_record_id="gh_101",
        canonical_url="https://careers.google.com/jobs/results/101",
        title="Software Engineering Intern - Machine Learning",
        organization="Google",
        description="Join the ML research team working on large models.",
        locations=["Bangalore"],
        work_mode=WorkMode.HYBRID,
        deadline="2026-12-31",
        min_gpa=7.5,
        eligible_branches=["Computer Science", "Information Technology", "Data Science"],
        eligible_years=[2026, 2027],
        required_skills=["Python", "Machine Learning"],
    )


def test_eligible_candidate(base_listing, base_profile):
    """Candidate satisfies all hard constraints."""
    ref_date = date(2026, 11, 15)
    result = check_eligibility(base_listing, base_profile, current_date=ref_date)
    assert result.verdict == EligibilityVerdict.ELIGIBLE
    assert len(result.disqualifiers) == 0
    assert any("Application deadline is valid" in r for r in result.reasons)
    assert any("Graduation year satisfied" in r for r in result.reasons)


def test_expired_deadline_disqualifies(base_listing, base_profile):
    """Listing deadline expired yesterday -> strictly INELIGIBLE."""
    base_listing.deadline = "2026-11-14"
    ref_date = date(2026, 11, 15)
    result = check_eligibility(base_listing, base_profile, current_date=ref_date)
    assert result.verdict == EligibilityVerdict.INELIGIBLE
    assert any("expired" in d.lower() for d in result.disqualifiers)


def test_graduation_year_mismatch(base_listing, base_profile):
    """Role requires 2024 or 2025 graduates, student is 2026 -> INELIGIBLE."""
    base_listing.eligible_years = [2024, 2025]
    ref_date = date(2026, 11, 15)
    result = check_eligibility(base_listing, base_profile, current_date=ref_date)
    assert result.verdict == EligibilityVerdict.INELIGIBLE
    assert any("Graduation year mismatch" in d for d in result.disqualifiers)


def test_branch_mismatch(base_listing, base_profile):
    """Role requires Mechanical or Civil engineering -> INELIGIBLE."""
    base_listing.eligible_branches = ["Mechanical Engineering", "Civil Engineering"]
    ref_date = date(2026, 11, 15)
    result = check_eligibility(base_listing, base_profile, current_date=ref_date)
    assert result.verdict == EligibilityVerdict.INELIGIBLE
    assert any("Eligible branch requirement not met" in d for d in result.disqualifiers)


def test_min_gpa_failure(base_listing, base_profile):
    """Role requires 9.0 CGPA, student has 8.8 -> INELIGIBLE."""
    base_listing.min_gpa = 9.0
    ref_date = date(2026, 11, 15)
    result = check_eligibility(base_listing, base_profile, current_date=ref_date)
    assert result.verdict == EligibilityVerdict.INELIGIBLE
    assert any("Minimum CGPA not met" in d for d in result.disqualifiers)


def test_unknown_when_profile_gpa_missing(base_listing, base_profile):
    """Role specifies min GPA 8.0, but candidate profile does not specify CGPA -> UNKNOWN."""
    base_profile.education[0].cgpa = None
    base_listing.min_gpa = 8.0
    ref_date = date(2026, 11, 15)
    result = check_eligibility(base_listing, base_profile, current_date=ref_date)
    assert result.verdict == EligibilityVerdict.UNKNOWN
    assert any("Candidate CGPA/GPA is unspecified" in u for u in result.unknown_factors)


def test_hard_work_mode_constraint(base_listing, base_profile):
    """Student has hard preference for Remote, but listing is On-Site -> INELIGIBLE."""
    base_listing.work_mode = WorkMode.ON_SITE
    preference = Preference(
        profile_id="prof_faizan",
        work_modes=[WorkMode.REMOTE],
        constraints={"hard_work_mode": True},
    )
    ref_date = date(2026, 11, 15)
    result = check_eligibility(base_listing, base_profile, preference=preference, current_date=ref_date)
    assert result.verdict == EligibilityVerdict.INELIGIBLE
    assert any("Work mode conflict" in d for d in result.disqualifiers)


def test_academic_requirements_belong_to_one_credential(base_listing, base_profile):
    first = base_profile.education[0]
    base_profile.education = [
        first.model_copy(update={"graduation_year": 2024}),
        first.model_copy(update={"branch": "Mechanical Engineering", "cgpa": 7.0}),
    ]
    result = check_eligibility(base_listing, base_profile, current_date=date(2026, 11, 15))
    assert result.verdict == EligibilityVerdict.INELIGIBLE


def test_generic_degree_and_unknown_work_mode_require_review(base_listing, base_profile):
    base_profile.education[0].degree = "B.Tech"
    base_profile.education[0].branch = None
    base_listing.work_mode = WorkMode.UNKNOWN
    preference = Preference(
        profile_id=base_profile.profile_id, work_modes=[WorkMode.REMOTE],
        constraints={"hard_work_mode": True},
    )
    result = check_eligibility(base_listing, base_profile, preference, date(2026, 11, 15))
    assert result.verdict == EligibilityVerdict.UNKNOWN
    assert any("branch" in reason for reason in result.unknown_factors)
    assert any("work mode" in reason for reason in result.unknown_factors)


def test_doctoral_requirement_is_canonical_and_missing_evidence_is_unknown(base_listing, base_profile):
    base_listing.title = 'PhD Intern, AI Applied Scientist'
    assert check_eligibility(base_listing, base_profile, current_date=date(2026,11,15)).verdict == EligibilityVerdict.INELIGIBLE
    base_profile.education = []
    assert check_eligibility(base_listing, base_profile, current_date=date(2026,11,15)).verdict == EligibilityVerdict.UNKNOWN


def test_doctoral_degree_and_other_requirements_must_share_one_credential(base_listing, base_profile):
    base_listing.title = 'PhD Intern, AI Applied Scientist'
    base_profile.education.append(Education(degree='PhD Computer Science',branch='Computer Science', graduation_year=2030,cgpa=9,max_cgpa=10))
    assert check_eligibility(base_listing, base_profile, current_date=date(2026,11,15)).verdict == EligibilityVerdict.INELIGIBLE
    base_profile.education[-1].graduation_year = 2027
    assert check_eligibility(base_listing, base_profile, current_date=date(2026,11,15)).verdict == EligibilityVerdict.ELIGIBLE


def test_high_school_outreach_role_does_not_imply_student_restriction(base_listing, base_profile):
    base_listing.title = 'High School Outreach Intern'
    assert check_eligibility(base_listing, base_profile, current_date=date(2026,11,15)).verdict == EligibilityVerdict.ELIGIBLE
