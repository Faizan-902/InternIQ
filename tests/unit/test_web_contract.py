"""Shared eligibility contract required by the Next.js graph adapter."""

from datetime import date

import pytest

from tools.eligibility import check_eligibility
from tools.schemas import Education, Listing, Preference, Profile


def candidate():
    return Profile(
        profile_id="web-contract",
        full_name="Test Student",
        email="test@example.com",
        education=[
            Education(
                degree="CS",
                institution="Test",
                graduation_year=2027,
                cgpa=8,
                max_cgpa=10,
                is_verified=True,
            )
        ],
    )


@pytest.mark.parametrize(
    "stipend,currency,expected", [
        (None, "INR", "unknown"), (5000, "INR", "ineligible"),
        (10000, "INR", "eligible"), (5000, "USD", "unknown"),
        (20000, "USD", "unknown"),
    ]
)
def test_explicit_hard_stipend_from_web(stipend, currency, expected):
    profile = candidate()
    listing = Listing(
        listing_id="role",
        source_id="manual_csv",
        source_record_id="role",
        canonical_url="https://example.com/role",
        title="Intern",
        description="Test role",
        organization="Example",
        deadline="2090-01-01",
        stipend=stipend,
        currency=currency,
    )
    preference = Preference(
        profile_id=profile.profile_id,
        min_stipend=10000,
        constraints={"hard_min_stipend": True},
    )
    assert (
        check_eligibility(listing, profile, preference, date(2026, 12, 1)).verdict.value
        == expected
    )


@pytest.mark.parametrize("scale", [None, 4])
def test_unavailable_or_different_listing_gpa_scale_needs_review(scale):
    listing = Listing(
        listing_id="role",
        source_id="manual_csv",
        source_record_id="role",
        canonical_url="https://example.com/role",
        title="Intern",
        description="Test role",
        organization="Example",
        deadline="2090-01-01",
        min_gpa=3,
        min_gpa_scale=scale,
    )
    assert (
        check_eligibility(
            listing, candidate(), current_date=date(2026, 12, 1)
        ).verdict.value
        == "unknown"
    )
