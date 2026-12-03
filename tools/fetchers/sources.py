"""
Source Authorization, Access Configuration & Provenance Register
Owner: Sadiqua Parween (Team HumanBot)
Specification: Technical Report Section 2.1, Section 6.1, FR-03

Records exact approved access routes, limits, provenance rules, and configured
Greenhouse boards / Lever sites.
- Two permitted live connector protocols: Greenhouse Job Board API & Lever Postings API (read-only GET).
- When board tokens / site identifiers are not configured in environment, live sources
  remain explicitly in 'pending_configuration' status with controlled CSV fallback.
- AICTE National Internship Portal access is NOT assumed (`permitted=False`).
"""

from __future__ import annotations

import os
import re
from typing import Any

from pydantic import BaseModel, Field

SOURCE_SLUG_PATTERN = re.compile(r"^[a-zA-Z0-9_-]{1,80}$")


class SourcePolicy(BaseModel):
    source_id: str
    provider_name: str
    permitted: bool
    status: str = Field(
        ...,
        description="configured, pending_configuration, fallback_ready, or not_authorized",
    )
    access_route: str
    http_method: str = "GET"
    submission_endpoint_excluded: bool = True
    approved_hosts: tuple[str, ...] = ()
    configured_targets: tuple[str, ...] = ()
    timeout_seconds: float = 10.0
    max_response_bytes: int = 5 * 1024 * 1024
    max_listings_per_fetch: int = 200
    max_retries: int = 2
    provenance_fields: tuple[str, ...] = (
        "source_id",
        "source_record_id",
        "canonical_url",
        "retrieved_at",
        "content_hash",
    )
    notes: str = ""


def validate_source_slug(identifier: str) -> str:
    """Validates a Greenhouse board token or Lever site slug against safe characters."""
    cleaned = (identifier or "").strip()
    if not SOURCE_SLUG_PATTERN.fullmatch(cleaned):
        raise ValueError(
            f"Invalid source target identifier '{identifier}'. "
            "Must match ^[a-zA-Z0-9_-]{{1,80}}$."
        )
    return cleaned


def _parse_env_targets(env_var: str) -> tuple[str, ...]:
    raw = os.environ.get(env_var, "").strip()
    if not raw:
        return ()
    targets: list[str] = []
    for item in raw.split(","):
        cleaned = item.strip()
        if (
            cleaned
            and SOURCE_SLUG_PATTERN.fullmatch(cleaned)
            and cleaned not in targets
        ):
            targets.append(cleaned)
    return tuple(targets)


