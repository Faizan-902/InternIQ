"""
Greenhouse Job Board API Connector
Owner: Sadiqua Parween (Team HumanBot)
Specification: Technical Report Section 2.1, Section 6.1, Table 5, Table 8

Uses Greenhouse's documented, unauthenticated public read endpoints:
GET https://boards-api.greenhouse.io/v1/boards/{board_token}/jobs?content=true

Guarantees:
- Read-only GET operations (POST submission endpoints omitted).
- Validates target slug against source authorization policy before network egress.
- Enforces streaming byte limits and listing count caps.
- Distinguishes empty feeds, timeouts, rate limits, denied access, and malformed responses.
- Retries only transient failures with bounded exponential backoff.
"""

from __future__ import annotations

import hashlib
import html
import json
import re
import time
from collections.abc import Callable
from datetime import date, datetime
from typing import Any

import httpx

from tools.fetchers.application_url import is_public_https_reference
from tools.fetchers.errors import (
    ConnectorError,
    ConnectorErrorKind,
    ConnectorResult,
    run_with_bounded_retry,
)
from tools.fetchers.sources import get_source_register, is_target_permitted
from tools.fetchers.url_safety import safe_stream_get_typed
from tools.schemas import Listing, WorkMode


def strip_html_tags(html_text: str) -> str:
    """Safely converts HTML job description into normalized plain text."""
    if not html_text:
        return ""
    unescaped = html.unescape(html_text)
    clean = re.sub(r"<(script|style)[^>]*>.*?</\1>", " ", unescaped, flags=re.DOTALL | re.IGNORECASE)
    clean = re.sub(r"<(br|p|/p|li)[^>]*>", "\n", clean, flags=re.IGNORECASE)
    clean = re.sub(r"<[^>]+>", " ", clean)
    lines = [line.strip() for line in clean.splitlines() if line.strip()]
    return "\n".join(lines)


def explicit_application_deadline(value: Any) -> str | None:
    """Use only the source's explicit ISO deadline, never its update timestamp."""
    if not isinstance(value, str) or not re.match(r"^\d{4}-\d{2}-\d{2}(?:T|$)", value):
        return None
    try:
        return (date.fromisoformat(value) if len(value) == 10 else datetime.fromisoformat(value.replace("Z", "+00:00")).date()).isoformat()
    except ValueError:
        return None


def detect_work_mode(text: str, location: str) -> WorkMode:
    # Explicit location metadata outranks generic company-wide benefits.
    for value in (location, text):
        onsite = r"\b(?:on[- ]?site|in[- ]office)\b" if value == location else r"\bon[- ]?site\b"
        if re.search(onsite, value, re.IGNORECASE):
            return WorkMode.ON_SITE
        if re.search(r"\bhybrid\b", value, re.IGNORECASE):
            return WorkMode.HYBRID
        if re.search(r"\bremote\b", value, re.IGNORECASE):
            return WorkMode.REMOTE
    return WorkMode.UNKNOWN


