"""
Unit Tests for Data Ingestion, Connectors & URL Safety
Owner: Sadiqua Parween (Team HumanBot)
Specification: Technical Report Section 6.1, Section 6.5, Table 5, Table 10
"""

import socket

import httpx
import pytest

from tools.fetchers import import_csv, normalize_dedupe
from tools.fetchers.greenhouse import (
    GreenhouseConnector,
    detect_work_mode,
    strip_html_tags,
)
from tools.fetchers.lever import LeverConnector
from tools.fetchers.url_import import import_url_opportunity
from tools.fetchers.url_safety import (
    build_pinned_request_args,
    is_ip_blocked,
    resolve_and_validate_url,
    validate_safe_url,
)
from tools.schemas import Listing, WorkMode


@pytest.fixture(autouse=True)
def isolated_dns(monkeypatch):
    """Mock transports must not depend on the operator's live DNS/network."""
    monkeypatch.setattr("tools.fetchers.url_safety.socket.getaddrinfo", lambda host, port, *a, **kw:
        [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", port))])

# =====================================================================
# URL Safety & SSRF Guardrail Tests
# =====================================================================

def test_url_safety_scheme_validation():
    # Only HTTPS permitted for live ingestion
    safe, err = validate_safe_url("http://example.com/job")
    assert not safe
    assert "Unsupported scheme" in err

    safe, err = validate_safe_url("ftp://example.com/file")
    assert not safe

    safe, err = validate_safe_url("https://careers.google.com/jobs/1")
    assert safe
    assert err is None


def test_url_safety_ssrf_blocking():
    # Loopback IP
    assert is_ip_blocked("127.0.0.1")
    assert is_ip_blocked("::1")

    # Cloud metadata IP (AWS, GCP, Azure metadata endpoint)
    assert is_ip_blocked("169.254.169.254")

    # RFC 1918 Private ranges
    assert is_ip_blocked("10.0.0.1")
    assert is_ip_blocked("172.16.0.1")
    assert is_ip_blocked("192.168.1.1")

    # Public IP should not be blocked
    assert not is_ip_blocked("8.8.8.8")

    # validate_safe_url catches IP literals directly
    safe, err = validate_safe_url("https://127.0.0.1:8080/secret")
    assert not safe
    assert "forbidden" in err.lower()

    safe, err = validate_safe_url("https://169.254.169.254/latest/meta-data/")
    assert not safe
    assert "forbidden" in err.lower()


# =====================================================================
# HTML Stripping and Work Mode Tests
# =====================================================================

def test_strip_html_tags():
    raw_html = (
        "<div><h1>Software Engineer Intern</h1>"
        "<p>Join our team to build <b>scalable</b> AI systems.</p>"
        "<script>alert('malicious')</script>"
        "<ul><li>Python</li><li>Docker</li></ul></div>"
    )
    clean = strip_html_tags(raw_html)
    assert "Software Engineer Intern" in clean
    assert "scalable" in clean
    assert "<script>" not in clean
    assert "alert" not in clean
    assert "<div>" not in clean


def test_detect_work_mode():
    assert detect_work_mode("This is a fully remote position for students.", "India") == WorkMode.REMOTE
    assert detect_work_mode("Hybrid work arrangement 2 days in office.", "Bangalore") == WorkMode.HYBRID
    assert detect_work_mode("Full time on-site role at our campus.", "Hyderabad") == WorkMode.ON_SITE
    assert detect_work_mode("General internship", "") == WorkMode.UNKNOWN


# =====================================================================
# Connector Mapping Tests (Greenhouse & Lever)
# =====================================================================

def test_greenhouse_connector_parsing():
    mock_gh_response = {
        "jobs": [
            {
                "id": 12345,
                "title": "Machine Learning Intern",
                "location": {"name": "Bengaluru, India"},
                "content": "<p>Build LLM evaluation pipelines using Python.</p>",
                "absolute_url": "https://boards.greenhouse.io/corp/jobs/12345",
            }
        ]
    }

    # Mock transport
    transport = httpx.MockTransport(lambda req: httpx.Response(200, json=mock_gh_response))
    client = httpx.Client(transport=transport)

    connector = GreenhouseConnector()
    listings = connector.fetch_board_jobs(board_token="corp", client=client)

    assert len(listings) == 1
    item = listings[0]
    assert item.listing_id == "gh_corp_12345"
    assert item.source_id == "greenhouse"
    assert item.title == "Machine Learning Intern"
    assert item.organization == "Corp"
    assert "Build LLM evaluation pipelines" in item.description
    assert "<p>" not in item.description
    assert item.locations == ["Bengaluru, India"]


def test_lever_connector_parsing():
    mock_lever_response = [
        {
            "id": "abc-456",
            "text": "Software Engineering Intern - Backend",
            "categories": {
                "location": "Remote - India",
                "commitment": "Intern",
            },
            "descriptionPlain": "Develop distributed microservices using Python and PostgreSQL.",
            "hostedUrl": "https://jobs.lever.co/techcorp/abc-456",
        }
    ]

    transport = httpx.MockTransport(lambda req: httpx.Response(200, json=mock_lever_response))
    client = httpx.Client(transport=transport)

    connector = LeverConnector()
    listings = connector.fetch_site_postings(site="techcorp", client=client)

    assert len(listings) == 1
    item = listings[0]
    assert item.listing_id == "lever_techcorp_abc-456"
    assert item.source_id == "lever"
    assert item.title == "Software Engineering Intern - Backend"
    assert item.work_mode == WorkMode.REMOTE
    assert item.canonical_url == "https://jobs.lever.co/techcorp/abc-456"


# =====================================================================
# Deduplication and CSV Parsing Tests
# =====================================================================

def test_deduplication():
    l1 = Listing(
        listing_id="opp_1",
        source_id="greenhouse",
        source_record_id="101",
        canonical_url="https://company.com/job/101",
        title="AI Engineer",
        organization="AI Corp",
        description="Build models.",
    )
    l2 = Listing(
        listing_id="opp_2",
        source_id="lever",
        source_record_id="202",
        canonical_url="https://company.com/job/101",  # Same canonical URL
        title="AI Engineer",
        organization="AI Corp",
        description="Build models.",
    )
    l3 = Listing(
        listing_id="opp_3",
        source_id="greenhouse",
        source_record_id="303",
        canonical_url="https://company.com/job/303",
        title="Backend Engineer",
        organization="AI Corp",
        description="Build databases.",
    )

    deduped = normalize_dedupe([l1, l2, l3])
    assert len(deduped) == 2
    assert {d.title for d in deduped} == {"AI Engineer", "Backend Engineer"}


def test_import_csv():
    csv_text = (
        'title,organization,description,canonical_url,required_skills,work_mode,eligible_years\n'
        'Data Science Intern,FinTech Labs,Analyze market trends,https://fintech.com/job/1,"Python,SQL",remote,2026\n'
    )
    listings = import_csv(csv_text, source_id="test_csv")
    assert len(listings) == 1
    listing = listings[0]
    assert listing.title == "Data Science Intern"
    assert listing.organization == "FinTech Labs"
    assert listing.work_mode == WorkMode.REMOTE
    assert 2026 in listing.eligible_years
    assert "Python" in listing.required_skills
    assert "SQL" in listing.required_skills



def test_csv_preserves_semicolon_academic_constraints():
    from tools.fetchers import import_csv
    listings = import_csv("title,organization,description,eligible_years,eligible_branches,canonical_url\nIntern,Example,Build tools,2026;2027,Computer Science;AI,https://example.com/posting")
    assert listings[0].eligible_years == [2026, 2027]
    assert listings[0].eligible_branches == ["Computer Science", "AI"]


def test_url_safety_blocks_literal_ips_credentials_and_unapproved_hosts():
    # Rejects public literal IP as well as private/metadata literal IPs
    for bad_url in (
        "https://8.8.8.8/jobs",
        "https://2130706433/jobs",
        "https://0x7f000001/jobs",
        "https://[::1]/jobs",
        "https://user:pass@careers.google.com/jobs",
        "https://unapproved-random-host.example/jobs",
    ):
        safe, err = validate_safe_url(bad_url)
        assert not safe, f"Expected {bad_url} to be rejected"
        assert err

    # IPv4-mapped IPv6 loopback/metadata blocked
    assert is_ip_blocked("::ffff:127.0.0.1")
    assert is_ip_blocked("::ffff:169.254.169.254")


def test_url_safety_fail_closed_dns_and_connection_binding():
    import socket

    def failing_dns(_host, _port):
        raise socket.gaierror("DNS lookup failed")

    safe, err = validate_safe_url("https://careers.google.com/jobs", resolve_fn=failing_dns)
    assert not safe
    assert "failing closed" in err.lower()

    # Rebinding to private IP rejected
    def private_dns(_host, _port):
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("10.0.0.42", 443))]

    safe_priv, err_priv = validate_safe_url("https://careers.google.com/jobs", resolve_fn=private_dns)
    assert not safe_priv
    assert "blocked ip" in err_priv.lower()

    # Valid public IP binds connection directly to resolved IP with SNI + Host
    def public_dns(_host, _port):
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("142.250.183.14", 443))]

    target, err_ok = resolve_and_validate_url("https://careers.google.com/jobs/123", resolve_fn=public_dns)
    assert err_ok is None and target is not None
    bound_url, headers, extensions = build_pinned_request_args(target)
    assert bound_url == "https://142.250.183.14:443/jobs/123"
    assert headers["Host"] == "careers.google.com"
    assert extensions["sni_hostname"] == "careers.google.com"