def get_source_register() -> dict[str, SourcePolicy]:
    """
    Returns the current source authorization register reflecting configured
    Greenhouse boards and Lever sites, limits, provenance, and AICTE exclusion.
    """
    gh_boards = _parse_env_targets("INTERNIQ_GREENHOUSE_BOARDS")
    lever_sites = _parse_env_targets("INTERNIQ_LEVER_SITES")
    query_provider = os.getenv("JOB_SEARCH_PROVIDER", "adzuna")
    query_ready = query_provider == "himalayas" or (
        bool(os.getenv("ADZUNA_APP_ID") and os.getenv("ADZUNA_APP_KEY"))
        if query_provider == "adzuna"
        else query_provider == "remotive"
        and os.getenv("REMOTIVE_ENABLED") == "1"
        and os.getenv("REMOTIVE_TERMS_ACKNOWLEDGED") == "1"
    )

    return {
        "job_search": SourcePolicy(
            source_id="job_search",
            provider_name="Authorized query search: Adzuna, Remotive or Himalayas",
            permitted=query_ready,
            status="configured" if query_ready else "pending_configuration",
            access_route={
                "himalayas": "https://himalayas.app/jobs/api/search",
                "adzuna": "https://api.adzuna.com/v1/api/jobs/{country}/search/1",
                "remotive": "https://remotive.com/api/remote-jobs",
            }.get(query_provider, ""),
            approved_hosts={
                "himalayas": ("himalayas.app",), "adzuna": ("api.adzuna.com",),
                "remotive": ("remotive.com",),
            }.get(query_provider, ()),
            timeout_seconds=12,
            max_response_bytes=3_000_000,
            max_listings_per_fetch=50,
            max_retries=0,
            notes=(
                "Himalayas public API permits app display with attribution, unchanged applicationLink and expiry removal. Read-only query API; Adzuna credentials and applicable usage rights required. "
                "Remotive requires explicit enabling, attribution/link back, ungated listing access, "
                "and at most four uncached requests/day; its listings are delayed 24 hours. "
                "Aggregator links are not verified original employer links."
            ),
        ),
        "greenhouse": SourcePolicy(
            source_id="greenhouse",
            provider_name="Greenhouse Job Board API",
            permitted=True,
            status="configured" if gh_boards else "pending_configuration",
            access_route="https://boards-api.greenhouse.io/v1/boards/{board_token}/jobs?content=true",
            http_method="GET",
            submission_endpoint_excluded=True,
            approved_hosts=(
                "boards-api.greenhouse.io",
                "boards.greenhouse.io",
                "job-boards.greenhouse.io",
            ),
            configured_targets=gh_boards,
            timeout_seconds=10.0,
            max_response_bytes=5 * 1024 * 1024,
            max_listings_per_fetch=200,
            max_retries=2,
            notes=(
                "Documented unauthenticated read-only GET endpoint for published job boards. "
                "Application submission POST endpoints are excluded. "
                "Requires explicit employer board_token configuration via INTERNIQ_GREENHOUSE_BOARDS or run config."
            ),
        ),
        "lever": SourcePolicy(
            source_id="lever",
            provider_name="Lever Postings API",
            permitted=True,
            status="configured" if lever_sites else "pending_configuration",
            access_route="https://api.lever.co/v0/postings/{site}?mode=json",
            http_method="GET",
            submission_endpoint_excluded=True,
            approved_hosts=(
                "api.lever.co",
                "api.eu.lever.co",
                "jobs.lever.co",
                "jobs.eu.lever.co",
            ),
            configured_targets=lever_sites,
            timeout_seconds=10.0,
            max_response_bytes=5 * 1024 * 1024,
            max_listings_per_fetch=200,
            max_retries=2,
            notes=(
                "Documented public read-only GET postings endpoint for an employer's configured Lever site. "
                "Requires explicit site slug configuration via INTERNIQ_LEVER_SITES or run config."
            ),
        ),
        "manual_csv": SourcePolicy(
            source_id="manual_csv",
            provider_name="User-Supplied CSV Import",
            permitted=True,
            status="fallback_ready",
            access_route="local://csv_upload",
            http_method="LOCAL_FILE",
            submission_endpoint_excluded=True,
            max_response_bytes=512_000,
            max_listings_per_fetch=200,
            max_retries=0,
            notes="Controlled offline/CSV fallback active whenever live employer targets are pending.",
        ),
        "user_url": SourcePolicy(
            source_id="user_url",
            provider_name="User-Supplied Public HTTPS URL",
            permitted=True,
            status="fallback_ready",
            access_route="https://{approved_host}/{path}",
            http_method="GET",
            submission_endpoint_excluded=True,
            max_response_bytes=2 * 1024 * 1024,
            max_listings_per_fetch=1,
            max_retries=1,
            notes="Subject to strict SSRF validation, approved-host allowlist, fail-closed DNS, and streaming caps.",
        ),
        "aicte": SourcePolicy(
            source_id="aicte",
            provider_name="AICTE National Internship Portal",
            permitted=False,
            status="not_authorized",
            access_route="none",
            http_method="NONE",
            submission_endpoint_excluded=True,
            approved_hosts=(),
            configured_targets=(),
            max_listings_per_fetch=0,
            max_retries=0,
            notes=(
                "AICTE access is NOT assumed. Portal terms prohibit unauthorized access and automated "
                "collection without explicit institutional API authorization."
            ),
        ),
    }


def is_target_permitted(
    source_id: str, target_identifier: str
) -> tuple[bool, str | None]:
    """
    Validates source authorization and target slug before performing any network fetch.
    When INTERNIQ_STRICT_SOURCE_TARGETS=true and targets are configured in env, rejects
    unlisted board tokens / site slugs.
    """
    register = get_source_register()
    policy = register.get(source_id.lower().strip())
    if policy is None:
        return False, f"Unknown source '{source_id}' is not in the source register."
    if not policy.permitted:
        return (
            False,
            policy.notes
            or f"Source '{source_id}' is not authorized for automated access.",
        )

    try:
        cleaned = validate_source_slug(target_identifier)
    except ValueError as exc:
        return False, str(exc)

    strict_mode = os.environ.get("INTERNIQ_STRICT_SOURCE_TARGETS", "").lower() in (
        "1",
        "true",
        "yes",
    )
    if (
        strict_mode
        and policy.configured_targets
        and cleaned not in policy.configured_targets
    ):
        return (
            False,
            f"Target '{cleaned}' for '{source_id}' is not in configured targets {policy.configured_targets}.",
        )
    return True, None


def get_source_readiness_summary() -> dict[str, Any]:
    """
    Reports live-connector configuration status, exact configured targets, and CSV fallback readiness.
    """
    register = get_source_register()
    gh = register["greenhouse"]
    lev = register["lever"]
    configured_live = [
        p.source_id for p in (gh, lev) if p.permitted and len(p.configured_targets) > 0
    ]
    return {
        "live_connectors_configured": configured_live,
        "live_connectors_count": len(configured_live),
        "live_source_requirement_met": len(configured_live) >= 2,
        "live_source_status": "ready"
        if len(configured_live) >= 2
        else "pending_configuration",
        "csv_fallback_active": True,
        "aicte_assumed": False,
        "aicte_permitted": register["aicte"].permitted,
        "sources": {
            sid: {
                "permitted": policy.permitted,
                "status": policy.status,
                "access_route": policy.access_route,
                "configured_targets": list(policy.configured_targets),
                "timeout_seconds": policy.timeout_seconds,
                "max_response_bytes": policy.max_response_bytes,
                "max_listings_per_fetch": policy.max_listings_per_fetch,
            }
            for sid, policy in register.items()
        },
    }
