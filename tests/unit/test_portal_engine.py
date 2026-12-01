"""Portal contract checks against canonical Python rules; no participant data."""

from datetime import date, timedelta

import pytest
from fastapi.testclient import TestClient

from backend.portal_engine import (
    DraftRequest,
    Edits,
    PortalListing,
    PortalProfile,
    RankRequest,
    app,
    assessment,
    draft,
    rank,
)
from tools.ranker import DEFAULT_WEIGHTS, score_opportunity


@pytest.fixture
def context(monkeypatch):
    monkeypatch.setattr("tools.ranker._EMBEDDING_FAILED", True)
    monkeypatch.setattr("tools.ranker._EMBEDDING_MODEL", None)
    monkeypatch.setenv("LLM_PROVIDER", "deterministic")
    profile = PortalProfile(
        name="Asha Sample",
        email="asha@example.test",
        degree="B.Tech",
        branch="Computer Science",
        graduationYear=2027,
        skills=["Python"],
        factsConfirmed=True,
        resumeParsed=True,
    )
    listing = PortalListing(
        id="sample",
        company="Example",
        role="Software Intern",
        description="Python SQL internship.",
        requiredSkills=["Python", "SQL"],
        eligibleYears=[2027],
        branches=["Computer Science"],
        deadlineDate=(date.today() + timedelta(days=10)).isoformat(),
        url="https://example.com/job",
    )
    return profile, listing


def test_portal_matches_canonical_four_factor_score(context):
    profile, listing = context
    candidate, preferences, opportunity, _, _ = assessment(listing, profile)
    direct = score_opportunity(opportunity, candidate, preferences)
    result = rank(RankRequest(profile=profile, listings=[listing]))
    actual = result["opportunities"][0]
    assert actual["factorScores"] == direct.factor_scores
    assert actual["weightsUsed"] == direct.weights_used
    assert actual["matchScore"] == round(100 * direct.total_score)
    assert actual["unknownSkills"] == ["SQL"]
    assert actual["missingSkills"] == []
    assert actual["evidenceCoverage"] == 0.5
    assert actual["semanticBackend"] == "TF-IDF fallback"
    assert "retrievedAt" not in actual
    assert result["defaultWeights"] == DEFAULT_WEIGHTS


def test_explicit_absence_and_unknown_have_distinct_scores(context):
    profile, listing = context
    unknown = rank(RankRequest(profile=profile, listings=[listing]))["opportunities"][0]
    profile.absentSkills = ["SQL"]
    absent = rank(RankRequest(profile=profile, listings=[listing]))["opportunities"][0]
    assert unknown["factorScores"]["skills"] == 1
    assert absent["factorScores"]["skills"] == 0.5
    assert absent["missingSkills"] == ["SQL"]
    assert absent["unknownSkills"] == []
    assert absent["evidenceCoverage"] == 1


@pytest.mark.parametrize(
    "change", ["expired", "unknown_deadline", "wrong_year", "risk", "unconfirmed"]
)
def test_unsafe_or_unconfirmed_context_blocks_drafting(context, change):
    profile, listing = context
    if change == "expired":
        listing.deadlineDate = "2020-01-01"
    if change == "unknown_deadline":
        listing.deadlineDate = None
    if change == "wrong_year":
        profile.graduationYear = 2030
    if change == "risk":
        listing.description = "Pay a registration fee before interview."
    if change == "unconfirmed":
        profile.factsConfirmed = False
    output = rank(RankRequest(profile=profile, listings=[listing]))["opportunities"][0]
    if change != "unconfirmed":
        assert output["scoreAvailable"] is False
    with pytest.raises(Exception) as failure:
        draft(DraftRequest(profile=profile, listing=listing))
    assert failure.value.status_code == 409


def test_edited_claims_are_audited_without_silent_repair(context):
    profile, listing = context
    packet = draft(DraftRequest(profile=profile, listing=listing))
    assert packet["profileFactsVerified"]
    assert packet["generationMetadata"]["backend"] == "deterministic"
    malicious = "I won an international award and improved revenue by 90%."
    edited = draft(
        DraftRequest(
            profile=profile,
            listing=listing,
            edits=Edits(tailoredBullets=[malicious], coverLetter=packet["coverLetter"]),
        )
    )
    assert not edited["profileFactsVerified"]
    assert malicious in edited["audit"]
    assert malicious in edited["tailoredBullets"]
    assert not edited["approved"]


def test_live_ats_rolling_posting_without_deadline_is_eligible_when_no_other_unknowns(context):
    profile, listing = context
    listing.source = "greenhouse"
    listing.deadlineDate = None
    output = rank(RankRequest(profile=profile, listings=[listing]))["opportunities"][0]
    assert output["eligible"] == "ELIGIBLE"
    assert output["scoreAvailable"] is True
    assert output["matchScore"] > 0
    assert any("Open rolling posting" in r for r in output["eligibilityReasons"])
    # Missing academic criteria still keeps it UNKNOWN even for live ATS feeds.
    listing.minGpa = 8.0
    listing.gpaScale = 10.0
    output_unknown = rank(RankRequest(profile=profile, listings=[listing]))["opportunities"][0]
    assert output_unknown["eligible"] == "UNKNOWN"
    assert output_unknown["scoreAvailable"] is False


