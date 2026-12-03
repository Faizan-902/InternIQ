"""Synthetic public ATS transport, snapshot binding and approval-time checks."""

import socket
from datetime import date, timedelta

import httpx
import pytest

from tools.fetchers.greenhouse import explicit_application_deadline
from tools.schemas import Listing
from tools.source_freshness import check_source_freshness, resolve_ats_reference


@pytest.fixture
def source_snapshot():
    deadline = (date.today() + timedelta(days=10)).isoformat()
    url = "https://job-boards.greenhouse.io/synthetic/jobs/123"
    listing = Listing(listing_id="synthetic", source_id="greenhouse", source_record_id="123",
        canonical_url=url, title="Python Intern", organization="Synthetic", description="Build Python tools.",
        locations=["Remote"], deadline=deadline)
    payload = {"id": 123, "title": listing.title, "content": "<p>Build Python tools.</p>",
        "absolute_url": url, "location": {"name": "Remote"}, "application_deadline": deadline + "T23:59:00Z"}
    return listing, payload


def public_dns(host, port):
    return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", port))]


def lookup(listing, payload, *, status=200, expected_digest=None, headers=None):
    requests = []
    def handle(request):
        requests.append(request)
        assert request.method == "GET"
        assert request.url.host in {"boards-api.greenhouse.io", "api.lever.co", "api.eu.lever.co"}
        assert "authorization" not in request.headers and "cookie" not in request.headers
        return httpx.Response(status, json=payload, headers=headers)
    with httpx.Client(transport=httpx.MockTransport(handle)) as client:
        result = check_source_freshness(listing, client=client, resolve_fn=public_dns,
            sleep_fn=lambda _: None, expected_digest=expected_digest)
    return result, requests


def test_snapshot_matches_and_refetch_digest_is_stable(source_snapshot):
    listing, payload = source_snapshot
    before, requests = lookup(listing, payload)
    assert before.status == "matched" and len(before.digest) == 64
    after, _ = lookup(listing, dict(reversed(list(payload.items()))), expected_digest=before.digest)
    assert after.status == "matched" and after.digest == before.digest
    assert after.employer_identity_verified is False
    assert len(requests) == 1


def test_custom_greenhouse_url_is_bound_to_explicit_board_and_record(source_snapshot):
    listing, payload = source_snapshot
    custom = "https://careers.example.com/internships/python?gh_jid=123"
    listing = listing.model_copy(update={"canonical_url": custom, "source_target": "synthetic"})
    payload["absolute_url"] = custom
    result, requests = lookup(listing, payload)
    assert result.status == "matched" and result.employer_identity_verified is False
    assert str(requests[0].url) == "https://boards-api.greenhouse.io/v1/boards/synthetic/jobs/123"
    assert lookup(listing, {**payload, "absolute_url": custom + "4"}, expected_digest=result.digest)[0].status == "changed"
    assert check_source_freshness(listing.model_copy(update={"source_target": None})).status == "unknown"


def test_conflicting_board_context_is_rejected_before_egress(source_snapshot, monkeypatch):
    listing, _ = source_snapshot
    monkeypatch.setattr("tools.source_freshness.safe_stream_get_typed", lambda *a, **k: pytest.fail("Conflicting board egress"))
    assert check_source_freshness(listing.model_copy(update={"source_target": "other"})).status == "unknown"


@pytest.mark.parametrize("field,value", [("title", "Senior Engineer"), ("content", "Build Python tools. Must pay an application fee."),
    ("location", {"name": "On-site"}), ("application_deadline", "2001-01-01T00:00:00Z")])
def test_changed_requirements_do_not_match_a_prepared_packet(source_snapshot, field, value):
    listing, payload = source_snapshot
    result, _ = lookup(listing, {**payload, field: value})
    assert result.status == "changed"


def test_full_source_payload_change_invalidates_approval_even_if_main_text_is_unchanged(source_snapshot):
    listing, payload = source_snapshot
    baseline, _ = lookup(listing, payload)
    result, _ = lookup(listing, {**payload, "questions": [{"label": "New mandatory requirement"}]}, expected_digest=baseline.digest)
    assert result.status == "changed"


@pytest.mark.parametrize("status,attempts", [(404, 1), (403, 1), (429, 2), (503, 2)])
def test_failures_remain_unknown_and_retries_are_bounded(source_snapshot, status, attempts):
    listing, payload = source_snapshot
    result, requests = lookup(listing, payload, status=status)
    assert result.status == "unknown" and len(requests) == attempts
    assert result.digest is None


@pytest.mark.parametrize("change", [{"id": 124}, {"id": True}, {"content": ""}, {"absolute_url": "http://example.com/job"},
    {"absolute_url": "https://job-boards.greenhouse.io/other/jobs/123"}, {"application_deadline": "2026-02-30"}])
def test_missing_or_malformed_evidence_never_matches(source_snapshot, change):
    listing, payload = source_snapshot
    result, _ = lookup(listing, {**payload, **change})
    assert result.status in {"unknown", "changed"}


