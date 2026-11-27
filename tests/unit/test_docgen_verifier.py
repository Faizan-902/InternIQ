"""
Unit Tests for Profile-Grounded Document Generation & Claim Verifier
Owner: Mohd Faizan Khan (Team HumanBot)
"""

import pytest

from agent.verifier import ClaimVerifier
from tools.docgen import (
    generate_application_draft,
    generate_application_draft_llm,
)
from tools.schemas import (
    ClaimStatus,
    Education,
    EvidenceFact,
    Listing,
    Profile,
    Project,
    WorkMode,
)


@pytest.fixture
def candidate_profile():
    return Profile(
        profile_id="prof_001",
        full_name="Mohd Faizan Khan",
        email="faizan@example.edu",
        education=[
            Education(
                degree="B.Tech Computer Science & Engineering",
                institution="S-VYASA University",
                graduation_year=2026,
                cgpa=8.8,
            )
        ],
        skills=["Python", "Machine Learning", "PyTorch", "SQL", "Git"],
        projects=[
            Project(
                title="Agentic Workflow Orchestrator",
                description="Built an autonomous multi-agent system in Python and LangGraph with automated verification",
                skills_used=["Python", "LangGraph", "Git"],
            )
        ],
        confirmed_facts=[
            EvidenceFact(
                fact_id="fact_python_01",
                fact_type="skill",
                text="Proficient in Python and machine learning pipelines",
                source_doc="resume.pdf",
                confidence=1.0,
                confirmed_by_user=True,
            ),
            EvidenceFact(
                fact_id="fact_proj_01",
                fact_type="project_achievement",
                text="Engineered an agentic workflow in Python with verifiable deterministic checks",
                source_doc="resume.pdf",
                confidence=1.0,
                confirmed_by_user=True,
            ),
        ],
    )


@pytest.fixture
def sample_listing():
    return Listing(
        listing_id="opp_ml_01",
        source_id="greenhouse",
        source_record_id="gh_99",
        canonical_url="https://example.com/ml-intern",
        title="Machine Learning Intern",
        organization="Nova AI Labs",
        description="Develop deep learning models and agentic workflows in Python.",
        locations=["Bangalore"],
        work_mode=WorkMode.HYBRID,
        required_skills=["Python", "Machine Learning"],
    )


def test_grounded_generation_produces_zero_unsupported_claims(
    sample_listing, candidate_profile
):
    """Clean generation produces 100% grounded materials with zero unsupported claims."""
    draft = generate_application_draft(sample_listing, candidate_profile)
    assert draft.is_fully_grounded
    assert draft.unsupported_claim_count == 0
    assert len(draft.tailored_resume_bullets) > 0
    assert "Nova AI Labs" in draft.cover_letter
    assert "Mohd Faizan Khan" in draft.cover_letter

    # Ensure all claims in audit trail are supported
    for claim in draft.claims:
        assert claim.status in (ClaimStatus.SUPPORTED, ClaimStatus.AMBIGUOUS)


def test_adversarial_hallucination_detected_and_repaired(
    sample_listing, candidate_profile
):
    """
    When an ungrounded claim is injected (e.g. claiming Rust and 99.9% uptime),
    the ClaimVerifier flags it as UNSUPPORTED and the generator repairs it.
    """
    fake_claim = "Led enterprise distributed cluster in Rust with 99.9% uptime"
    draft = generate_application_draft(
        sample_listing,
        candidate_profile,
        max_regeneration_attempts=2,
        adversarial_unsupported_text=fake_claim,
    )
    # The repair loop should have eliminated the fake claim across attempts
    assert fake_claim not in draft.tailored_resume_bullets
    assert draft.is_fully_grounded
    assert draft.unsupported_claim_count == 0


def test_claim_verifier_flags_unsupported_technical_skill(candidate_profile):
    """Direct verifier test: claiming Golang/Docker when not in profile facts -> UNSUPPORTED."""
    verifier = ClaimVerifier(candidate_profile)
    sentence = (
        "Designed backend microservices in Go and deployed with Docker containers."
    )
    audit = verifier.verify_sentence(sentence, claim_id="test_c1")
    assert audit.status == ClaimStatus.UNSUPPORTED
    assert not audit.supporting_fact_ids


def test_llm_adapter_with_grounded_response(sample_listing, candidate_profile):
    """When LLM returns grounded facts, draft is verified clean with 0 unsupported claims."""

    def mock_compliant_llm(prompt: str) -> dict:
        return {
            "bullets": [
                "Agentic Workflow Orchestrator: Built an autonomous multi-agent system in Python and LangGraph with automated verification",
                "Proficient in Python and machine learning pipelines.",
            ],
            "cover_letter": (
                "Dear Hiring Team at Nova AI Labs,\n\n"
                "I am writing to express my strong interest in the Machine Learning Intern role. "
                "My education includes B.Tech Computer Science & Engineering at S-VYASA University. "
                "My skills include Python, PyTorch.\n\n"
                "Sincerely,\nMohd Faizan Khan"
            ),
        }

    draft = generate_application_draft_llm(
        sample_listing, candidate_profile, llm_callable=mock_compliant_llm
    )
    assert draft.is_fully_grounded is True
    assert draft.unsupported_claim_count == 0
    assert len(draft.tailored_resume_bullets) == 2
    assert draft.version == 1