def test_url_import_streaming_limit_and_redirect_validation():
    import socket

    def public_dns(_host, _port):
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", 443))]

    # Oversized streamed response rejected before buffering full payload
    def oversized_handler(_request):
        return httpx.Response(200, headers={"Content-Type": "text/html"}, content=b"x" * 2048)

    client_big = httpx.Client(transport=httpx.MockTransport(oversized_handler))
    listing, err = import_url_opportunity(
        "https://careers.google.com/jobs/1",
        client=client_big,
        resolve_fn=public_dns,
        max_bytes=512,
    )
    assert listing is None
    assert "exceeds maximum allowed size" in err.lower()

    # Redirect to forbidden metadata IP rejected
    def redirect_to_metadata(_request):
        return httpx.Response(302, headers={"Location": "http://169.254.169.254/latest/meta-data/"})

    client_redir = httpx.Client(transport=httpx.MockTransport(redirect_to_metadata))
    listing2, err2 = import_url_opportunity(
        "https://careers.google.com/jobs/1",
        client=client_redir,
        resolve_fn=public_dns,
    )
    assert listing2 is None
    assert "redirect destination rejected" in err2.lower()

    # Valid redirect to approved host succeeds and preserves canonical URL
    def valid_redirect_handler(request):
        if str(request.url).endswith("/old"):
            return httpx.Response(302, headers={"Location": "/jobs/final"})
        return httpx.Response(
            200,
            headers={"Content-Type": "text/html"},
            text="<html><head><title>ML Intern - Google</title></head><body>Remote internship</body></html>",
        )

    client_ok = httpx.Client(transport=httpx.MockTransport(valid_redirect_handler))
    listing3, err3 = import_url_opportunity(
        "https://careers.google.com/old",
        client=client_ok,
        resolve_fn=public_dns,
    )
    assert err3 is None and listing3 is not None
    assert listing3.canonical_url == "https://careers.google.com/jobs/final"
    assert listing3.title == "ML Intern"


