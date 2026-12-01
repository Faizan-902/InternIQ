"""
Greenhouse Job Board API Connector
Owner: Sadiqua Parween (Team HumanBot)
Specification: Technical Report Section 2.1, Section 6.1, Table 5, Table 8

Uses Greenhouse's documented, unauthenticated public read endpoints:
GET https://boards-api.greenhouse.io/v1/boards/{board_token}/jobs?content=true

Guarantees:
- Read-only GET operations.
- Application submission endpoints (POST) are strictly omitted.
- Validates target slug against source authorization policy before network egress.
- Enforces response byte limits and listing count caps.
- HTML content is safely stripped to plain text.
- Outputs strongly typed Pydantic Listing objects with full provenance.
"""

import hashlib
import html
import json
import re
from datetime import datetime

import httpx

from tools.fetchers.sources import get_source_register, is_target_permitted
from tools.fetchers.url_safety import safe_stream_get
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


def detect_work_mode(text: str, location: str) -> WorkMode:
    combined = f"{text} {location}".lower()
    if "remote" in combined:
        return WorkMode.REMOTE
    if "hybrid" in combined:
        return WorkMode.HYBRID
    if "on-site" in combined or "onsite" in combined or "in-office" in combined:
        return WorkMode.ON_SITE
    return WorkMode.UNKNOWN


class GreenhouseConnector:
    """
    Authorized read connector for employer Greenhouse job boards.
    """
    BASE_URL = "https://boards-api.greenhouse.io/v1/boards"

    def __init__(self, timeout: float = 10.0, max_bytes: int | None = None, max_listings: int | None = None):
        policy = get_source_register()["greenhouse"]
        self.timeout = timeout
        self.max_bytes = max_bytes if max_bytes is not None else policy.max_response_bytes
        self.max_listings = max_listings if max_listings is not None else policy.max_listings_per_fetch

    def fetch_board_jobs(
        self,
        board_token: str,
        organization_name: str | None = None,
        client: httpx.Client | None = None,
    ) -> list[Listing]:
        """
        Fetches published job postings from an employer's Greenhouse board.
        """
        permitted, reason = is_target_permitted("greenhouse", board_token)
        if not permitted:
            return []

        url = f"{self.BASE_URL}/{board_token.strip()}/jobs?content=true"
        org = organization_name or board_token.strip().capitalize()

        try:
            if client is not None:
                response = client.get(url, timeout=self.timeout)
                response.raise_for_status()
                if len(response.content) > self.max_bytes:
                    return []
                data = response.json()
            else:
                safe_resp, err = safe_stream_get(
                    url,
                    timeout=self.timeout,
                    max_bytes=self.max_bytes,
                    approved_hosts=("boards-api.greenhouse.io",),
                    allowed_mime_prefixes=("application/json",),
                )
                if safe_resp is None:
                    return []
                data = json.loads(safe_resp.text)
        except Exception:
            return []

        if not isinstance(data, dict):
            return []

        jobs_data = data.get("jobs", [])
        if not isinstance(jobs_data, list):
            return []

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
            canonical_url = str(job.get("absolute_url") or f"https://boards.greenhouse.io/{board_token.strip()}/jobs/{job_id}")

            content_hash = hashlib.sha256(f"{title}|{org}|{plain_desc[:200]}".encode()).hexdigest()

            listing = Listing(
                listing_id=f"gh_{board_token.strip()}_{job_id}",
                source_id="greenhouse",
                source_record_id=job_id,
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
            )
            listings.append(listing)

        return listings
