"""
Lever Postings API Connector
Owner: Sadiqua Parween (Team HumanBot)
Specification: Technical Report Section 2.1, Section 6.1, Table 5, Table 8

Uses Lever's documented, unauthenticated public read endpoints:
GET https://api.lever.co/v0/postings/{site}

Guarantees:
- Read-only GET operations (POST submission endpoints omitted).
- Validates target slug against source authorization policy before network egress.
- Enforces streaming byte limits and listing count caps.
- Distinguishes empty feeds, timeouts, rate limits, denied access, and malformed responses.
- Retries only transient failures with bounded exponential backoff.
"""

from __future__ import annotations

import hashlib
import json
import time
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

import httpx

from tools.fetchers.application_url import is_public_https_reference
from tools.fetchers.errors import (
    ConnectorError,
    ConnectorErrorKind,
    ConnectorResult,
    run_with_bounded_retry,
)
from tools.fetchers.greenhouse import detect_work_mode, strip_html_tags
from tools.fetchers.sources import get_source_register, is_target_permitted
from tools.fetchers.url_safety import safe_stream_get_typed
from tools.schemas import Listing, WorkMode


def posting_description(posting: dict[str, Any]) -> str:
    """Keep requirements lists and closing clauses from the documented record."""
    parts = [posting.get("descriptionPlain") or strip_html_tags(str(posting.get("description") or ""))]
    for section in posting.get("lists") or []:
        if isinstance(section, dict):
            parts.extend([str(section.get("text") or ""), strip_html_tags(str(section.get("content") or ""))])
    parts.append(posting.get("additionalPlain") or strip_html_tags(str(posting.get("additional") or "")))
    return "\n".join(part.strip() for part in parts if isinstance(part, str) and part.strip())