def test_source_authorization_register_and_aicte_exclusion(monkeypatch):
    from tools.fetchers import (
        fetch_opportunities,
        get_source_readiness_summary,
        get_source_register,
        is_target_permitted,
    )

    monkeypatch.delenv("INTERNIQ_GREENHOUSE_BOARDS", raising=False)
    monkeypatch.delenv("INTERNIQ_LEVER_SITES", raising=False)

    summary_pending = get_source_readiness_summary()
    assert summary_pending["live_source_status"] == "pending_configuration"
    assert summary_pending["csv_fallback_active"] is True
    assert summary_pending["aicte_assumed"] is False
    assert summary_pending["aicte_permitted"] is False

    # AICTE is explicitly denied
    ok_aicte, msg_aicte = is_target_permitted("aicte", "any-board")
    assert not ok_aicte
    assert "aicte" in msg_aicte.lower()
    assert fetch_opportunities("aicte", "any-board") == []

    # Invalid/injection slug rejected
    ok_slug, _ = is_target_permitted("greenhouse", "../etc/passwd")
    assert not ok_slug

    # Configuring both permitted live sources marks live readiness met
    monkeypatch.setenv("INTERNIQ_GREENHOUSE_BOARDS", "figma,stripe")
    monkeypatch.setenv("INTERNIQ_LEVER_SITES", "netlify")
    summary_ready = get_source_readiness_summary()
    assert summary_ready["live_source_requirement_met"] is True
    assert summary_ready["live_source_status"] == "ready"
    reg = get_source_register()
    assert reg["greenhouse"].configured_targets == ("figma", "stripe")
    assert reg["lever"].configured_targets == ("netlify",)
    assert reg["greenhouse"].submission_endpoint_excluded is True
    assert reg["lever"].submission_endpoint_excluded is True


