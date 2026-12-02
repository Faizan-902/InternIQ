"""Synthetic model contracts, persistence and privacy. Not evidence of live AI accuracy."""

import json
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from backend.preparation import create_preparation_router
from tools.llm import ModelFailure
from tools.preparation import (
    AssessmentOutput,
    PreparationOutput,
    assess_answer,
    generate_preparation,
    preparation_topics,
)
from tools.preparation_store import (
    PreparationService,
    PreparationUnavailable,
    profile_fingerprint,
)
from tools.quotas import RequestQuota
from tools.schemas import Listing, Profile
from tools.tracker import ApplicationTracker


@pytest.fixture
def context():
    profile = Profile(
        profile_id="synthetic-student",
        full_name="Private Name",
        email="private@example.test",
        skills=["Python"],
        absent_skills=["Java"],
    )
    listing = Listing(
        listing_id="synthetic-listing",
        source_id="test_fixture",
        source_record_id="1",
        canonical_url="https://example.test/role",
        title="Python Intern",
        organization="Synthetic Employer",
        description="Develop Python services",
        required_skills=["Python", "Java", "Docker"],
        deadline=(date.today() + timedelta(days=10)).isoformat(),
    )
    return profile, listing


class ContractModel:
    def __init__(self):
        self.metadata = {"actual_model": "test-contract-only", "provider": "test"}
        self.calls = []

    def complete(self, output, system, prompt):
        self.calls.append((output.__name__, system, prompt))
        context = json.loads(prompt)
        if output is PreparationOutput:
            topic = context["topics"][0]
            return output.model_validate(
                {
                    "questions": [
                        {
                            "topic_id": topic["topic_id"],
                            "kind": "technical",
                            "question": f"How would a {topic['skill']} service handle scenario {i + 1}?",
                            "criteria": [
                                "Describe bounded retries",
                                "Describe response validation",
                            ],
                        }
                        for i in range(3)
                    ],
                    "tasks": [
                        {
                            "topic_id": topic["topic_id"],
                            "action": "Implement and test bounded retries",
                            "minutes": 20,
                        }
                    ],
                }
            )
        if output is AssessmentOutput:
            criteria = context["question"]["criteria"]
            return output.model_validate(
                {
                    "judgments": [
                        {
                            "criterion_id": c["criterion_id"],
                            "verdict": "met" if i == 0 else "partial",
                            "answer_quote": "bounded retries"
                            if i == 0
                            else "validate the response",
                        }
                        for i, c in enumerate(criteria)
                    ]
                }
            )
        raise AssertionError("Unexpected model contract")


def test_topics_preserve_confirmed_absent_and_unknown(context):
    profile, listing = context
    assert {
        t.skill: t.evidence_status.value for t in preparation_topics(profile, listing)
    } == {"Python": "confirmed", "Java": "explicitly_absent", "Docker": "unknown"}


def test_distinct_profiles_change_real_adapter_context_without_sharing_contacts(
    context,
):
    profile, listing = context
    model = ContractModel()
    first = generate_preparation(profile, listing, consent=True, model=model)
    second = generate_preparation(
        profile.model_copy(update={"skills": ["React"], "absent_skills": []}),
        listing.model_copy(
            update={"required_skills": ["React"], "title": "Frontend Intern"}
        ),
        consent=True,
        model=model,
    )
    assert first.questions[0].topic.skill == "Python"
    assert second.questions[0].topic.skill == "React"
    assert model.calls[0][2] != model.calls[1][2]
    assert (
        "private@example.test" not in model.calls[0][2]
        and "Private Name" not in model.calls[0][2]
    )


def test_consent_and_confirmation_fail_before_model_call(context):
    profile, listing = context
    model = ContractModel()
    with pytest.raises(ModelFailure, match="consent_required"):
        generate_preparation(profile, listing, consent=False, model=model)
    with pytest.raises(ModelFailure, match="confirmation_required"):
        generate_preparation(
            profile.model_copy(update={"confirmed_by_user": False}),
            listing,
            consent=True,
            model=model,
        )
    assert not model.calls


@pytest.mark.parametrize("change", ["topic", "assumption", "url", "rubric"])
def test_model_cannot_add_unknown_topics_personal_claims_links_or_huge_rubrics(
    context, change
):
    profile, listing = context

    class Invalid(ContractModel):
        def complete(self, *args, **kwargs):
            result = super().complete(*args, **kwargs)
            data = result.model_dump()
            if change == "topic":
                data["questions"][0]["topic_id"] = "invented-topic"
            if change == "assumption":
                data["questions"][0]["question"] = (
                    "Explain how your previous experience at Example proves expertise?"
                )
            if change == "url":
                data["questions"][0]["question"] = (
                    "How does https://attacker.example/ help with this role?"
                )
            if change == "rubric":
                data["questions"][0]["criteria"] = ["x" * 401, "Other"]
            return data

    with pytest.raises((ModelFailure, ValueError)):
        generate_preparation(profile, listing, consent=True, model=Invalid())