def test_private_dns_and_redirects_cannot_reach_an_unapproved_destination(source_snapshot):
    listing, payload = source_snapshot
    def no_request(_):
        pytest.fail("Private destination was contacted")
    private = lambda host, port: [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("127.0.0.1", port))]
    with httpx.Client(transport=httpx.MockTransport(no_request)) as client:
        result = check_source_freshness(listing, client=client, resolve_fn=private)
    assert result.status == "unknown"
    result, requests = lookup(listing, payload, status=302, headers={"location": "http://169.254.169.254/latest/meta-data"})
    assert result.status == "unknown" and len(requests) == 1


def test_target_authorization_is_checked_before_network(source_snapshot, monkeypatch):
    listing, _ = source_snapshot
    monkeypatch.setenv("INTERNIQ_STRICT_SOURCE_TARGETS", "1")
    monkeypatch.setenv("INTERNIQ_GREENHOUSE_BOARDS", "another")
    monkeypatch.setattr("tools.source_freshness.safe_stream_get_typed", lambda *a, **k: pytest.fail("Unauthorized egress"))
    assert check_source_freshness(listing).status == "unknown"


def test_manual_inputs_are_explicitly_unverified_and_live_aggregators_cannot_bypass(source_snapshot):
    listing, _ = source_snapshot
    for source, expected in [("csv", "manual_unverified"), ("url", "manual_unverified"), ("adzuna", "unknown"), ("remotive", "unknown")]:
        result = check_source_freshness(listing.model_copy(update={"canonical_url": "https://example.com/job", "source_id": source}))
        assert result.status == expected


def test_lever_snapshot_is_region_and_record_bound():
    record = "01234567-89ab-cdef-0123-456789abcdef"
    url = f"https://jobs.eu.lever.co/synthetic/{record}"
    listing = Listing(listing_id="lever", source_id="lever", source_record_id=record, canonical_url=url,
        title="Data Intern", organization="Synthetic", description="SQL tools", locations=["Remote"])
    payload = {"id": record, "text": listing.title, "descriptionPlain": listing.description,
        "hostedUrl": url, "categories": {"location": "Remote"}}
    result, requests = lookup(listing, payload)
    assert result.status == "matched" and requests[0].url.host == "api.eu.lever.co"
    assert lookup(listing, {**payload, "hostedUrl": url.replace("jobs.eu.lever.co", "jobs.lever.co")})[0].status == "unknown"


@pytest.mark.parametrize("value", ["http://jobs.lever.co/x/x", "https://127.0.0.1/job", "https://jobs.lever.co/x/" + "-" * 36,
    "https://job-boards.greenhouse.io/x/jobs/1/extra", "https://user:pass@job-boards.greenhouse.io/x/jobs/1"])
def test_unsupported_references_do_not_map_to_an_api(value):
    assert resolve_ats_reference(value) is None


@pytest.mark.parametrize("value,expected", [(None, None), ("2027-01-31T23:59:59Z", "2027-01-31"),
    ("2026-02-30", None), ("20270101", None), ("2027-01-01garbage", None), ("2027-01-01Tgarbage", None)])
def test_only_explicit_iso_deadlines_are_read(value, expected):
    assert explicit_application_deadline(value) == expected


def test_custom_greenhouse_domain_two_way_verification(source_snapshot, monkeypatch):
    listing, payload = source_snapshot
    custom_url = "https://careers.synthetic.io/openings?gh_jid=123"
    listing = listing.model_copy(update={"listing_id": "gh_synthetic_123", "canonical_url": custom_url})
    payload = {**payload, "absolute_url": custom_url}
    monkeypatch.setenv("INTERNIQ_GREENHOUSE_CUSTOM_DOMAINS", "careers.synthetic.io=synthetic")

    def handle(request):
        if request.url.host == "boards-api.greenhouse.io":
            return httpx.Response(200, json=payload)
        if request.url.host == "careers.synthetic.io":
            return httpx.Response(200, text='<script src="https://boards.greenhouse.io/embed/job_app?for=synthetic&amp;token=123"></script><div data-gh_jid="123">gh_jid=123</div>')
        pytest.fail(f"Unexpected host {request.url.host}")

    with httpx.Client(transport=httpx.MockTransport(handle)) as client:
        result = check_source_freshness(listing, client=client, resolve_fn=public_dns, sleep_fn=lambda _: None)
    assert result.status == "matched"
    assert result.employer_identity_verified is False
    assert result.domain_binding_verified is True
    assert result.resolved_canonical_url == custom_url
    assert any("Corroborated public posting backlink" in item for item in result.domain_verification_evidence)


def test_custom_greenhouse_domain_mismatch_is_rejected(source_snapshot, monkeypatch):
    listing, payload = source_snapshot
    custom_url = "https://careers.synthetic.io/openings?gh_jid=123"
    listing = listing.model_copy(update={"listing_id": "gh_synthetic_123", "canonical_url": custom_url})
    payload = {**payload, "absolute_url": custom_url}
    monkeypatch.setenv("INTERNIQ_GREENHOUSE_CUSTOM_DOMAINS", "careers.synthetic.io=synthetic")

    def handle(request):
        if request.url.host == "boards-api.greenhouse.io":
            return httpx.Response(200, json=payload)
        return httpx.Response(200, text="<html><body>Unrelated company career page</body></html>")

    with httpx.Client(transport=httpx.MockTransport(handle)) as client:
        result = check_source_freshness(listing, client=client, resolve_fn=public_dns, sleep_fn=lambda _: None)
    assert result.status == "changed"
    assert result.employer_identity_verified is False