def test_typed_connector_errors_and_bounded_retry():
    import socket

    from tools.fetchers import ConnectorErrorKind

    def public_dns(_host, _port):
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("52.11.89.122", 443))]

    # 1. Empty feed: HTTP 200 with empty jobs -> status='empty', kind='empty_feed', 1 attempt (not retried)
    gh_calls = {"count": 0}
    def empty_handler(_req):
        gh_calls["count"] += 1
        return httpx.Response(200, json={"jobs": []})

    gh = GreenhouseConnector(max_retries=2, backoff_base=0.0)
    res_empty = gh.fetch_board_result("corp", client=httpx.Client(transport=httpx.MockTransport(empty_handler)), resolve_fn=public_dns, sleep_fn=lambda _: None)
    assert res_empty.status == "empty"
    assert res_empty.error_kind == ConnectorErrorKind.EMPTY_FEED
    assert res_empty.attempts == 1
    assert gh_calls["count"] == 1

    # 2. Access denied (403): non-retryable, stops after 1 attempt
    denied_calls = {"count": 0}
    def denied_handler(_req):
        denied_calls["count"] += 1
        return httpx.Response(403, text="Forbidden")

    res_denied = gh.fetch_board_result("corp", client=httpx.Client(transport=httpx.MockTransport(denied_handler)), resolve_fn=public_dns, sleep_fn=lambda _: None)
    assert res_denied.status == "error"
    assert res_denied.error_kind == ConnectorErrorKind.ACCESS_DENIED
    assert res_denied.retryable is False
    assert res_denied.attempts == 1
    assert denied_calls["count"] == 1

    # 3. Malformed response (invalid JSON): non-retryable, stops after 1 attempt
    malformed_calls = {"count": 0}
    def malformed_handler(_req):
        malformed_calls["count"] += 1
        return httpx.Response(200, headers={"Content-Type": "application/json"}, text="{not-json")

    res_malformed = gh.fetch_board_result("corp", client=httpx.Client(transport=httpx.MockTransport(malformed_handler)), resolve_fn=public_dns, sleep_fn=lambda _: None)
    assert res_malformed.status == "error"
    assert res_malformed.error_kind == ConnectorErrorKind.MALFORMED_RESPONSE
    assert res_malformed.retryable is False
    assert res_malformed.attempts == 1

    # 4. Rate limit (429): transient, retries with bounded recovery and succeeds on attempt 2
    rate_calls = {"count": 0}
    def rate_then_ok(_req):
        rate_calls["count"] += 1
        if rate_calls["count"] == 1:
            return httpx.Response(429, headers={"Retry-After": "0"})
        return httpx.Response(200, json=[{"id": "l1", "text": "Backend Intern", "hostedUrl": "https://jobs.lever.co/corp/l1", "descriptionPlain": "Remote"}])

    lev = LeverConnector(max_retries=2, backoff_base=0.0)
    res_rate = lev.fetch_site_result("techcorp", client=httpx.Client(transport=httpx.MockTransport(rate_then_ok)), resolve_fn=public_dns, sleep_fn=lambda _: None)
    assert res_rate.status == "ok"
    assert res_rate.attempts == 2
    assert len(res_rate.listings) == 1

    # 5. Timeout: transient, retries up to max_retries + 1 = 3 attempts and returns TIMEOUT error
    timeout_calls = {"count": 0}
    def timeout_handler(_req):
        timeout_calls["count"] += 1
        raise httpx.ReadTimeout("Timed out")

    res_timeout = lev.fetch_site_result("techcorp", client=httpx.Client(transport=httpx.MockTransport(timeout_handler)), resolve_fn=public_dns, sleep_fn=lambda _: None)
    assert res_timeout.status == "error"
    assert res_timeout.error_kind == ConnectorErrorKind.TIMEOUT
    assert res_timeout.retryable is True
    assert res_timeout.attempts == 3
    assert timeout_calls["count"] == 3


