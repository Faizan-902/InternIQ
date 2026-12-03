"""Himalayas public query API. https://himalayas.app/api and /terms.

Keep applicationLink unchanged, attribute every result, remove expired jobs,
and use public role/location terms only.
"""
from __future__ import annotations

import hashlib
import json
import re
import time
from datetime import UTC, datetime

from tools.fetchers.application_url import is_public_https_reference
from tools.fetchers.errors import ConnectorError
from tools.fetchers.greenhouse import strip_html_tags
from tools.fetchers.url_safety import safe_stream_get_typed
from tools.schemas import Listing, WorkMode

EXPIRY_PREFIX = "Himalayas feed expiry: "


def unexpired(listing: Listing) -> bool:
    for value in listing.source_evidence:
        if value.startswith(EXPIRY_PREFIX):
            try:
                return float(value.removeprefix(EXPIRY_PREFIX)) > time.time()
            except ValueError:
                return False
    return False


def search_himalayas(request, *, client=None, cache=None):
    from tools.fetchers.job_search import QueryCache, SearchResult
    from urllib.parse import urlencode

    result = SearchResult(provider="himalayas", query=request.query, status="empty",
        attribution="Himalayas", freshness_notice="Himalayas feed expiry is not an employer application deadline.")
    owned_cache = cache is None
    cache = cache or QueryCache()
    key = hashlib.sha256(("himalayas-v1:" + request.model_dump_json()).encode()).hexdigest()
    try:
        hit = cache.load(key)
        if hit:
            return hit.model_copy(update={"cached": True, "query": request.query,
                "listings": [item for item in hit.listings if unexpired(item)]})
        if not cache.reserve("himalayas", 100, 2):
            return result.model_copy(update={"status": "rate_limited", "reason": "Source request budget reached."})
        # Location and employment type have their own API parameters.
        query = re.sub(r"\b(?:remote|bengaluru|bangalore|india|internship|intern)\b", "", request.query, flags=re.I)
        query = re.sub(r"\bsde\b", "software", query, flags=re.I)
        query = " ".join(query.replace("/", " ").split()) or "software"
        params = urlencode({"q": query[:160], "country": request.country, "employment_type": "Intern",
                            "ai_training": "hide", "sort": "recent", "page": 1})
        response = safe_stream_get_typed("https://himalayas.app/jobs/api/search?" + params,
            source_id="job_search", approved_hosts=("himalayas.app",), timeout=12,
            max_bytes=3_000_000, allowed_mime_prefixes=("application/json",), client=client)
        payload = json.loads(response.text)
        if not isinstance(payload, dict) or not isinstance(payload.get("jobs"), list):
            raise ValueError("Invalid job response")
        listings = []
        for record in payload["jobs"][: min(request.limit, 20)]:
            if not isinstance(record, dict) or record.get("employmentType") != "Intern":
                continue
            title, company, guid, url = (record.get(key) for key in ("title", "companyName", "guid", "applicationLink"))
            if not all(isinstance(value, str) and value.strip() for value in (title, company, guid, url)):
                continue
            if not is_public_https_reference(url) or not guid.startswith("https://himalayas.app/companies/"):
                continue
            expiry = record.get("expiryDate")
            if isinstance(expiry, bool) or not isinstance(expiry, (int, float)) or not time.time() < expiry < 253402300799:
                continue
            countries, zones = record.get("locationRestrictions", []), record.get("timezoneRestrictions", [])
            if not isinstance(countries, list) or not isinstance(zones, list):
                continue
            # Country search includes worldwide jobs. Preserve explicit boundaries.
            if request.country == "in" and (countries and "India" not in countries or zones and 5.5 not in zones):
                continue
            location = "Remote - India" if request.country == "in" else "Worldwide" if not countries and not zones else "Remote: " + ", ".join(map(str, countries or ["timezone restricted"]))
            description = strip_html_tags(str(record.get("description", "")))
            listings.append(Listing(listing_id="himalayas_" + hashlib.sha256(guid.encode()).hexdigest()[:24],
                source_id="himalayas", source_record_id=hashlib.sha256(guid.encode()).hexdigest(), canonical_url=url, title=title, organization=company,
                description=description[:64000], locations=[location], work_mode=WorkMode.REMOTE,
                deadline=None, retrieved_at=datetime.now(UTC),
                source_evidence=["Himalayas", "Himalayas source: " + guid, EXPIRY_PREFIX + str(expiry),
                    "Published as Intern; remote availability checked against country and timezone restrictions.",
                    "Source country restrictions: " + ", ".join(map(str, countries or ["Worldwide"]))]))
        result = result.model_copy(update={"status": "ok" if listings else "empty", "listings": listings})
        cache.store(key, result)
        return result
    except (ConnectorError, ValueError, TypeError):
        return result.model_copy(update={"status": "error", "reason": "Himalayas request or response validation failed."})
    finally:
        if owned_cache:
            cache.close()
