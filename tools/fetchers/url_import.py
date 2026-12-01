"""
User-Supplied URL Opportunity Importer
Owner: Sadiqua Parween (Team HumanBot)
Specification: Technical Report Section 6.1, Section 6.5, Table 5, Table 10

Safely fetches an internship opportunity from a user-provided public URL.
Exposes typed `ConnectorResult` via `import_url_result` with bounded retries
on transient failures only (never retrying SSRF/access denials or oversized/malformed payloads).
"""

from __future__ import annotations

import hashlib
import re
import time
from collections.abc import Callable, Iterable
from datetime import datetime
from typing import Any
from urllib.parse import urlparse

import httpx

from tools.fetchers.errors import ConnectorError, ConnectorResult, run_with_bounded_retry
from tools.fetchers.greenhouse import detect_work_mode, strip_html_tags
from tools.fetchers.url_safety import MAX_STREAM_BYTES, safe_stream_get_typed
from tools.schemas import Listing


def import_url_result(
    url: str,
    allow_local_fixtures: bool = False,
    timeout: float = 8.0,
    client: httpx.Client | None = None,
    approved_hosts: Iterable[str] | None = None,
    resolve_fn: Callable[[str, int], list[Any]] | None = None,
    max_bytes: int = MAX_STREAM_BYTES,
    max_retries: int = 1,
    backoff_base: float = 0.25,
    sleep_fn: Callable[[float], None] = time.sleep,
) -> ConnectorResult:
    """Safely fetches a listing URL and returns a typed ConnectorResult."""
    headers = {
        "User-Agent": "InternIQ-Assistant/1.0 (Educational Academic Project; contact@interniq.local)"
    }

    def _attempt():
        return safe_stream_get_typed(
            url,
            source_id="user_url",
            client=client,
            allow_local_fixtures=allow_local_fixtures,
            approved_hosts=approved_hosts,
            resolve_fn=resolve_fn,
            timeout=timeout,
            max_bytes=max_bytes,
            headers=headers,
        )

    try:
        response, attempts = run_with_bounded_retry(
            _attempt,
            max_retries=max_retries,
            backoff_base=backoff_base,
            sleep_fn=sleep_fn,
        )
    except ConnectorError as exc:
        return ConnectorResult(
            source_id="user_url",
            target_identifier=url,
            status="error",
            error_kind=exc.kind,
            error_message=exc.message,
            status_code=exc.status_code,
            attempts=exc.attempts,
            retryable=exc.retryable,
        )

    html_content = response.text
    final_url = response.final_url
    parsed_url = urlparse(final_url)
    domain = parsed_url.hostname or "external_source"

    title_match = re.search(r"<title[^>]*>(.*?)</title>", html_content, re.IGNORECASE | re.DOTALL)
    title = strip_html_tags(title_match.group(1)) if title_match else "Internship Opportunity"
    title_cleaned = re.split(r"[-|•–]", title)[0].strip() or title.strip()

    og_site = re.search(
        r'<meta\s+property=["\']og:site_name["\']\s+content=["\']([^"\']+)["\']',
        html_content,
        re.IGNORECASE,
    )
    org = og_site.group(1).strip() if og_site else domain.replace("www.", "").split(".")[0].capitalize()

    plain_desc = strip_html_tags(html_content)
    plain_desc_trimmed = plain_desc[:10000]

    work_mode = detect_work_mode(plain_desc_trimmed, "")
    content_hash = hashlib.sha256(f"{title_cleaned}|{org}|{plain_desc_trimmed[:200]}".encode()).hexdigest()

    retrieved_at = datetime.utcnow()
    listing = Listing(
        listing_id=f"url_{content_hash[:10]}",
        source_id="user_url",
        source_record_id=content_hash[:8],
        canonical_url=final_url,
        title=title_cleaned,
        organization=org,
        description=plain_desc_trimmed,
        locations=[],
        work_mode=work_mode,
        deadline=None,
        stipend=None,
        currency="INR",
        retrieved_at=retrieved_at,
        content_hash=content_hash,
    )

    return ConnectorResult(
        source_id="user_url",
        target_identifier=final_url,
        status="ok",
        listings=[listing],
        status_code=response.status_code,
        attempts=attempts,
        retrieved_at=retrieved_at,
    )


def import_url_opportunity(
    url: str,
    allow_local_fixtures: bool = False,
    timeout: float = 8.0,
    client: httpx.Client | None = None,
    approved_hosts: Iterable[str] | None = None,
    resolve_fn: Callable[[str, int], list[Any]] | None = None,
    max_bytes: int = MAX_STREAM_BYTES,
) -> tuple[Listing | None, str | None]:
    """
    Safely retrieves and parses an opportunity from a validated public URL.

    Returns:
        (Listing, None) on success, or (None, error_message) on failure.
    """
    result = import_url_result(
        url,
        allow_local_fixtures=allow_local_fixtures,
        timeout=timeout,
        client=client,
        approved_hosts=approved_hosts,
        resolve_fn=resolve_fn,
        max_bytes=max_bytes,
    )
    if result.status == "ok" and result.listings:
        return result.listings[0], None
    return None, result.error_message
