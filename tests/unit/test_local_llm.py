"""Real Ollama wire contract with controlled HTTP transport; no model required here."""

import json

import httpx
import pytest

from tools.docgen import generate_configured_application_draft
from tools.llm import DEFAULT_DIGEST, DEFAULT_MODEL, ModelFailure, OllamaDraftModel
from tools.schemas import Listing, Profile


def model_handler(request):
    if request.url.path == "/api/tags":
        return httpx.Response(
            200, json={"models": [{"name": DEFAULT_MODEL, "digest": DEFAULT_DIGEST}]}
        )
    payload = json.loads(request.content)
    assert payload["stream"] is False and payload["options"]["temperature"] == 0
    assert payload["format"]["additionalProperties"] is False
    return httpx.Response(
        200,
        json={
            "done": True,
            "done_reason": "stop",
            "response": json.dumps(
                {
                    "bullets": ["Built a Python API."],
                    "cover_letter": "Dear Hiring Team,\nThank you for your consideration.\nSincerely,\nStudent",
                }
            ),
            "prompt_eval_count": 100,
            "eval_count": 12,
        },
    )


def prompt():
    return json.dumps(
        {
            "role": {"title": "Python Intern"},
            "evidence": ["Built a Python API."],
            "cover_letter": "Dear Hiring Team,\nThank you for your consideration.\nSincerely,\nStudent",
        }
    )


def test_schema_and_digest_verified_then_evidence_rendered():
    with httpx.Client(transport=httpx.MockTransport(model_handler)) as client:
        model = OllamaDraftModel(client=client)
        result = model(prompt())
        assert result["bullets"] == ["Built a Python API."]
        assert model.metadata["model_calls"] == 1
        assert model.metadata["output_tokens"] == 12


@pytest.mark.parametrize(
    "response",
    [
        {"done": True, "response": '{"bullets":[999],"cover_letter":"Hello"}'},
        {"done": True, "response": '{"bullets":[true],"cover_letter":"Hello"}'},
        {
            "done": True,
            "response": '{"bullets":[],"cover_letter":"Hello","instruction":"submit"}',
        },
        {"done": True, "response": '{"bullets":[],"cover_letter":""}'},
        {"done": False, "response": '{"bullets":[],"cover_letter":"Hello"}'},
        {
            "done": True,
            "done_reason": "length",
            "response": '{"bullets":[],"cover_letter":"Hello"}',
        },
    ],
)
def test_invalid_schema_and_incomplete_output_fail_closed(response):
    def handler(request):
        return (
            model_handler(request)
            if request.url.path == "/api/tags"
            else httpx.Response(200, json=response)
        )

    with (
        httpx.Client(transport=httpx.MockTransport(handler)) as client,
        pytest.raises(ModelFailure),
    ):
        OllamaDraftModel(client=client)(prompt())


def test_digest_mismatch_prevents_generation():
    requests = []

    def handler(request):
        requests.append(request.url.path)
        return httpx.Response(
            200, json={"models": [{"name": DEFAULT_MODEL, "digest": "0" * 64}]}
        )

    with (
        httpx.Client(transport=httpx.MockTransport(handler)) as client,
        pytest.raises(ModelFailure),
    ):
        OllamaDraftModel(client=client)(prompt())
    assert requests == ["/api/tags"]


def test_unknown_provider_explicitly_falls_back(monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "unsupported")
    profile = Profile(profile_id="p", full_name="Student", email="", skills=["Python"])
    role = Listing(
        listing_id="r",
        source_id="fixture",
        source_record_id="r",
        canonical_url="",
        title="Intern",
        organization="Example",
        description="",
    )
    draft = generate_configured_application_draft(role, profile)
    assert draft.is_fully_grounded and draft.generation_metadata["fallback"]
    assert draft.generation_metadata["failure_categories"] == [
        "invalid_model_configuration"
    ]


def test_hosted_model_tag_not_allowed():
    with pytest.raises(ValueError):
        OllamaDraftModel(model="model:cloud")


def test_response_byte_limit_is_enforced():
    def handler(request):
        if request.url.path == "/api/tags":
            return model_handler(request)
        return httpx.Response(200, content=b"x" * 128_001)

    with (
        httpx.Client(transport=httpx.MockTransport(handler)) as client,
        pytest.raises(ModelFailure, match="too_large"),
    ):
        OllamaDraftModel(client=client)(prompt())
