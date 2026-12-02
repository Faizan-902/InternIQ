"""Contract tests use synthetic API payloads, never evidence of live source success."""

import httpx
import pytest

from tools.fetchers.job_search import QueryCache, SearchQuery, search_opportunities
from tools.fetchers.sources import get_source_register


@pytest.fixture
def configured(monkeypatch):
    monkeypatch.setenv("ADZUNA_APP_ID", "synthetic-id")
    monkeypatch.setenv("ADZUNA_APP_KEY", "synthetic-secret")
    cache = QueryCache(":memory:")
    yield cache
    cache.close()


def source_response(title="Python Intern", **overrides):
    return {
        "id": "123",
        "title": title,
        "description": "<p>Python role</p>",
        "company": {"display_name": "Synthetic Employer"},
        "redirect_url": "https://www.adzuna.in/details/123",
        **overrides,
    }


def test_distinct_agent_queries_reach_actual_request_parameters(configured):
    seen = []

    def handler(request):
        seen.append(dict(request.url.params))
        assert request.url.host == "api.adzuna.com"
        assert request.url.path == "/v1/api/jobs/in/search/1"
        return httpx.Response(200, json={"results": [source_response()]})

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        for query in ["Python AI internship", "React frontend internship"]:
            result = search_opportunities(
                SearchQuery(query=query, location="Bengaluru"),
                client=client,
                cache=configured,
            )
            assert result.status == "ok"
            assert (
                result.listings[0].canonical_url == "https://www.adzuna.in/details/123"
            )
            assert result.listings[0].deadline is None
            assert result.listings[0].description == "Python role"
        assert seen[0]["what"] != seen[1]["what"]
        assert seen[0]["where"] == "Bengaluru"
        cached = search_opportunities(
            SearchQuery(query="Python AI internship", location="Bengaluru"),
            client=client,
            cache=configured,
        )
        assert cached.cached and len(seen) == 2


def test_no_relabelling_or_invented_company_or_application_url(configured):
    records = [
        source_response(title="Senior Engineer"),
        source_response(redirect_url=None),
        source_response(company={}),
        source_response(id=""),
        source_response(),
    ]
    with httpx.Client(
        transport=httpx.MockTransport(
            lambda r: httpx.Response(200, json={"results": records})
        )
    ) as client:
        result = search_opportunities(
            SearchQuery(query="Python internship"), client=client, cache=configured
        )
    assert len(result.listings) == 1
    assert result.listings[0].source_id == "adzuna"


@pytest.mark.parametrize(
    "response",
    [
        httpx.Response(302, headers={"location": "http://127.0.0.1"}),
        httpx.Response(503),
        httpx.Response(200, content="invalid-json"),
        httpx.Response(200, json={"results": {}}),
        httpx.Response(200, json={"results": [None]}),
    ],
)
def test_source_failures_return_no_fabricated_results(configured, response):
    with httpx.Client(transport=httpx.MockTransport(lambda r: response)) as client:
        result = search_opportunities(
            SearchQuery(query="Python internship"), client=client, cache=configured
        )
    assert result.status == "error"
    assert result.listings == []
    assert "synthetic-secret" not in result.model_dump_json()


def test_daily_quota_and_rate_limit_are_explicit(configured, monkeypatch):
    monkeypatch.setenv("ADZUNA_DAILY_REQUEST_LIMIT", "1")
    with httpx.Client(
        transport=httpx.MockTransport(lambda r: httpx.Response(429))
    ) as client:
        first = search_opportunities(
            SearchQuery(query="AI internship"), client=client, cache=configured
        )
        second = search_opportunities(
            SearchQuery(query="React internship"), client=client, cache=configured
        )
    assert first.status == second.status == "rate_limited"
    assert "Daily" in second.reason


def test_missing_credentials_and_unacknowledged_remotive_never_call_network(
    monkeypatch,
):
    monkeypatch.delenv("ADZUNA_APP_ID", raising=False)
    monkeypatch.delenv("ADZUNA_APP_KEY", raising=False)
    monkeypatch.delenv("REMOTIVE_TERMS_ACKNOWLEDGED", raising=False)

    def forbidden(r):
        pytest.fail("Unconfigured source must not be called")

    with httpx.Client(transport=httpx.MockTransport(forbidden)) as client:
        for provider in ["adzuna", "remotive"]:
            assert (
                search_opportunities(
                    SearchQuery(query="AI internship", provider=provider), client=client
                ).status
                == "not_configured"
            )
    assert get_source_register()["job_search"].status == "pending_configuration"