@pytest.mark.parametrize('source', ['greenhouse','lever'])
@pytest.mark.parametrize('missing_url', [None,'','http://unsafe.example/apply','https://127.0.0.1/private'])
def test_connector_never_invents_an_application_url(source, missing_url):
    record = {'id':'known-record','title':'Python Intern','text':'Python Intern','absolute_url':missing_url,'hostedUrl':missing_url}
    payload = {'jobs':[record]} if source=='greenhouse' else [record]
    with httpx.Client(transport=httpx.MockTransport(lambda request: httpx.Response(200,json=payload))) as client:
        if source=='greenhouse':
            listings=GreenhouseConnector().fetch_board_jobs(board_token='synthetic',client=client)
        else:
            listings=LeverConnector().fetch_site_postings(site='synthetic',client=client)
    assert listings==[]


def test_csv_never_fabricates_missing_or_unsafe_application_links():
    rows = 'title,organization,canonical_url\nIntern,Example,\nIntern,Example,http://127.0.0.1/admin\nIntern,Example,https://example.com/posting\n'
    listings = import_csv(rows)
    assert [item.canonical_url for item in listings] == ['https://example.com/posting']


def test_lever_bounded_feed_keeps_internships_labelled_full_time():
    from tools.fetchers.lever import posting_description

    record = {'id': 'intern-1', 'text': 'Software Intern', 'hostedUrl': 'https://jobs.lever.co/example/intern-1',
        'descriptionPlain': 'Build software.', 'lists': [{'text': 'Requirements', 'content': '<li>Minimum GPA 3.2/4</li>'}],
        'additionalPlain': 'Apply by 2030-01-01', 'categories': {'commitment': 'Full time'}}
    def handler(request):
        assert 'commitment' not in request.url.params
        assert int(request.url.params['limit']) <= 200
        return httpx.Response(200, json=[record])
    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        result = LeverConnector().fetch_site_result('example', client=client)
    assert result.status == 'ok'
    assert 'Minimum GPA 3.2/4' in result.listings[0].description
    assert 'Apply by 2030-01-01' in posting_description(record)
    assert result.listings[0].source_evidence == ['Source commitment: Full time']
    from tools.listing_requirements import is_internship
    assert is_internship(result.listings[0])


def test_explicit_work_location_overrides_general_remote_benefits():
    from tools.fetchers.greenhouse import detect_work_mode
    from tools.schemas import WorkMode
    assert detect_work_mode("Remote stipend and hybrid teams.", "Onsite in Bangalore") == WorkMode.ON_SITE
    assert detect_work_mode("Our remote team has an office.", "Bengaluru - Hybrid") == WorkMode.HYBRID
    assert detect_work_mode("This role is full-time onsite in Bengaluru. Remote work stipend.", "Bengaluru") == WorkMode.ON_SITE
    assert detect_work_mode("Build APIs.", "Remote - India") == WorkMode.REMOTE
