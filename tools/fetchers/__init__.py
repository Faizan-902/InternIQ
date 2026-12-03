"""
Data Ingestion and Authorized Source Connectors
Owner: Sadiqua Parween (Team HumanBot)
Specification: Technical Report Section 2.1, Section 6.1, Table 5, Table 8

Implements tool contract for:
- `normalize_dedupe`: Deduplicates listings preserving canonical URLs & content hashes.
- `import_csv`: Parses structured opportunity CSV files.
- `fetch_opportunities`: High-level dispatcher for Greenhouse, Lever, and CSV sources.
- `import_url_opportunity`: Safe user-supplied URL fetcher with SSRF defense.
"""

import csv
import hashlib
import io
from datetime import datetime
from typing import Any, Dict, List, Optional

from tools.fetchers.errors import (
    NON_RETRYABLE_ERROR_KINDS,
    TRANSIENT_ERROR_KINDS,
    ConnectorError,
    ConnectorErrorKind,
    ConnectorResult,
)
from tools.fetchers.greenhouse import (
    GreenhouseConnector,
    detect_work_mode,
    strip_html_tags,
)
from tools.fetchers.lever import LeverConnector
from tools.fetchers.application_url import is_public_https_reference
from tools.fetchers.sources import (
    SourcePolicy,
    get_source_readiness_summary,
    get_source_register,
    is_target_permitted,
    validate_source_slug,
)
from tools.fetchers.url_import import import_url_opportunity, import_url_result
from tools.fetchers.url_safety import is_ip_blocked, validate_safe_url
from tools.schemas import Listing, WorkMode


def normalize_dedupe(raw_listings: list[Listing]) -> list[Listing]:
    """
    Deduplicates listings across sources using content hash, canonical URLs,
    and source record IDs. Preserves provenance links.
    """
    seen_hashes = set()
    seen_urls = set()
    deduped = []
    
    for item in raw_listings:
        # Compute content hash if empty
        if not item.content_hash:
            normalized_text = f"{item.title.strip().lower()}|{item.organization.strip().lower()}|{item.description[:200].strip().lower()}"
            item.content_hash = hashlib.sha256(normalized_text.encode("utf-8")).hexdigest()
            
        canonical = item.canonical_url.strip().lower()
        if item.content_hash in seen_hashes or (canonical and canonical in seen_urls):
            continue
            
        seen_hashes.add(item.content_hash)
        if canonical:
            seen_urls.add(canonical)
        deduped.append(item)
        
    return deduped


def import_csv(file_content: str, source_id: str = "manual_csv") -> list[Listing]:
    """
    Parses a CSV stream of job opportunities into validated Listing objects.
    """
    reader = csv.DictReader(io.StringIO(file_content))
    listings = []
    
    for idx, row in enumerate(reader):
        title = row.get("title", "").strip()
        org = row.get("organization", row.get("company", "")).strip()
        desc = row.get("description", "").strip()
        url = (row.get("canonical_url") or row.get("url") or "").strip()
        
        if not title or not is_public_https_reference(url):
            continue
            
        req_skills_raw = row.get("required_skills", "")
        req_skills = [s.strip() for s in req_skills_raw.replace(";", ",").split(",") if s.strip()]
        
        pref_skills_raw = row.get("preferred_skills", "")
        pref_skills = [s.strip() for s in pref_skills_raw.replace(";", ",").split(",") if s.strip()]
        
        locations_raw = row.get("locations", row.get("location", ""))
        locations = [l.strip() for l in locations_raw.replace(";", ",").split(",") if l.strip()]
        
        # Parse years
        years_raw = row.get("eligible_years", "")
        eligible_years = []
        if years_raw:
            for y in years_raw.replace(";", ",").split(","):
                try:
                    eligible_years.append(int(y.strip()))
                except ValueError:
                    pass
                    
        # Parse GPA
        min_gpa = None
        if row.get("min_gpa"):
            try:
                min_gpa = float(row.get("min_gpa"))
            except ValueError:
                pass
                
        # Parse stipend
        stipend = None
        if row.get("stipend"):
            try:
                stipend = float(row.get("stipend"))
            except ValueError:
                pass

        work_mode_str = row.get("work_mode", "unknown").lower().replace("-", "_")
        try:
            work_mode = WorkMode(work_mode_str)
        except ValueError:
            work_mode = WorkMode.UNKNOWN

        content_hash = hashlib.sha256(f"{title}|{org}|{desc[:200]}".encode()).hexdigest()

        listing = Listing(
            listing_id=row.get("listing_id", f"{source_id}_{idx}_{content_hash[:8]}"),
            source_id=source_id,
            source_record_id=row.get("source_record_id", str(idx)),
            canonical_url=url,
            title=title,
            organization=org,
            description=desc,
            locations=locations,
            work_mode=work_mode,
            start_date=row.get("start_date"),
            deadline=row.get("deadline"),
            eligibility_text=row.get("eligibility_text"),
            min_gpa=min_gpa,
            eligible_branches=[b.strip() for b in row.get("eligible_branches", "").replace(";", ",").split(",") if b.strip()],
            eligible_years=eligible_years,
            required_skills=req_skills,
            preferred_skills=pref_skills,
            stipend=stipend,
            currency=row.get("currency", "INR"),
            retrieved_at=datetime.utcnow(),
            content_hash=content_hash,
        )
        listings.append(listing)
        
    return normalize_dedupe(listings)