class GreenhouseConnector:
    """
    Authorized read connector for employer Greenhouse job boards.
    """
    BASE_URL = "https://boards-api.greenhouse.io/v1/boards"

    def __init__(
        self,
        timeout: float = 10.0,
        max_bytes: int | None = None,
        max_listings: int | None = None,
        max_retries: int | None = None,
        backoff_base: float = 0.25,
    ):
        policy = get_source_register()["greenhouse"]
        self.timeout = timeout
        self.max_bytes = max_bytes if max_bytes is not None else policy.max_response_bytes
        self.max_listings = max_listings if max_listings is not None else policy.max_listings_per_fetch
        self.max_retries = max_retries if max_retries is not None else policy.max_retries
        self.backoff_base = backoff_base

    def fetch_board_result(
        self,
        board_token: str,
        organization_name: str | None = None,
        client: httpx.Client | None = None,
        resolve_fn: Callable[[str, int], list[Any]] | None = None,
        sleep_fn: Callable[[float], None] = time.sleep,
    ) -> ConnectorResult:
        """
        Fetches published job postings from an employer's Greenhouse board and returns
        a structured ConnectorResult distinguishing ok, empty_feed, and typed errors.
        """
        permitted, reason = is_target_permitted("greenhouse", board_token)
        if not permitted:
            return ConnectorResult(
                source_id="greenhouse",
                target_identifier=board_token,
                status="error",
                error_kind=ConnectorErrorKind.ACCESS_DENIED,
                error_message=reason or "Greenhouse board target is not permitted.",
                retryable=False,
                attempts=0,
            )

        clean_token = board_token.strip()
        url = f"{self.BASE_URL}/{clean_token}/jobs?content=true"
        org = organization_name or clean_token.capitalize()

        def _attempt() -> dict[str, Any]:
            safe_resp = safe_stream_get_typed(
                url,
                source_id="greenhouse",
                client=client,
                timeout=self.timeout,
                max_bytes=self.max_bytes,
                approved_hosts=("boards-api.greenhouse.io",),
                allowed_mime_prefixes=("application/json",),
                resolve_fn=resolve_fn,
            )
            try:
                payload = json.loads(safe_resp.text)
            except Exception as exc:
                raise ConnectorError(
                    ConnectorErrorKind.MALFORMED_RESPONSE,
                    f"Malformed JSON payload from Greenhouse: {exc!s}",
                    source_id="greenhouse",
                    status_code=safe_resp.status_code,
                    retryable=False,
                ) from exc
            if not isinstance(payload, dict) or not isinstance(payload.get("jobs", []), list):
                raise ConnectorError(
                    ConnectorErrorKind.MALFORMED_RESPONSE,
                    "Unexpected Greenhouse payload schema (expected JSON object with 'jobs' list).",
                    source_id="greenhouse",
                    status_code=safe_resp.status_code,
                    retryable=False,
                )
            return payload

        try:
            data, attempts = run_with_bounded_retry(
                _attempt,
                max_retries=self.max_retries,
                backoff_base=self.backoff_base,
                sleep_fn=sleep_fn,
            )
        except ConnectorError as exc:
            return ConnectorResult(
                source_id="greenhouse",
                target_identifier=clean_token,
                status="error",
                error_kind=exc.kind,
                error_message=exc.message,
                status_code=exc.status_code,
                attempts=exc.attempts,
                retryable=exc.retryable,
            )

        jobs_data = data.get("jobs", [])
        listings: list[Listing] = []
        retrieved_at = datetime.utcnow()

        for job in jobs_data[: self.max_listings]:
            if not isinstance(job, dict):
                continue
            job_id = str(job.get("id", ""))
            title = str(job.get("title", "")).strip()
            if not title or not job_id:
                continue

            raw_content = str(job.get("content", "") or "")
            plain_desc = strip_html_tags(raw_content)

            loc_name = ""
            if isinstance(job.get("location"), dict):
                loc_name = str(job["location"].get("name", "") or "")
            elif isinstance(job.get("location"), str):
                loc_name = job.get("location", "")

            locations = [loc_name.strip()] if loc_name.strip() else []
            work_mode = detect_work_mode(plain_desc, loc_name)
            canonical_url = job.get("absolute_url")
            if not is_public_https_reference(canonical_url):
                continue
            content_hash = hashlib.sha256(f"{title}|{org}|{plain_desc[:200]}".encode()).hexdigest()

            listings.append(
                Listing(
                    listing_id=f"gh_{clean_token}_{job_id}",
                    source_id="greenhouse",
                    source_record_id=job_id,
                    source_target=clean_token,
                    canonical_url=canonical_url,
                    title=title,
                    organization=org,
                    description=plain_desc,
                    locations=locations,
                    work_mode=work_mode,
                    deadline=explicit_application_deadline(job.get("application_deadline")),
                    stipend=None,
                    currency="INR",
                    retrieved_at=retrieved_at,
                    content_hash=content_hash,
                )
            )

        if not listings:
            return ConnectorResult(
                source_id="greenhouse",
                target_identifier=clean_token,
                status="empty",
                listings=[],
                error_kind=ConnectorErrorKind.EMPTY_FEED,
                error_message="Greenhouse board returned 0 usable postings.",
                status_code=200,
                attempts=attempts,
                retryable=False,
                retrieved_at=retrieved_at,
            )

        return ConnectorResult(
            source_id="greenhouse",
            target_identifier=clean_token,
            status="ok",
            listings=listings,
            status_code=200,
            attempts=attempts,
            retrieved_at=retrieved_at,
        )

    def fetch_board_jobs(
        self,
        board_token: str,
        organization_name: str | None = None,
        client: httpx.Client | None = None,
        raise_on_error: bool = False,
    ) -> list[Listing]:
        """
        Fetches published job postings from an employer's Greenhouse board.
        When `raise_on_error=True`, raises `ConnectorError` on non-empty failures.
        """
        result = self.fetch_board_result(
            board_token=board_token,
            organization_name=organization_name,
            client=client,
        )
        if result.status == "error" and raise_on_error:
            raise ConnectorError(
                result.error_kind or ConnectorErrorKind.UPSTREAM_ERROR,
                result.error_message or "Greenhouse connector failed.",
                source_id="greenhouse",
                status_code=result.status_code,
                retryable=result.retryable,
                attempts=result.attempts,
            )
        return result.listings
