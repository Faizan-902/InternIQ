"""
Lever Postings API Connector
Owner: Sadiqua Parween (Team HumanBot)
Specification: Technical Report Section 2.1, Section 6.1, Table 5, Table 8

Uses Lever's documented, unauthenticated public read endpoints:
GET https://api.lever.co/v0/postings/{site}

Guarantees:
- Read-only GET operations.
- Application submission endpoints (POST) are strictly omitted.
- Validates target slug against source authorization policy before network egress.
- Enforces response byte limits and listing count caps.
- Normalizes work mode and plain-text descriptions.
- Outputs strongly typed Pydantic Listing objects with full provenance.
"""

import hashlib
import json
from datetime import datetime

import httpx

from tools.fetchers.greenhouse import detect_work_mode, strip_html_tags
from tools.fetchers.sources import get_source_register, is_target_permitted
from tools.fetchers.url_safety import safe_stream_get
from tools.schemas import Listing


class LeverConnector:
    """
    Authorized read connector for employer Lever postings.
    """
    BASE_URL = "https://api.lever.co/v0/postings"

    def __init__(self, timeout: float = 10.0, max_bytes: int | None = None, max_listings: int | None = None):
        policy = get_source_register()["lever"]
        self.timeout = timeout
        self.max_bytes = max_bytes if max_bytes is not None else policy.max_response_bytes
        self.max_listings = max_listings if max_listings is not None else policy.max_listings_per_fetch

    def fetch_site_postings(
        self,
        site: str,
        organization_name: str | None = None,
        client: httpx.Client | None = None,
    ) -> list[Listing]:
        """
        Fetches published postings from an employer's Lever site.
        """
        permitted, reason = is_target_permitted("lever", site)
        if not permitted:
            return []

        clean_site = site.strip()
        url = f"{self.BASE_URL}/{clean_site}?mode=json"
        org = organization_name or clean_site.capitalize()

        try:
            if client is not None:
                response = client.get(url, timeout=self.timeout)
                response.raise_for_status()
                if len(response.content) > self.max_bytes:
                    return []
                postings_data = response.json()
            else:
                safe_resp, err = safe_stream_get(
                    url,
                    timeout=self.timeout,
                    max_bytes=self.max_bytes,
                    approved_hosts=("api.lever.co", "api.eu.lever.co"),
                    allowed_mime_prefixes=("application/json",),
                )
                if safe_resp is None:
                    return []
                postings_data = json.loads(safe_resp.text)
        except Exception:
            return []

        if not isinstance(postings_data, list):
            return []

        listings: list[Listing] = []
        retrieved_at = datetime.utcnow()

        for posting in postings_data[: self.max_listings]:
            if not isinstance(posting, dict):
                continue
            posting_id = str(posting.get("id", ""))
            title = str(posting.get("text", "")).strip()
            if not title or not posting_id:
                continue

            plain_desc = str(posting.get("descriptionPlain", "") or "")
            if not plain_desc and posting.get("description"):
                plain_desc = strip_html_tags(str(posting["description"]))

            categories = posting.get("categories", {})
            loc_name = str(categories.get("location", "") or "") if isinstance(categories, dict) else ""
            locations = [loc_name.strip()] if loc_name.strip() else []

            commitment = str(categories.get("commitment", "") or "") if isinstance(categories, dict) else ""
            work_mode = detect_work_mode(f"{plain_desc} {commitment}", loc_name)
            canonical_url = str(posting.get("hostedUrl") or f"https://jobs.lever.co/{clean_site}/{posting_id}")

            content_hash = hashlib.sha256(f"{title}|{org}|{plain_desc[:200]}".encode()).hexdigest()

            listing = Listing(
                listing_id=f"lever_{clean_site}_{posting_id}",
                source_id="lever",
                source_record_id=posting_id,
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
