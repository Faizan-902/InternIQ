"""Syntax-only gate for source-returned application references, never URL synthesis.

This is not DNS/freshness/employer validation. Server fetches must still use the
allowlist, resolved-IP pinning and redirect controls in url_safety.py.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse

from tools.fetchers.errors import ConnectorError
from tools.fetchers.url_safety import safe_stream_get_typed

TRACKING_QUERY_PARAMS = frozenset({
    "utm_source", "utm_medium", "utm_campaign", "utm_term", "utm_content",
    "fbclid", "gclid", "mc_cid", "mc_eid", "ref", "referrer",
})

AGGREGATOR_HOSTS = frozenset({
    "adzuna.com", "adzuna.co.uk", "adzuna.in", "adzuna.de", "adzuna.ca", "adzuna.com.au",
    "remotive.com", "simplify.jobs", "arbeitnow.com", "indeed.com", "jooble.org",
})


def is_public_https_reference(value) -> bool:
    if (
        not isinstance(value, str)
        or len(value) > 4000
        or any(ord(char) < 33 for char in value)
    ):
        return False
    try:
        parsed = urlparse(value)
        host = (parsed.hostname or "").lower().rstrip(".")
        return bool(
            parsed.scheme == "https"
            and parsed.port in (None, 443)
            and not parsed.username
            and not parsed.password
            and "." in host
            and not re.fullmatch(r"[\d.]+", host)
            and ":" not in host
            and not host.endswith(
                (".localhost", ".local", ".internal", ".test", ".invalid")
            )
        )
    except (ValueError, TypeError):
        return False


def is_aggregator_host(hostname: str) -> bool:
    host = (hostname or "").lower().strip().rstrip(".")
    if not host:
        return False
    host = host.removeprefix("www.")
    return host in AGGREGATOR_HOSTS or any(
        host == agg or host.endswith(f".{agg}") for agg in AGGREGATOR_HOSTS
    )


def strip_tracking_params(url: str) -> str:
    if not is_public_https_reference(url):
        return url
    parsed = urlparse(url)
    kept = [
        (k, v)
        for k, v in parse_qsl(parsed.query, keep_blank_values=True)
        if k.lower() not in TRACKING_QUERY_PARAMS
    ]
    return urlunparse(parsed._replace(query=urlencode(kept)))


def is_documented_ats_destination(url: str) -> bool:
    """Syntax of a documented ATS posting; does not establish live availability."""
    if not is_public_https_reference(url):
        return False
    parsed = urlparse(url)
    if parsed.hostname in {"boards.greenhouse.io", "job-boards.greenhouse.io"}:
        return bool(re.fullmatch(r"/[a-zA-Z0-9_-]{1,80}/jobs/\d{1,20}", parsed.path))
    if parsed.hostname in {"jobs.lever.co", "jobs.eu.lever.co"}:
        return bool(re.fullmatch(r"/[a-zA-Z0-9_-]{1,80}/[a-f\d]{8}(?:-[a-f\d]{4}){3}-[a-f\d]{12}(?:/apply)?", parsed.path, re.IGNORECASE))
    return False


@dataclass(frozen=True)
class UrlResolutionResult:
    source_url: str
    resolved_url: str | None
    is_aggregator: bool
    verified_original: bool
    reason: str
    hops: list[str] = field(default_factory=list)


def resolve_aggregator_to_original_url(
    url: str,
    *,
    client=None,
    resolve_fn=None,
    max_hops: int = 5,
    timeout: float = 4.0,
) -> UrlResolutionResult:
    """Resolve an aggregator redirect link to an original employer/ATS HTTPS URL safely."""
    if not is_public_https_reference(url):
        return UrlResolutionResult(
            source_url=str(url or ""),
            resolved_url=None,
            is_aggregator=False,
            verified_original=False,
            reason="URL is not a valid public HTTPS reference.",
        )

    clean_start = strip_tracking_params(url)
    host = (urlparse(clean_start).hostname or "").lower().rstrip(".")
    if not is_aggregator_host(host):
        return UrlResolutionResult(
            source_url=url,
            resolved_url=clean_start,
            is_aggregator=False,
            verified_original=is_documented_ats_destination(clean_start),
            reason="Direct candidate HTTPS reference; employer identity and live availability remain unverified.",
            hops=[clean_start],
        )

    try:
        resp = safe_stream_get_typed(
            clean_start,
            source_id="aggregator_resolution",
            client=client,
            allow_any_public_https=True,
            resolve_fn=resolve_fn,
            timeout=timeout,
            max_bytes=128_000,
            max_redirects=max_hops,
            allowed_mime_prefixes=(
                "text/html",
                "text/plain",
                "application/json",
                "application/xhtml+xml",
            ),
        )
    except ConnectorError as exc:
        return UrlResolutionResult(
            source_url=url,
            resolved_url=None,
            is_aggregator=True,
            verified_original=False,
            reason=f"Aggregator resolution stopped by safety or transport check: {exc.message}",
            hops=[clean_start],
        )

    resolved = strip_tracking_params(resp.final_url)
    final_host = (urlparse(resolved).hostname or "").lower().rstrip(".")
    still_aggregator = is_aggregator_host(final_host)
    hops = [clean_start] if resolved == clean_start else [clean_start, resolved]
    if still_aggregator:
        return UrlResolutionResult(
            source_url=url,
            resolved_url=resolved,
            is_aggregator=True,
            verified_original=False,
            reason=f"Link remained on aggregator host '{final_host}' without redirecting to an employer URL.",
            hops=hops,
        )
    return UrlResolutionResult(
        source_url=url,
        resolved_url=resolved,
        is_aggregator=True,
        verified_original=is_documented_ats_destination(resolved),
        reason=f"Resolved candidate link safely to non-aggregator host '{final_host}'; employer identity remains unverified.",
        hops=hops,
    )