def test_phd_and_high_school_roles_are_ineligible_for_btech_candidate(context):
    profile, listing = context
    profile.degree = "Bachelor of Technology"
    listing.source = "greenhouse"
    listing.deadlineDate = None

    phd_listing = listing.model_copy(update={"id": "phd-1", "role": "PhD Intern, AI Applied Scientist (2027)"})
    hs_listing = listing.model_copy(update={"id": "hs-1", "role": "High School Internship, Software Engineering (Summer 2027)"})

    ranked = rank(RankRequest(profile=profile, listings=[phd_listing, hs_listing]))["opportunities"]
    by_id = {item["id"]: item for item in ranked}
    assert by_id["phd-1"]["eligible"] == "INELIGIBLE"
    assert by_id["hs-1"]["eligible"] == "INELIGIBLE"


def test_missing_gpa_scale_is_review_only(context):
    profile, listing = context
    listing.minGpa = 3
    listing.gpaScale = 4
    profile.gpa = 3.7
    profile.gpaScale = 4
    item = rank(RankRequest(profile=profile, listings=[listing]))["opportunities"][0]
    assert item["eligible"] == "UNKNOWN"
    assert not item["scoreAvailable"]


def test_service_requires_authentication_and_bounds_input(monkeypatch, context):
    monkeypatch.setenv("INTERNIQ_ENGINE_SECRET", "test-service-secret")
    client = TestClient(app)
    profile, listing = context
    payload = RankRequest(profile=profile, listings=[listing]).model_dump()
    assert client.post("/rank", json=payload).status_code == 401
    headers = {"Authorization": "Bearer test-service-secret"}
    assert client.post("/rank", json=payload, headers=headers).status_code == 200
    assert (
        client.post("/rank", content=b"x" * 1_000_001, headers=headers).status_code
        == 413
    )
    assert (
        client.post(
            "/rank", json={"profile": {}, "listings": [{}]}, headers=headers
        ).status_code
        == 422
    )


def test_ineligible_is_excluded_before_semantic_ranking(context, monkeypatch):
    profile, listing = context
    listing.deadlineDate = "2020-01-01"

    def should_not_run(*args, **kwargs):
        raise AssertionError("Ineligible listing reached the scorer")

    monkeypatch.setattr("backend.portal_engine.score_opportunity", should_not_run)
    result = rank(RankRequest(profile=profile, listings=[listing]))["opportunities"][0]
    assert result["semanticBackend"] == "not_ranked"
    assert result["scoreAvailable"] is False


def test_new_profile_confirmation_contract_cannot_be_bypassed_by_legacy_flag(context):
    profile, listing = context
    profile.factsConfirmed = True
    profile.profileConfirmed = False
    with pytest.raises(Exception) as failure:
        draft(DraftRequest(profile=profile, listing=listing))
    assert failure.value.status_code == 409


@pytest.mark.parametrize("condition", ["work_mode", "missing_stipend", "low_stipend"])
def test_explicit_web_hard_constraints_are_enforced(context, condition):
    profile, listing = context
    if condition == "work_mode":
        profile.workModesPreference = ["remote"]
        profile.hardWorkMode = True
        listing.workMode = "on_site"
    else:
        profile.hardMinStipend = True
        profile.minStipend = 20000
        listing.stipend = 10000 if condition == "low_stipend" else None
    item = rank(RankRequest(profile=profile, listings=[listing]))["opportunities"][0]
    assert not item["scoreAvailable"]
    assert item["eligible"] == (
        "UNKNOWN" if condition == "missing_stipend" else "INELIGIBLE"
    )


def test_confirmed_skill_bullets_from_graph_match_portal_engine_audit(context):
    profile, listing = context
    profile.skills = ["Python", "JavaScript", "TypeScript"]
    profile.projects = ["Built a Python and SQL course planner."]
    edited = draft(
        DraftRequest(
            profile=profile,
            listing=listing,
            edits=Edits(
                tailoredBullets=[
                    "Resume project 1: Built a Python and SQL course planner.",
                    "Python",
                    "JavaScript",
                    "TypeScript",
                ],
                coverLetter="Dear Hiring Team at Example,\n\nI am writing to express my strong interest in the Software Intern role.\nMy skills include Python, JavaScript, TypeScript.\n\nThank you for your consideration.\n\nSincerely,\nAsha Sample",
            ),
        )
    )
    assert edited["profileFactsVerified"] is True
    assert edited["audit"] == []
