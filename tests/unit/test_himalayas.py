import time
from types import SimpleNamespace

from tools.fetchers.himalayas import search_himalayas, unexpired
from tools.fetchers.job_search import QueryCache, SearchQuery


def test_himalayas_search_preserves_links_country_expiry_and_attribution(monkeypatch):
    import json
    from tools.fetchers import himalayas
    link = "https://himalayas.app/companies/example/jobs/software-intern?utm_source=api"
    good = dict(title="Software Intern", companyName="Example",
        guid="https://himalayas.app/companies/example/jobs/software-intern",
        applicationLink=link, employmentType="Intern", description="Required skills: Python, SQL.",
        expiryDate=time.time()+3600, locationRestrictions=["India"], timezoneRestrictions=[5.5])
    records = [good, {**good, "expiryDate": time.time()-60},
        {**good, "locationRestrictions": ["United States"]},
        {**good, "timezoneRestrictions": [-5]},
        {**good, "applicationLink": "http://127.0.0.1"},
        {**good, "employmentType": "Full Time"}]
    calls = []
    def fetch(url, **kwargs):
        calls.append(url)
        assert url.startswith("https://himalayas.app/jobs/api/search?")
        assert kwargs["approved_hosts"] == ("himalayas.app",)
        return SimpleNamespace(text=json.dumps({"jobs": records}))
    monkeypatch.setattr(himalayas, "safe_stream_get_typed", fetch)
    cache = QueryCache(":memory:")
    try:
        request = SearchQuery(query="software intern Bengaluru", provider="himalayas")
        result = search_himalayas(request, cache=cache)
        assert result.status == "ok" and len(result.listings) == 1
        item = result.listings[0]
        assert item.canonical_url == link
        assert item.locations == ["Remote - India"] and unexpired(item)
        assert "Himalayas" in item.source_evidence
        assert search_himalayas(request, cache=cache).cached
        assert len(calls) == 1
    finally:
        cache.close()


def test_himalayas_registry_is_keyless_and_uses_exact_host(monkeypatch):
    from tools.fetchers.sources import get_source_register
    monkeypatch.setenv("JOB_SEARCH_PROVIDER", "himalayas")
    policy = get_source_register()["job_search"]
    assert policy.permitted
    assert policy.approved_hosts == ("himalayas.app",)
    assert policy.access_route == "https://himalayas.app/jobs/api/search"