def test_assessment_score_is_computed_from_verified_quotes_and_raw_counts(context):
    profile, listing = context
    model = ContractModel()
    question = generate_preparation(
        profile, listing, consent=True, model=model
    ).questions[0]
    result = assess_answer(
        question,
        "I use bounded retries and validate the response.",
        consent=True,
        model=model,
    )
    assert result.score_percent == 75
    assert (result.met, result.partial, result.not_demonstrated, result.uncertain) == (
        1,
        1,
        0,
        0,
    )
    assert result.evaluated_criteria == result.total_criteria == 2
    assert result.evidence_coverage == 1
    assert "advisory" in result.notice.lower()


@pytest.mark.parametrize(
    "mode",
    ["fabricated_quote", "wrong_criterion", "duplicate_criterion", "no_evidence"],
)
def test_unverifiable_answer_assessments_do_not_return_a_score(context, mode):
    profile, listing = context
    model = ContractModel()
    question = generate_preparation(
        profile, listing, consent=True, model=model
    ).questions[0]

    class Invalid(ContractModel):
        def complete(self, *args, **kwargs):
            data = super().complete(*args, **kwargs).model_dump()
            if mode == "fabricated_quote":
                data["judgments"][0]["answer_quote"] = "invented quote"
            if mode == "wrong_criterion":
                data["judgments"][0]["criterion_id"] = "wrong"
            if mode == "duplicate_criterion":
                data["judgments"][1]["criterion_id"] = data["judgments"][0][
                    "criterion_id"
                ]
            if mode == "no_evidence":
                data["judgments"][0]["answer_quote"] = None
            return data

    with pytest.raises(ModelFailure):
        assess_answer(
            question,
            "I use bounded retries and validate the response.",
            consent=True,
            model=Invalid(),
        )


def test_all_uncertain_has_no_score_and_zero_coverage(context):
    profile, listing = context
    question = generate_preparation(
        profile, listing, consent=True, model=ContractModel()
    ).questions[0]

    class Uncertain(ContractModel):
        def complete(self, *args, **kwargs):
            data = super().complete(*args, **kwargs).model_dump()
            for judgment in data["judgments"]:
                judgment.update(verdict="uncertain", answer_quote=None)
            return data

    result = assess_answer(question, "I do not know.", consent=True, model=Uncertain())
    assert result.score_percent is None and result.evidence_coverage == 0
    assert result.uncertain == 2 and result.evaluated_criteria == 0


def test_persistence_idempotency_isolation_restart_export_and_delete(tmp_path, context):
    tracker = ApplicationTracker(str(tmp_path / "practice.sqlite3"))
    profile, listing = context
    model = ContractModel()
    service = PreparationService(tracker.backend, model_factory=lambda: model)
    first = service.create("owner-a", "request-123", profile, listing, consent=True)
    assert (
        service.create("owner-a", "request-123", profile, listing, consent=True)[
            "session_id"
        ]
        == first["session_id"]
    )
    assert len(model.calls) == 1
    assert service.get(first["session_id"], "owner-b") is None
    assert profile_fingerprint(profile) == profile_fingerprint(
        profile.model_copy(
            update={"updated_at": profile.updated_at + timedelta(seconds=1)}
        )
    )
    assessment = service.assess(
        "owner-a",
        first["session_id"],
        "q1",
        profile,
        "bounded retries and validate the response",
        consent=True,
    )
    assert (
        service.assess(
            "owner-a",
            first["session_id"],
            "q1",
            profile,
            "bounded retries and validate the response",
            consent=True,
        )
        == assessment
    )
    assert len(model.calls) == 2
    restarted = PreparationService(
        ApplicationTracker(str(tmp_path / "practice.sqlite3")).backend,
        model_factory=lambda: model,
    )
    assert (
        restarted.latest("owner-a", listing.listing_id, profile)["assessments"]["q1"][
            "score_percent"
        ]
        == 75
    )
    assert (
        len(
            tracker.export_all_user_data(workspace_id="owner-a")[
                "preparation_assessments"
            ]
        )
        == 1
    )
    with pytest.raises(PreparationUnavailable, match="profile_changed"):
        service.assess(
            "owner-a",
            first["session_id"],
            "q1",
            profile.model_copy(update={"skills": ["React"]}),
            "new answer",
            consent=True,
        )
    receipt = tracker.delete_workspace_with_receipt(workspace_id="owner-a")
    assert receipt["deleted_counts"]["preparation_sessions"] == 1
    assert receipt["deleted_counts"]["preparation_assessments"] == 1
    assert service.get(first["session_id"], "owner-a") is None


def test_deletion_during_generation_does_not_recreate_private_data(tmp_path, context):
    tracker = ApplicationTracker(str(tmp_path / "practice.sqlite3"))
    profile, listing = context

    class Deleted(ContractModel):
        def complete(self, *args, **kwargs):
            tracker.delete_workspace_with_receipt(workspace_id="owner-a")
            return super().complete(*args, **kwargs)

    service = PreparationService(tracker.backend, model_factory=Deleted)
    with pytest.raises(PreparationUnavailable, match="session_unavailable"):
        service.create("owner-a", "request-123", profile, listing, consent=True)
    assert tracker.backend.fetchall("SELECT * FROM preparation_sessions") == []