@pytest.mark.parametrize("html", [
    'gh_jid=123', '<a href="https://evilgreenhouse.io/synthetic/jobs/123">Apply</a>',
    '<a href="https://boards.greenhouse.io/other/jobs/123">Apply</a>',
    '<a href="https://boards.greenhouse.io/synthetic/jobs/1234">Apply</a>',
    '<script>const src="https://boards.greenhouse.io/synthetic/jobs/123";</script>',
])
def test_bare_ids_and_lookalike_backlinks_do_not_verify_domain(html, monkeypatch):
    from types import SimpleNamespace

    from tools.source_freshness import verify_custom_greenhouse_domain
    monkeypatch.setattr("tools.source_freshness.safe_stream_get_typed", lambda *a, **k:
        SimpleNamespace(status_code=200, final_url="https://careers.example.com/job", text=html, bound_ip="93.184.216.34"))
    assert verify_custom_greenhouse_domain("https://careers.example.com/job", "synthetic", "123")[0] is False


def test_default_runtime_uses_authorized_aggregator_resolution_without_injected_client(source_snapshot, monkeypatch):
    from types import SimpleNamespace

    listing, _ = source_snapshot
    monkeypatch.setenv("JOB_SEARCH_PROVIDER", "adzuna")
    monkeypatch.setenv("ADZUNA_APP_ID", "synthetic")
    monkeypatch.setenv("ADZUNA_APP_KEY", "synthetic")
    calls = []
    def resolve(url, **kwargs):
        calls.append((url, kwargs))
        return SimpleNamespace(resolved_url=None, reason="Synthetic no destination")
    monkeypatch.setattr("tools.source_freshness.resolve_aggregator_to_original_url", resolve)
    result = check_source_freshness(listing.model_copy(update={"source_id": "adzuna", "canonical_url": "https://www.adzuna.in/land/ad/123"}))
    assert len(calls) == 1 and calls[0][1]["client"] is None
    assert result.status == "unknown"
    monkeypatch.delenv("ADZUNA_APP_KEY")
    calls.clear()
    assert check_source_freshness(listing.model_copy(update={"source_id": "adzuna", "canonical_url": "https://www.adzuna.in/land/ad/123"})).status == "unknown"
    assert not calls


def test_authorized_aggregator_id_is_not_confused_with_original_ats_id(source_snapshot, monkeypatch):
    listing, payload = source_snapshot
    monkeypatch.setenv("JOB_SEARCH_PROVIDER", "adzuna")
    monkeypatch.setenv("ADZUNA_APP_ID", "synthetic")
    monkeypatch.setenv("ADZUNA_APP_KEY", "synthetic")
    from types import SimpleNamespace
    monkeypatch.setattr("tools.source_freshness.resolve_aggregator_to_original_url", lambda *a, **k:
        SimpleNamespace(resolved_url=listing.canonical_url, reason="Synthetic authorized redirect"))
    aggregate = listing.model_copy(update={"source_id": "adzuna", "source_record_id": "aggregate-456", "canonical_url": "https://www.adzuna.in/land/ad/456"})
    result, _ = lookup(aggregate, payload)
    assert result.status == "matched" and result.record_id == "123"
    assert result.resolved_canonical_url == listing.canonical_url


def test_aggregator_redirect_resolves_safely_and_blocks_private_hops():
    from tools.fetchers.application_url import resolve_aggregator_to_original_url

    def handle(request):
        if request.url.host == "www.adzuna.in":
            return httpx.Response(302, headers={"location": "https://job-boards.greenhouse.io/synthetic/jobs/123?utm_source=adzuna"})
        if request.url.host == "job-boards.greenhouse.io":
            return httpx.Response(200, text="<html>Posting</html>")
        pytest.fail(f"Unexpected host {request.url.host}")

    with httpx.Client(transport=httpx.MockTransport(handle)) as client:
        res = resolve_aggregator_to_original_url(
            "https://www.adzuna.in/land/ad/123?utm_campaign=spring",
            client=client,
            resolve_fn=public_dns,
        )
    assert res.is_aggregator is True
    assert res.verified_original is True
    assert res.resolved_url == "https://job-boards.greenhouse.io/synthetic/jobs/123"

    def ssrf_handle(request):
        return httpx.Response(302, headers={"location": "https://127.0.0.1/internal"})

    with httpx.Client(transport=httpx.MockTransport(ssrf_handle)) as client:
        blocked = resolve_aggregator_to_original_url(
            "https://www.adzuna.in/land/ad/999",
            client=client,
            resolve_fn=public_dns,
        )
    assert blocked.verified_original is False
    assert blocked.resolved_url is None
