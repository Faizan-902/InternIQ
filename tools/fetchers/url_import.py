"""
User-Supplied URL Opportunity Importer
Owner: Sadiqua Parween (Team HumanBot)
Specification: Technical Report Section 6.1, Section 6.5, Table 5, Table 10

Safely fetches an internship opportunity from a user-provided public URL.
Strict SSRF protection via `safe_stream_get`:
- Enforces HTTPS + approved-host allowlist + literal-IP rejection.
- Fails closed on DNS resolution errors and binds connections to validated IPs.
- Enforces streaming byte limits (max 2MB) and MIME checks before buffering.
- Re-validates every redirect destination up to bounded hops.
- Strips scripts and executes zero JavaScript.
"""

from __future__ import annotations

import hashlib
import re
from collections.abc import Callable, Iterable
from datetime import datetime
from typing import Any
from urllib.parse import urlparse

import httpx

from tools.fetchers.greenhouse import detect_work_mode, strip_html_tags
from tools.fetchers.url_safety import MAX_STREAM_BYTES, safe_stream_get
from tools.schemas import Listing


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
    headers = {
        "User-Agent": "InternIQ-Assistant/1.0 (Educational Academic Project; contact@interniq.local)"
    }
    response, error = safe_stream_get(
        url,
        client=client,
        allow_local_fixtures=allow_local_fixtures,
        approved_hosts=approved_hosts,
        resolve_fn=resolve_fn,
        timeout=timeout,
        max_bytes=max_bytes,
        headers=headers,
    )
    if response is None:
        return None, error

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
        retrieved_at=datetime.utcnow(),
        content_hash=content_hash,
    )

    return listing, None