def fetch_opportunities_result(
    source_id: str,
    target_identifier: str | None = None,
    csv_content: str | None = None,
    timeout: float = 10.0,
) -> ConnectorResult:
    """
    High-level dispatcher returning a typed ConnectorResult distinguishing
    ok, empty_feed, access_denied, rate_limited, timeout, and malformed_response.
    """
    source_lower = source_id.lower().strip()
    if source_lower == "aicte":
        return ConnectorResult(
            source_id="aicte",
            target_identifier=target_identifier,
            status="error",
            error_kind=ConnectorErrorKind.ACCESS_DENIED,
            error_message="AICTE portal is not authorized for automated collection.",
            retryable=False,
            attempts=0,
        )

    if source_lower == "greenhouse":
        targets = [target_identifier] if target_identifier else list(get_source_register()["greenhouse"].configured_targets)
        if not targets:
            return ConnectorResult(
                source_id="greenhouse",
                status="empty",
                error_kind=ConnectorErrorKind.EMPTY_FEED,
                error_message="No Greenhouse board tokens configured.",
                attempts=0,
            )
        connector = GreenhouseConnector(timeout=timeout)
        all_listings: list[Listing] = []
        last_error: ConnectorResult | None = None
        total_attempts = 0
        for target in targets:
            res = connector.fetch_board_result(board_token=target)
            total_attempts += res.attempts
            if res.status == "error":
                last_error = res
            else:
                all_listings.extend(res.listings)
        deduped = normalize_dedupe(all_listings)
        if deduped:
            return ConnectorResult(
                source_id="greenhouse",
                target_identifier=",".join(targets),
                status="ok",
                listings=deduped,
                status_code=200,
                attempts=total_attempts,
            )
        if last_error is not None:
            return last_error
        return ConnectorResult(
            source_id="greenhouse",
            target_identifier=",".join(targets),
            status="empty",
            listings=[],
            error_kind=ConnectorErrorKind.EMPTY_FEED,
            error_message="Greenhouse feed returned 0 postings.",
            status_code=200,
            attempts=total_attempts,
        )

    if source_lower == "lever":
        targets = [target_identifier] if target_identifier else list(get_source_register()["lever"].configured_targets)
        if not targets:
            return ConnectorResult(
                source_id="lever",
                status="empty",
                error_kind=ConnectorErrorKind.EMPTY_FEED,
                error_message="No Lever site identifiers configured.",
                attempts=0,
            )
        connector = LeverConnector(timeout=timeout)
        all_listings = []
        last_error = None
        total_attempts = 0
        for target in targets:
            res = connector.fetch_site_result(site=target)
            total_attempts += res.attempts
            if res.status == "error":
                last_error = res
            else:
                all_listings.extend(res.listings)
        deduped = normalize_dedupe(all_listings)
        if deduped:
            return ConnectorResult(
                source_id="lever",
                target_identifier=",".join(targets),
                status="ok",
                listings=deduped,
                status_code=200,
                attempts=total_attempts,
            )
        if last_error is not None:
            return last_error
        return ConnectorResult(
            source_id="lever",
            target_identifier=",".join(targets),
            status="empty",
            listings=[],
            error_kind=ConnectorErrorKind.EMPTY_FEED,
            error_message="Lever feed returned 0 postings.",
            status_code=200,
            attempts=total_attempts,
        )

    if source_lower in ("csv", "manual_csv"):
        if not csv_content or not csv_content.strip():
            return ConnectorResult(
                source_id=source_lower,
                status="empty",
                error_kind=ConnectorErrorKind.EMPTY_FEED,
                error_message="No CSV content supplied.",
                attempts=0,
            )
        listings = import_csv(csv_content, source_id=source_id)
        return ConnectorResult(
            source_id=source_lower,
            status="ok" if listings else "empty",
            listings=listings,
            error_kind=None if listings else ConnectorErrorKind.EMPTY_FEED,
            error_message=None if listings else "CSV contained 0 valid listings.",
            attempts=1,
        )

    return ConnectorResult(
        source_id=source_lower,
        status="error",
        error_kind=ConnectorErrorKind.ACCESS_DENIED,
        error_message=f"Source '{source_id}' is unsupported or unauthorized.",
        retryable=False,
        attempts=0,
    )


def fetch_opportunities(
    source_id: str,
    target_identifier: str | None = None,
    csv_content: str | None = None,
    timeout: float = 10.0,
    raise_on_error: bool = False,
) -> list[Listing]:
    """
    High-level dispatcher for data ingestion.
    Supports permitted live connectors (greenhouse, lever) and controlled CSV fallback.
    Explicitly refuses unauthorized sources such as AICTE.
    """
    result = fetch_opportunities_result(
        source_id=source_id,
        target_identifier=target_identifier,
        csv_content=csv_content,
        timeout=timeout,
    )
    if result.status == "error" and raise_on_error:
        raise ConnectorError(
            result.error_kind or ConnectorErrorKind.UPSTREAM_ERROR,
            result.error_message or f"Connector '{source_id}' failed.",
            source_id=source_id,
            status_code=result.status_code,
            retryable=result.retryable,
            attempts=result.attempts,
        )
    return result.listings


__all__ = [
    "ConnectorError",
    "ConnectorErrorKind",
    "ConnectorResult",
    "GreenhouseConnector",
    "LeverConnector",
    "NON_RETRYABLE_ERROR_KINDS",
    "SourcePolicy",
    "TRANSIENT_ERROR_KINDS",
    "detect_work_mode",
    "fetch_opportunities",
    "fetch_opportunities_result",
    "get_source_readiness_summary",
    "get_source_register",
    "import_csv",
    "import_url_opportunity",
    "import_url_result",
    "is_ip_blocked",
    "is_target_permitted",
    "normalize_dedupe",
    "strip_html_tags",
    "validate_safe_url",
    "validate_source_slug",
]
