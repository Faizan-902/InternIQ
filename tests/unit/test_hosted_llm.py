import json

import httpx
import pytest

from tools.docgen import generate_configured_application_draft
from tools.hosted_llm import HostedDraftModel, HostedPlannerModel
from tools.llm import ModelFailure, configured_draft_model
from tools.schemas import Listing, Profile


def model(cls, handler):
    return cls(
        model="verified/model",
        base_url="https://ai-gateway.vercel.sh/v1",
        api_key="test-not-a-real-key",
        client=httpx.Client(transport=httpx.MockTransport(handler)),
    )


def response(content=None, *, calls=None, finish="stop"):
    return httpx.Response(
        200,
        json={
            "model": "verified/model",
            "choices": [
                {
                    "finish_reason": finish,
                    "message": {
                        "content": json.dumps(content) if content is not None else None,
                        **({"tool_calls": calls} if calls else {}),
                    },
                }
            ],
            "usage": {"prompt_tokens": 9, "completion_tokens": 5},
        },
    )


def test_structured_hosted_draft_and_usage():
    def handler(request):
        body = json.loads(request.content)
        assert body["response_format"]["json_schema"]["strict"] is True
        assert (
            body["response_format"]["json_schema"]["schema"]["additionalProperties"]
            is False
        )
        return response(
            {
                "bullets": ["My skills include Python."],
                "cover_letter": "Thank you for your consideration.",
            }
        )

    adapter = model(HostedDraftModel, handler)
    assert adapter("confirmed evidence")["bullets"] == ["My skills include Python."]
    assert adapter.metadata["input_tokens"] == 9
    assert adapter.metadata["actual_model"] == "verified/model"
    assert "test-not-a-real-key" not in repr(adapter)


def test_only_authorized_planner_function_call_is_accepted():
    def handler(request):
        body = json.loads(request.content)
        assert body["tool_choice"]["function"]["name"] == "search_opportunities"
        return response(
            calls=[
                {
                    "type": "function",
                    "function": {
                        "name": "search_opportunities",
                        "arguments": json.dumps(
                            {
                                "target_sources": ["greenhouse"],
                                "queries": ["Python internship India"],
                                "rationale": "Matches explicit goal",
                            }
                        ),
                    },
                }
            ],
            finish="tool_calls",
        )

    adapter = model(HostedPlannerModel, handler)
    assert adapter("goal")["queries"] == ["Python internship India"]
    assert adapter.metadata["tool_calls"] == 1


@pytest.mark.parametrize(
    "status,category",
    [
        (401, "model_authentication_failed"),
        (403, "model_access_or_customer_verification_required"),
        (429, "model_rate_limited"),
        (500, "model_provider_unavailable"),
    ],
)
def test_provider_failure_is_sanitized_and_bounded(status, category):
    calls = []

    def handler(request):
        calls.append(1)
        return httpx.Response(
            status,
            json={"error": "private résumé and key must not leak"},
            headers={"retry-after": "0"},
        )

    with pytest.raises(ModelFailure, match=category) as caught:
        model(HostedDraftModel, handler)("private candidate text")
    assert "private" not in str(caught.value)
    assert len(calls) <= 2


@pytest.mark.parametrize(
    "handler",
    [
        lambda request: response({"wrong": "schema"}),
        lambda request: response({}, finish="length"),
        lambda request: httpx.Response(
            302, headers={"location": "https://attacker.example/"}
        ),
    ],
)
def test_malformed_truncated_and_redirected_model_outputs_fail(handler):
    with pytest.raises(ModelFailure):
        model(HostedDraftModel, handler)("data")


def test_production_cannot_select_deterministic_execution(monkeypatch):
    monkeypatch.setenv("INTERNIQ_RUNTIME_MODE", "production")
    monkeypatch.setenv("LLM_PROVIDER", "deterministic")
    with pytest.raises(ModelFailure, match="deterministic_production_mode_forbidden"):
        configured_draft_model()
    listing = Listing(
        listing_id="role",
        source_id="test",
        source_record_id="1",
        canonical_url="https://example.com/job",
        title="Intern",
        organization="Test",
        description="Test",
    )
    profile = Profile(profile_id="student", full_name="Synthetic Student", email="")
    with pytest.raises(ModelFailure):
        generate_configured_application_draft(listing, profile)


def test_production_requires_real_credentials(monkeypatch):
    monkeypatch.setenv("INTERNIQ_RUNTIME_MODE", "production")
    monkeypatch.setenv("LLM_PROVIDER", "vercel")
    for key in ["AI_GATEWAY_API_KEY", "VERCEL_OIDC_TOKEN", "LLM_MODEL"]:
        monkeypatch.delenv(key, raising=False)
    with pytest.raises(ModelFailure, match="hosted_model_credentials_or_model_missing"):
        configured_draft_model()


@pytest.mark.parametrize("missing", ["model", "usage"])
def test_hosted_identity_and_usage_are_not_invented_when_absent(missing):
    def handler(request):
        result = response(
            {
                "bullets": ["My skills include Python."],
                "cover_letter": "Thank you for your consideration.",
            }
        )
        payload = result.json()
        payload.pop(missing)
        return httpx.Response(200, json=payload)

    with pytest.raises(ModelFailure, match="model_identity_or_usage_unavailable"):
        model(HostedDraftModel, handler)("confirmed evidence")