@pytest.mark.parametrize(
    "query", ["https://internal.test", "student@example.com", "test\nrole"]
)
def test_private_or_instruction_url_queries_rejected(query):
    with pytest.raises(ValueError):
        SearchQuery(query=query)


def test_cache_omits_query_strings_and_enforces_minimum_interval(configured):
    from tools.fetchers.job_search import SearchResult

    result = SearchResult(
        provider="remotive",
        query="Python internship",
        status="empty",
        attribution="Remotive",
        freshness_notice="24-hour delay",
    )
    configured.store("synthetic-query-hash", result)
    stored = configured.db.execute("SELECT payload FROM responses").fetchone()[0]
    assert "Python internship" not in stored
    assert configured.reserve("remotive", 4, 31)
    assert not configured.reserve("remotive", 4, 31)


def test_full_listing_source_evidence_survives_owned_sqlite_reload(tmp_path):
    from tools.schemas import Listing
    from tools.tracker import ApplicationTracker

    tracker = ApplicationTracker(str(tmp_path / "listings.sqlite3"))
    listing = Listing(
        listing_id="source-id",
        source_id="adzuna",
        source_record_id="123",
        canonical_url="https://example.test/source",
        title="Synthetic Intern",
        organization="Synthetic",
        description="Python",
        source_evidence=["Adzuna", "Original employer URL unverified"],
        min_gpa_scale=None,
        posting_date="2026-12-02",
    )
    tracker.save_opportunity(listing, workspace_id="owner-a")
    restored = tracker.get_opportunity("source-id", workspace_id="owner-a")
    assert restored.model_dump() == listing.model_dump()
    assert tracker.get_opportunity("source-id", workspace_id="owner-b") is None


def test_null_fields_are_not_stringified_into_invented_values(configured):
    records = [
        source_response(title=None, job_type="internship"),
        source_response(id=None),
        source_response(company={"display_name": None}),
    ]
    with httpx.Client(
        transport=httpx.MockTransport(
            lambda r: httpx.Response(200, json={"results": records})
        )
    ) as client:
        result = search_opportunities(
            SearchQuery(query="Python internship"), client=client, cache=configured
        )
    assert result.status == "empty"
    assert result.listings == []


def test_query_cache_shares_responses_and_quotas_across_instances(tmp_path):
    from tools.fetchers.job_search import SearchResult
    from tools.persistence import SQLiteBackend

    shared_db = str(tmp_path / "shared_cache.sqlite3")
    instance_a = QueryCache(backend=SQLiteBackend(shared_db))
    instance_b = QueryCache(backend=SQLiteBackend(shared_db))
    try:
        res = SearchResult(
            provider="adzuna",
            query="Python intern",
            status="ok",
            listings=[],
            attribution="Adzuna",
            freshness_notice="Check employer.",
        )
        assert instance_a.reserve("adzuna", 1, 0) is True
        # Second instance sharing DB observes exhausted daily quota immediately
        assert instance_b.reserve("adzuna", 1, 0) is False
        instance_a.store("shared-k1", res)
        loaded = instance_b.load("shared-k1")
        assert loaded is not None and loaded.status == "ok" and loaded.query == ""
    finally:
        instance_a.close()
        instance_b.close()


def test_search_opportunities_resolves_original_url_when_enabled(configured, monkeypatch):
    from tools.fetchers.application_url import UrlResolutionResult

    monkeypatch.setattr(
        "tools.fetchers.job_search.resolve_aggregator_to_original_url",
        lambda url, *, client=None: UrlResolutionResult(
            source_url=url,
            resolved_url="https://job-boards.greenhouse.io/synthetic/jobs/123",
            is_aggregator=True,
            verified_original=True,
            reason="Resolved aggregator link safely to non-aggregator host 'job-boards.greenhouse.io'.",
        ),
    )
    with httpx.Client(
        transport=httpx.MockTransport(
            lambda r: httpx.Response(200, json={"results": [source_response()]})
        )
    ) as client:
        result = search_opportunities(
            SearchQuery(query="Python internship"),
            client=client,
            cache=configured,
            resolve_original_urls=True,
        )
    assert result.status == "ok"
    assert result.listings[0].canonical_url == "https://job-boards.greenhouse.io/synthetic/jobs/123"
    assert any("job-boards.greenhouse.io" in ev for ev in result.listings[0].source_evidence)
