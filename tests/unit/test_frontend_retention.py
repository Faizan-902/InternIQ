"""Worker callback contract tests, not hosted scheduler execution evidence."""

import httpx
import pytest

from tools.frontend_retention import trigger_frontend_retention


@pytest.fixture(autouse=True)
def callback_configuration(monkeypatch):
    monkeypatch.setenv("INTERNIQ_FRONTEND_ORIGIN", "https://app.example.test")
    monkeypatch.setenv("INTERNIQ_ALLOWED_ORIGINS", "https://app.example.test")
    monkeypatch.setenv("CRON_SECRET", "synthetic-retention-key-12345678901234567890")


def test_callback_uses_exact_owned_route_and_reports_deferred_work():
    def handler(request):
        assert request.url == "https://app.example.test/api/internal/retention"
        assert request.headers["authorization"].startswith("Bearer synthetic-")
        return httpx.Response(
            503, json={"scanned": 2, "deleted": 1, "failed": 1, "deferred": 0}
        )

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        assert trigger_frontend_retention(client=client) == {
            "configured": True,
            "complete": False,
            "scanned": 2,
            "deleted": 1,
            "failed": 1,
            "deferred": 0,
        }


def test_callback_never_follows_redirect_with_secret():
    calls = []

    def handler(request):
        calls.append(str(request.url))
        return httpx.Response(
            302, headers={"location": "https://other.example.test/collect"}
        )

    with (
        httpx.Client(
            transport=httpx.MockTransport(handler), follow_redirects=True
        ) as client,
        pytest.raises(ValueError, match="unavailable"),
    ):
        trigger_frontend_retention(client=client)
    assert len(calls) == 1


def test_callback_requires_existing_origin_allowlist_and_strong_secret(monkeypatch):
    monkeypatch.setenv("INTERNIQ_ALLOWED_ORIGINS", "https://other.example.test")
    with pytest.raises(ValueError, match="securely"):
        trigger_frontend_retention()
    monkeypatch.delenv("INTERNIQ_FRONTEND_ORIGIN")
    monkeypatch.delenv("CRON_SECRET")
    assert trigger_frontend_retention() == {"configured": False}


def test_callback_rejects_oversized_body():
    with (
        httpx.Client(
            transport=httpx.MockTransport(
                lambda request: httpx.Response(200, content=b"x" * 4097)
            )
        ) as client,
        pytest.raises(ValueError, match="limit"),
    ):
        trigger_frontend_retention(client=client)