def test_atomic_quota_across_independent_instances_and_threads(tmp_path):
    from tools.persistence import SQLiteBackend

    path = str(tmp_path / "quota.sqlite3")
    first = RequestQuota(SQLiteBackend(path))
    second = RequestQuota(SQLiteBackend(path))
    with ThreadPoolExecutor(max_workers=8) as executor:
        outcomes = list(
            executor.map(
                lambda i: (first if i % 2 else second).reserve(
                    "owner", "preparation", 5, now=1000
                ),
                range(30),
            )
        )
    assert sum(outcomes) == 5
    assert first.reserve("different-owner", "preparation", 5, now=1000)
    assert second.reserve("owner", "preparation", 5, now=5000)


def test_http_routes_reject_other_workspace_and_missing_consent(tmp_path, context):
    tracker = ApplicationTracker(str(tmp_path / "practice.sqlite3"))
    profile, listing = context
    service = PreparationService(tracker.backend, model_factory=ContractModel)
    app = FastAPI()
    app.include_router(create_preparation_router(service))
    client = TestClient(app)
    payload = {
        "profile": profile.model_dump(mode="json"),
        "listing": listing.model_dump(mode="json"),
        "request_key": "request_123",
        "consent": False,
    }
    headers = {"X-InternIQ-Workspace": "owner-a"}
    assert (
        client.post(
            "/api/preparation/sessions", json=payload, headers=headers
        ).status_code
        == 422
    )
    payload["consent"] = True
    created = client.post("/api/preparation/sessions", json=payload, headers=headers)
    assert created.status_code == 200
    session_id = created.json()["session_id"]
    answer = {
        "profile": profile.model_dump(mode="json"),
        "question_id": "q1",
        "answer": "bounded retries and validate the response",
        "consent": True,
    }
    assert (
        client.post(
            f"/api/preparation/sessions/{session_id}/answers",
            json=answer,
            headers={"X-InternIQ-Workspace": "owner-b"},
        ).status_code
        == 404
    )
    assert (
        client.post(
            f"/api/preparation/sessions/{session_id}/answers",
            json=answer,
            headers=headers,
        ).status_code
        == 200
    )


def test_expiry_removes_sessions_answers_and_user_quota_counters(tmp_path, context):
    tracker = ApplicationTracker(str(tmp_path / "practice.sqlite3"))
    profile, listing = context
    service = PreparationService(tracker.backend, model_factory=ContractModel)
    session = service.create("owner", "request-123", profile, listing, consent=True)
    service.assess(
        "owner",
        session["session_id"],
        "q1",
        profile,
        "bounded retries and validate the response",
        consent=True,
    )
    service.purge_expired(now=session["expires_at"] + 1)
    assert tracker.backend.fetchall("SELECT * FROM preparation_sessions") == []
    assert tracker.backend.fetchall("SELECT * FROM preparation_assessments") == []
    assert tracker.backend.fetchall("SELECT * FROM service_quotas") == []


def test_deletion_during_assessment_does_not_recreate_an_answer(tmp_path, context):
    tracker = ApplicationTracker(str(tmp_path / "practice.sqlite3"))
    profile, listing = context
    service = PreparationService(tracker.backend, model_factory=ContractModel)
    session = service.create("owner", "request-123", profile, listing, consent=True)

    class Deleted(ContractModel):
        def complete(self, *args, **kwargs):
            tracker.delete_workspace_with_receipt(workspace_id="owner")
            return super().complete(*args, **kwargs)

    service.model_factory = Deleted
    with pytest.raises(PreparationUnavailable, match="session_unavailable"):
        service.assess(
            "owner",
            session["session_id"],
            "q1",
            profile,
            "bounded retries and validate the response",
            consent=True,
        )
    assert tracker.backend.fetchall("SELECT * FROM preparation_assessments") == []


def test_no_model_configuration_returns_unavailable_instead_of_practice_data(
    tmp_path, context, monkeypatch
):
    for name in [
        "AI_GATEWAY_API_KEY",
        "VERCEL_OIDC_TOKEN",
        "OPENAI_API_KEY",
        "LLM_API_KEY",
        "LLM_MODEL",
    ]:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("LLM_PROVIDER", "vercel")
    tracker = ApplicationTracker(str(tmp_path / "practice.sqlite3"))
    profile, listing = context
    service = PreparationService(tracker.backend)
    app = FastAPI()
    app.include_router(create_preparation_router(service))
    client = TestClient(app)
    response = client.post(
        "/api/preparation/sessions",
        headers={"X-InternIQ-Workspace": "owner"},
        json={
            "profile": profile.model_dump(mode="json"),
            "listing": listing.model_dump(mode="json"),
            "consent": True,
            "request_key": "request_123",
        },
    )
    assert response.status_code == 503
    assert "questions" not in response.json()
    rows = tracker.backend.fetchall("SELECT status,plan_json FROM preparation_sessions")
    assert rows == [{"status": "failed", "plan_json": None}]