class LeverConnector:
    """
    Authorized read connector for employer Lever postings.
    """
    BASE_URL = "https://api.lever.co/v0/postings"

    def __init__(
        self,
        timeout: float = 10.0,
        max_bytes: int | None = None,
        max_listings: int | None = None,
        max_retries: int | None = None,
        backoff_base: float = 0.25,
    ):
        policy = get_source_register()["lever"]
        self.timeout = timeout
        self.max_bytes = max_bytes if max_bytes is not None else policy.max_response_bytes
        self.max_listings = max_listings if max_listings is not None else policy.max_listings_per_fetch
        self.max_retries = max_retries if max_retries is not None else policy.max_retries
        self.backoff_base = backoff_base

    def fetch_site_result(
        self,
        site: str,
        organization_name: str | None = None,
        client: httpx.Client | None = None,
        resolve_fn: Callable[[str, int], list[Any]] | None = None,
        sleep_fn: Callable[[float], None] = time.sleep,
    ) -> ConnectorResult:
        """
        Fetches published postings from an employer's Lever site and returns
        a structured ConnectorResult distinguishing ok, empty_feed, and typed errors.
        """
        permitted, reason = is_target_permitted("lever", site)
        if not permitted:
            return ConnectorResult(
                source_id="lever",
                target_identifier=site,
                status="error",
                error_kind=ConnectorErrorKind.ACCESS_DENIED,
                error_message=reason or "Lever site target is not permitted.",
                retryable=False,
                attempts=0,
            )

        clean_site = site.strip()
        # Some internships are labelled Full time in the commitment field.
        # Bound the published feed and let the workflow inspect the title too.
        url = f"{self.BASE_URL}/{clean_site}?mode=json&limit={min(self.max_listings, 200)}"
        org = organization_name or clean_site.capitalize()

        def _attempt() -> list[Any]:
            safe_resp = safe_stream_get_typed(
                url,
                source_id="lever",
                client=client,
                timeout=self.timeout,
                max_bytes=self.max_bytes,
                approved_hosts=("api.lever.co", "api.eu.lever.co"),
                allowed_mime_prefixes=("application/json",),
                resolve_fn=resolve_fn,
            )
            try:
                payload = json.loads(safe_resp.text)
            except Exception as exc:
                raise ConnectorError(
                    ConnectorErrorKind.MALFORMED_RESPONSE,
                    f"Malformed JSON payload from Lever: {exc!s}",
                    source_id="lever",
                    status_code=safe_resp.status_code,
                    retryable=False,
                ) from exc
            if not isinstance(payload, list):
                raise ConnectorError(
                    ConnectorErrorKind.MALFORMED_RESPONSE,
                    "Unexpected Lever payload schema (expected JSON array).",
                    source_id="lever",
                    status_code=safe_resp.status_code,
                    retryable=False,
                )
            return payload

        try:
            postings_data, attempts = run_with_bounded_retry(
                _attempt,
                max_retries=self.max_retries,
                backoff_base=self.backoff_base,
                sleep_fn=sleep_fn,
            )
        except ConnectorError as exc:
            return ConnectorResult(
                source_id="lever",
                target_identifier=clean_site,
                status="error",
                error_kind=exc.kind,
                error_message=exc.message,
                status_code=exc.status_code,
                attempts=exc.attempts,
                retryable=exc.retryable,
            )

        listings: list[Listing] = []
        retrieved_at = datetime.now(UTC)

        for posting in postings_data[: self.max_listings]:
            if not isinstance(posting, dict):
                continue
            posting_id = str(posting.get("id", ""))
            title = str(posting.get("text", "")).strip()
            if not title or not posting_id:
                continue

            plain_desc = posting_description(posting)

            categories = posting.get("categories", {})
            loc_name = str(categories.get("location", "") or "") if isinstance(categories, dict) else ""
            locations = [loc_name.strip()] if loc_name.strip() else []

            commitment = str(categories.get("commitment", "") or "") if isinstance(categories, dict) else ""
            work_mode = {
                "remote": WorkMode.REMOTE,
                "hybrid": WorkMode.HYBRID,
                "onsite": WorkMode.ON_SITE,
            }.get(str(posting.get("workplaceType", "")).casefold())
            if work_mode is None:
                work_mode = detect_work_mode(f"{plain_desc} {commitment}", loc_name)
            canonical_url = posting.get("hostedUrl")
            if not is_public_https_reference(canonical_url):
                continue

            content_hash = hashlib.sha256(f"{title}|{org}|{plain_desc[:200]}".encode()).hexdigest()

            listings.append(
                Listing(
                    listing_id=f"lever_{clean_site}_{posting_id}",
                    source_id="lever",
                    source_record_id=posting_id,
                    source_target=clean_site,
                    canonical_url=canonical_url,
                    title=title,
                    organization=org,
                    description=plain_desc,
                    locations=locations,
                    work_mode=work_mode,
                    deadline=None,
                    stipend=None,
                    currency="INR",
                    retrieved_at=retrieved_at,
                    content_hash=content_hash,
                    source_evidence=[f"Source commitment: {commitment}"] if commitment else [],
                )
            )

        if not listings:
            return ConnectorResult(
                source_id="lever",
                target_identifier=clean_site,
                status="empty",
                listings=[],
                error_kind=ConnectorErrorKind.EMPTY_FEED,
                error_message="Lever site returned 0 usable postings.",
                status_code=200,
                attempts=attempts,
                retryable=False,
                retrieved_at=retrieved_at,
            )

        return ConnectorResult(
            source_id="lever",
            target_identifier=clean_site,
            status="ok",
            listings=listings,
            status_code=200,
            attempts=attempts,
            retrieved_at=retrieved_at,
        )

    def fetch_site_postings(
        self,
        site: str,
        organization_name: str | None = None,
        client: httpx.Client | None = None,
        raise_on_error: bool = False,
    ) -> list[Listing]:
        """
        Fetches published postings from an employer's Lever site.
        When `raise_on_error=True`, raises `ConnectorError` on non-empty failures.
        """
        result = self.fetch_site_result(
            site=site,
            organization_name=organization_name,
            client=client,
        )
        if result.status == "error" and raise_on_error:
            raise ConnectorError(
                result.error_kind or ConnectorErrorKind.UPSTREAM_ERROR,
                result.error_message or "Lever connector failed.",
                source_id="lever",
                status_code=result.status_code,
                retryable=result.retryable,
                attempts=result.attempts,
            )
        return result.listings
