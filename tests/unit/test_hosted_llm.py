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
        (400, "model_request_rejected"),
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


@pytest.mark.parametrize("endpoint", ["http://api.openai.com/v1", "https://user:pass@api.openai.com/v1", "https://api.openai.com/v1?key=private", "https://api.openai.com:invalid/v1"])
def test_provider_diagnostics_use_same_endpoint_validation_as_adapter(monkeypatch, endpoint):
    from tools.hosted_llm import hosted_provider_status

    monkeypatch.setenv("LLM_PROVIDER", "openai_compatible")
    monkeypatch.setenv("LLM_API_KEY", "synthetic-secret")
    monkeypatch.setenv("LLM_MODEL", "synthetic-model")
    monkeypatch.setenv("LLM_BASE_URL", endpoint)
    status = hosted_provider_status()
    assert status["ready"] is False
    assert status["access_verified"] is False
    assert "synthetic-secret" not in str(status)
    assert "private" not in str(status)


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


@pytest.mark.parametrize(
    "provider,env_var,expected_host",
    [
        ("gemini", "GEMINI_API_KEY", "generativelanguage.googleapis.com"),
        ("groq", "GROQ_API_KEY", "api.groq.com"),
        ("openrouter", "OPENROUTER_API_KEY", "openrouter.ai"),
        ("openai", "OPENAI_API_KEY", "api.openai.com"),
        ("vercel", "AI_GATEWAY_API_KEY", "ai-gateway.vercel.sh"),
    ],
)
def test_alternative_hosted_provider_presets_from_env(monkeypatch, provider, env_var, expected_host):
    from urllib.parse import urlparse

    from tools.hosted_llm import HostedModel, hosted_provider_status

    for key in (
        "AI_GATEWAY_API_KEY",
        "VERCEL_OIDC_TOKEN",
        "OPENAI_API_KEY",
        "GEMINI_API_KEY",
        "GOOGLE_API_KEY",
        "GROQ_API_KEY",
        "OPENROUTER_API_KEY",
        "LLM_API_KEY",
    ):
        monkeypatch.delenv(key, raising=False)

    monkeypatch.setenv("INTERNIQ_RUNTIME_MODE", "production")
    monkeypatch.setenv("LLM_PROVIDER", provider)
    monkeypatch.setenv("LLM_MODEL", "verified-model-v1")
    monkeypatch.setenv(env_var, "synthetic-test-secret")

    status = hosted_provider_status()
    assert status["ready"] is True
    assert status["provider"] == provider
    assert status["endpoint_host"] == expected_host

    configured = HostedModel.from_env()
    assert urlparse(configured.base_url).hostname == expected_host
    assert configured.provider == provider
    assert configured_draft_model().provider == provider


def test_unsupported_hosted_provider_fails_closed(monkeypatch):
    from tools.hosted_llm import HostedModel

    monkeypatch.setenv("LLM_PROVIDER", "unknown_cloud")
    monkeypatch.setenv("LLM_MODEL", "any")
    with pytest.raises(ModelFailure, match="unsupported_model_provider"):
        HostedModel.from_env()


def test_gemini_nested_extraction_keeps_server_limits_with_simpler_wire_schema():
    from pydantic import ValidationError

    from tools.hosted_llm import strict_schema
    from tools.resume_intelligence import ResumeExtraction

    original = strict_schema(ResumeExtraction)
    wire = strict_schema(ResumeExtraction, provider="gemini")
    assert original["properties"]["skills"]["maxItems"] == 80
    assert "maxItems" not in wire["properties"]["skills"]
    assert wire["additionalProperties"] is False
    assert wire["required"] == list(wire["properties"])
    assert wire["$defs"]["EvidenceValue"]["properties"]["value"]["anyOf"]
    # Removing provider grammar bounds must not relax acceptance on our server.
    with pytest.raises(ValidationError):
        ResumeExtraction.model_validate({
            "full_name": {"value": None, "quote": None},
            "email": {"value": None, "quote": None},
            "phone": {"value": None, "quote": None},
            "education": [], "projects": [], "experience": [],
            "skills": [{"value": "Python", "quote": "Python"}] * 81,
        })
    assert "maxItems" in strict_schema(ResumeExtraction)["properties"]["skills"]


def test_gemini_regenerates_invalid_structured_content_within_call_budget():
    calls = []
    def handler(request):
        calls.append(json.loads(request.content))
        if len(calls) == 1:
            return response({"unrecognized": "rejected model text"})
        return response({"bullets": ["I use Python."], "cover_letter": "Thank you."})

    adapter = model(HostedDraftModel, handler)
    adapter.provider = "gemini"
    assert adapter("confirmed facts")["bullets"] == ["I use Python."]
    assert len(calls) == 2 and adapter.metadata["output_tokens"] == 10
    assert "rejected model text" not in str(calls[1]["messages"])


def test_transient_provider_error_uses_configured_model_within_two_calls():
    calls = []

    def handler(request):
        calls.append(json.loads(request.content)["model"])
        if len(calls) == 1:
            return httpx.Response(503, json={"error": "transient"}, headers={"retry-after": "0"})
        result = response({"bullets": ["I use Python."], "cover_letter": "Thank you."})
        payload = result.json()
        payload["model"] = "alternate/model"
        return httpx.Response(200, json=payload)

    adapter = model(HostedDraftModel, handler)
    adapter.fallback_model = "alternate/model"
    assert adapter("confirmed facts")["bullets"] == ["I use Python."]
    assert calls == ["verified/model", "alternate/model"]
    assert adapter.metadata["fallback_reason"] == "transient_provider_status"

    assert adapter.metadata["actual_model"] == "alternate/model"