def test_llm_adapter_catches_hallucinating_model_and_repairs(
    sample_listing, candidate_profile
):
    """When LLM hallucinates unconfirmed skills (Rust/AWS/Kubernetes), repair loop removes them."""

    def mock_hallucinating_llm(prompt: str) -> dict:
        return {
            "bullets": [
                "Engineered agentic workflow assistant using Python and LangGraph.",
                "Led enterprise cloud migration to AWS and orchestrated 100+ Kubernetes clusters.",  # Hallucinated!
                "Authored high-throughput distributed actors in Rust.",  # Hallucinated!
            ],
            "cover_letter": (
                "Dear Hiring Team at Nova AI Labs,\n\n"
                "I am writing to express my strong interest in the Machine Learning Intern role. "
                "I am currently pursuing my B.Tech Computer Science & Engineering at S-VYASA University.\n\n"
                "Sincerely,\nMohd Faizan Khan"
            ),
        }

    draft = generate_application_draft_llm(
        sample_listing,
        candidate_profile,
        llm_callable=mock_hallucinating_llm,
        max_regeneration_attempts=2,
    )
    assert draft.is_fully_grounded is True
    assert draft.unsupported_claim_count == 0
    # The hallucinated bullets (Rust, Kubernetes, AWS) must have been eliminated!
    for b in draft.tailored_resume_bullets:
        assert "kubernetes" not in b.lower()
        assert "rust" not in b.lower()


def test_llm_adapter_gracefully_falls_back_on_exception(
    sample_listing, candidate_profile
):
    """When LLM raises a network timeout or quota error, falls back cleanly to deterministic template."""

    def broken_llm(prompt: str):
        raise ConnectionError("LLM upstream provider timeout")

    draft = generate_application_draft_llm(
        sample_listing, candidate_profile, llm_callable=broken_llm
    )
    assert draft.is_fully_grounded is True
    assert draft.unsupported_claim_count == 0
    assert len(draft.tailored_resume_bullets) > 0
    assert "Nova AI Labs" in draft.cover_letter


@pytest.mark.parametrize(
    "claim",
    [
        "Used Python to improve performance by 93%.",
        "I look forward to discussing my application because I shipped Python tools.",
        "Promoted twice.",
    ],
)
def test_unverified_assertions_are_never_counted_as_grounded(candidate_profile, claim):
    result = ClaimVerifier(candidate_profile).verify_sentence(claim, "claim")
    assert result.status == ClaimStatus.UNSUPPORTED


def test_missing_education_and_unconfirmed_fact(sample_listing, candidate_profile):
    candidate_profile.education = []
    candidate_profile.skills = []
    candidate_profile.projects = []
    candidate_profile.confirmed_facts[0].confirmed_by_user = False
    candidate_profile.confirmed_facts = candidate_profile.confirmed_facts[:1]
    draft = generate_application_draft(sample_listing, candidate_profile)
    assert draft.is_fully_grounded
    assert not draft.tailored_resume_bullets
    assert "education" not in draft.cover_letter.casefold()


def test_malformed_llm_fields_fall_back(sample_listing, candidate_profile):
    draft = generate_application_draft_llm(
        sample_listing,
        candidate_profile,
        lambda _: {"bullets": "not a list", "cover_letter": ["not a string"]},
    )
    assert draft.is_fully_grounded
    assert draft.draft_id.startswith("draft_opp_")


def test_unsupported_cover_letter_is_replaced(sample_listing, candidate_profile):
    claim = "Used Python to improve performance by 93%."
    draft = generate_application_draft_llm(
        sample_listing,
        candidate_profile,
        lambda _: {"bullets": ["My skills include Python."], "cover_letter": claim},
    )
    assert draft.is_fully_grounded
    assert claim not in draft.cover_letter
    assert draft.tailored_resume_bullets == ["My skills include Python."]


def test_exact_project_description_has_traceable_evidence(candidate_profile):
    project = candidate_profile.projects[0]
    claim = ClaimVerifier(candidate_profile).verify_sentence(
        project.description, "description"
    )
    assert claim.status == ClaimStatus.SUPPORTED
    assert claim.supporting_fact_ids == ["proj_0_description"]


def test_retry_receives_claim_failure_and_stays_bounded(
    sample_listing, candidate_profile
):
    import json

    prompts = []

    def retrying_model(prompt):
        data = json.loads(prompt)
        prompts.append(data)
        if len(prompts) == 1:
            return {
                "bullets": ["I won 30 national awards."],
                "cover_letter": "I won 30 national awards.",
            }
        assert "verification_feedback" in data
        return {
            "bullets": [candidate_profile.projects[0].description],
            "cover_letter": data["cover_letter"],
        }

    draft = generate_application_draft_llm(
        sample_listing, candidate_profile, retrying_model
    )
    assert len(prompts) == 2 and draft.generation_metadata["model_attempts"] == 2
    assert draft.generation_metadata["backend"] == "model"
    assert draft.is_fully_grounded


@pytest.mark.parametrize(
    "project_title,employer",
    [
        ("Project with spaces   ", "  Example Employer  "),
        ("\tStudent Project\t", " Example, Inc.\t"),
    ],
)
def test_normalized_project_and_employer_remain_grounded(
    candidate_profile, sample_listing, project_title, employer
):
    candidate_profile.projects[0].title = project_title
    sample_listing.organization = employer
    draft = generate_application_draft(sample_listing, candidate_profile)
    assert draft.is_fully_grounded
    assert draft.unsupported_claim_count == 0
    assert draft.tailored_resume_bullets[0].startswith(project_title.strip() + ":")
