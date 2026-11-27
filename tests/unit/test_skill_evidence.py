"""Report Table 7: unknown evidence is not confirmed lack of competence."""

import pytest
from pydantic import ValidationError

from tools.ranker import assess_skill_evidence, score_opportunity
from tools.schemas import Listing, Profile


def listing(**changes):
    return Listing(
        listing_id="evidence",
        source_id="fixture",
        source_record_id="1",
        canonical_url="https://example.invalid/evidence",
        title="Intern",
        organization="Fixture",
        description="Skill evidence test",
        required_skills=["Python", "SQL", "Rust"],
        **changes,
    )


def test_positive_negative_unknown_have_separate_denominators():
    profile = Profile(
        profile_id="p",
        full_name="Student",
        email="",
        skills=["Python"],
        absent_skills=["SQL"],
    )
    result = assess_skill_evidence(listing(), profile)
    assert result == {
        "score": 0.5,
        "matched": ["Python"],
        "missing": ["SQL"],
        "unknown": ["Rust"],
        "coverage": pytest.approx(2 / 3),
    }
    breakdown = score_opportunity(listing(), profile)
    assert breakdown.unknown_skills == ["Rust"]
    assert breakdown.missing_skills == ["SQL"]
    assert breakdown.weights_version == "ranker_v2"


def test_no_profile_evidence_removes_skill_factor():
    profile = Profile(profile_id="p", full_name="", email="")
    result = assess_skill_evidence(listing(), profile)
    assert result["score"] is None and result["coverage"] == 0
    breakdown = score_opportunity(listing(), profile)
    assert "skills" not in breakdown.weights_used
    assert breakdown.unknown_skills == ["Python", "SQL", "Rust"]


def test_weighted_known_skill_denominator_and_weighted_coverage():
    profile = Profile(
        profile_id="p", full_name="", email="", skills=["Python"], absent_skills=["SQL"]
    )
    result = assess_skill_evidence(
        listing(required_skill_weights={"Python": 3, "SQL": 1, "Rust": 2}), profile
    )
    assert result["score"] == 0.75
    assert result["coverage"] == pytest.approx(4 / 6)


def test_sparse_positive_evidence_does_not_hide_unknown_skills():
    result = assess_skill_evidence(
        listing(), Profile(profile_id="p", full_name="", email="", skills=["Python"])
    )
    assert result["score"] == 1
    assert result["coverage"] == pytest.approx(1 / 3)
    assert result["unknown"] == ["SQL", "Rust"]


@pytest.mark.parametrize(
    "weights",
    [
        {"Rust": float("nan")},
        {"Rust": 0},
        {"Scala": 1},
        {"Python": -1},
        {"Python": 1, "python": 2},
    ],
)
def test_invalid_skill_weights_rejected(weights):
    with pytest.raises(ValidationError):
        listing(required_skill_weights=weights)


def test_conflicting_evidence_rejected_at_boundary():
    with pytest.raises(ValidationError):
        Profile(
            profile_id="p",
            full_name="",
            email="",
            skills=[" Python "],
            absent_skills=["python"],
        )


def test_actual_fallback_backend_and_custom_weight_identity(monkeypatch):
    class BrokenEncoder:
        def encode(self, _):
            raise RuntimeError("injected inference failure")

    monkeypatch.setattr("tools.ranker._get_embedding_model", lambda: BrokenEncoder())
    profile = Profile(profile_id="p", full_name="", email="", skills=["Python"])
    score = score_opportunity(listing(), profile, custom_weights={"skills": 0.6})
    assert score.semantic_backend == "TF-IDF fallback"
    assert score.embedding_revision is None
    assert score.weights_version.startswith("ranker_v2/")
    assert (
        score.weights_version
        != score_opportunity(
            listing(), profile, custom_weights={"skills": 0.7}
        ).weights_version
    )


@pytest.mark.parametrize("invalid", [float("nan"), float("inf")])
def test_nonfinite_embeddings_use_the_declared_fallback(monkeypatch, invalid):
    import numpy as np

    class InvalidEncoder:
        def encode(self, _):
            return np.array([[invalid, 1.0], [1.0, 1.0]])

    monkeypatch.setattr("tools.ranker._get_embedding_model", lambda: InvalidEncoder())
    profile = Profile(profile_id="p", full_name="", email="", skills=["Python"])
    score = score_opportunity(listing(), profile)
    assert score.semantic_backend == "TF-IDF fallback"
    assert score.total_score is not None and 0 <= score.total_score <= 1
