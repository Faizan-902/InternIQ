"""Bind packet review to a public ATS snapshot; never infer closure from failures.

Read contracts: https://docs.greenhouse.io/job-board.html#retrieve-a-job
https://github.com/lever/postings-api#get-a-specific-job-posting
No submitted applicant data, generated content or profile enters these GET calls.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
from dataclasses import dataclass
from datetime import UTC, datetime
from html.parser import HTMLParser
from typing import Literal
from urllib.parse import parse_qs, urlparse

from pydantic import BaseModel, Field

from tools.fetchers.application_url import (
    AGGREGATOR_HOSTS,
    is_aggregator_host,
    is_public_https_reference,
    resolve_aggregator_to_original_url,
)
from tools.fetchers.errors import ConnectorError, run_with_bounded_retry
from tools.fetchers.greenhouse import explicit_application_deadline, strip_html_tags
from tools.fetchers.lever import posting_description
from tools.fetchers.sources import get_source_register, is_target_permitted
from tools.fetchers.url_safety import safe_stream_get_typed
from tools.schemas import Listing


@dataclass(frozen=True)
class AtsReference:
    provider: str
    tenant: str
    record_id: str
    api_url: str
    custom_host: str | None = None


class SourceFreshness(BaseModel):
    status: Literal["matched", "changed", "unknown", "manual_unverified"]
    reason: str
    checked_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    provider: str | None = None
    record_id: str | None = None
    digest: str | None = Field(None, pattern=r"^[a-f0-9]{64}$")
    employer_identity_verified: Literal[False] = False
    domain_binding_verified: bool = False
    resolved_canonical_url: str | None = None
    domain_verification_evidence: list[str] = Field(default_factory=list)


def _custom_greenhouse_domains() -> dict[str, str]:
    raw = os.getenv("INTERNIQ_GREENHOUSE_CUSTOM_DOMAINS", "").strip()
    if not raw:
        return {}
    mapping: dict[str, str] = {}
    for entry in raw.split(","):
        if "=" not in entry:
            continue
        host, tenant = entry.split("=", 1)
        clean_host = host.strip().lower().lstrip(".")
        clean_tenant = tenant.strip()
        if clean_host and re.fullmatch(r"[a-zA-Z0-9_-]{1,80}", clean_tenant):
            mapping[clean_host] = clean_tenant
    return mapping


def _extract_tenant_hint(listing_id: str | None) -> str | None:
    if not listing_id:
        return None
    match = re.fullmatch(r"gh_([a-zA-Z0-9_-]{1,80})_\d{1,20}", listing_id.strip())
    return match.group(1) if match else None


def resolve_ats_reference(
    value: str,
    *,
    listing_id: str | None = None,
    custom_domains: dict[str, str] | None = None,
) -> AtsReference | None:
    if not is_public_https_reference(value):
        return None
    parsed = urlparse(value)
    hostname = (parsed.hostname or "").lower().rstrip(".")
    parts = parsed.path.strip("/").split("/") if parsed.path.strip("/") else []
    tenant = parts[0] if parts else ""
    if hostname in {"boards.greenhouse.io", "job-boards.greenhouse.io"}:
        if (
            tenant
            and re.fullmatch(r"[a-zA-Z0-9_-]{1,80}", tenant)
            and len(parts) == 3
            and parts[1] == "jobs"
            and re.fullmatch(r"\d{1,20}", parts[2])
        ):
            return AtsReference(
                "greenhouse",
                tenant,
                parts[2],
                f"https://boards-api.greenhouse.io/v1/boards/{tenant}/jobs/{parts[2]}",
            )
        return None
    if hostname in {"jobs.lever.co", "jobs.eu.lever.co"}:
        if (
            tenant
            and re.fullmatch(r"[a-zA-Z0-9_-]{1,80}", tenant)
            and (len(parts) == 2 or (len(parts) == 3 and parts[2] == "apply"))
            and re.fullmatch(r"[a-f\d]{8}(?:-[a-f\d]{4}){3}-[a-f\d]{12}", parts[1], re.IGNORECASE)
        ):
            host = "api.eu.lever.co" if hostname == "jobs.eu.lever.co" else "api.lever.co"
            return AtsReference(
                "lever",
                tenant,
                parts[1],
                f"https://{host}/v0/postings/{tenant}/{parts[1]}?mode=json",
            )
        return None

    gh_jid_vals = parse_qs(parsed.query).get("gh_jid", [])
    gh_jid = gh_jid_vals[0].strip() if gh_jid_vals else ""
    if gh_jid and re.fullmatch(r"\d{1,20}", gh_jid):
        domains = custom_domains if custom_domains is not None else _custom_greenhouse_domains()
        mapped_tenant = domains.get(hostname) or _extract_tenant_hint(listing_id)
        if mapped_tenant and re.fullmatch(r"[a-zA-Z0-9_-]{1,80}", mapped_tenant):
            return AtsReference(
                "greenhouse",
                mapped_tenant,
                gh_jid,
                f"https://boards-api.greenhouse.io/v1/boards/{mapped_tenant}/jobs/{gh_jid}",
                custom_host=hostname,
            )
    return None


def verify_custom_greenhouse_domain(
    custom_url: str,
    tenant: str,
    record_id: str,
    *,
    client=None,
    resolve_fn=None,
    sleep_fn=None,
) -> tuple[bool, str, str]:
    """Verify two-way binding from Greenhouse API -> custom HTTPS host -> Greenhouse embed/token."""
    if not is_public_https_reference(custom_url):
        return False, "Custom application URL is not a valid public HTTPS reference.", ""
    custom_host = (urlparse(custom_url).hostname or "").lower().rstrip(".")
    if not custom_host:
        return False, "Custom application URL lacks a hostname.", ""

    def fetch_custom():
        return safe_stream_get_typed(
            custom_url,
            source_id="greenhouse",
            client=client,
            resolve_fn=resolve_fn,
            approved_hosts=(custom_host,),
            timeout=3.5,
            max_bytes=256_000,
            max_redirects=2,
            allowed_mime_prefixes=("text/html", "application/xhtml+xml", "text/plain"),
        )

    try:
        kwargs = {"sleep_fn": sleep_fn} if sleep_fn else {}
        resp, _ = run_with_bounded_retry(fetch_custom, max_retries=1, backoff_base=0.2, **kwargs)
    except ConnectorError as exc:
        return False, f"Custom domain check failed for '{custom_host}': {exc.message}", custom_host

    if resp.status_code != 200:
        return False, f"Custom domain '{custom_host}' returned HTTP {resp.status_code}.", custom_host

    final_host = (urlparse(resp.final_url).hostname or "").lower().rstrip(".")
    if final_host != custom_host:
        return False, "Careers-page corroboration redirected to a different host.", final_host
    class BacklinkParser(HTMLParser):
        matched = False
        def handle_starttag(self, tag, attrs):
            if tag not in {"a", "iframe", "script", "link"}:
                return
            for key, value in attrs:
                if key not in {"href", "src"} or not value or not is_public_https_reference(value):
                    continue
                link = urlparse(value)
                query = parse_qs(link.query)
                if link.hostname in {"boards.greenhouse.io", "job-boards.greenhouse.io"} and (link.path == f"/{tenant}/jobs/{record_id}" or (link.path == "/embed/job_app" and query.get("for") == [tenant] and query.get("token") == [record_id])):
                    self.matched = True
                if link.hostname == "boards-api.greenhouse.io" and link.path == f"/v1/boards/{tenant}/jobs/{record_id}":
                    self.matched = True
    parser = BacklinkParser()
    parser.feed(resp.text)
    has_embed = parser.matched
    if not has_embed:
        return (
            False,
            f"Custom host '{final_host}' did not positively reference Greenhouse board '{tenant}' or posting '{record_id}'.",
            final_host,
        )
    return (
        True,
        f"Corroborated public posting backlink on HTTPS host '{final_host}' (pinned IP {resp.bound_ip}).",
        final_host,
    )


def _normalized(value: str) -> str:
    return re.sub(r"\s*/\s*", " / ", " ".join(strip_html_tags(value).split())).casefold()


def check_source_freshness(listing: Listing, *, expected_digest: str | None = None, client=None, resolve_fn=None, sleep_fn=None) -> SourceFreshness:
    if listing.source_id == "himalayas":
        from tools.fetchers.himalayas import unexpired
        return SourceFreshness(status="unknown", reason=(
            "Himalayas feed listing is unexpired; original employer availability remains unverified."
            if unexpired(listing) else "Himalayas feed listing expired or has no valid expiry evidence."
        ))
    target_url = listing.canonical_url
    resolved_evidence: list[str] = []
    reference = resolve_ats_reference(target_url, listing_id=listing.listing_id)
    if reference is None and is_public_https_reference(target_url):
        host = (urlparse(target_url).hostname or "").lower().rstrip(".")
        if is_aggregator_host(host):
            policy = get_source_register()["job_search"]
            provider = os.getenv("JOB_SEARCH_PROVIDER", "adzuna")
            roots = tuple(root for root in AGGREGATOR_HOSTS if root.startswith("adzuna.")) if provider == "adzuna" else ("remotive.com",) if provider == "remotive" else ()
            allowed_host = any(host == root or host.endswith("." + root) for root in roots)
            if not policy.permitted or listing.source_id.lower() != provider or not allowed_host:
                return SourceFreshness(status="unknown", reason="Aggregator resolution requires the registered, authorized source provider configuration; no page was fetched.")
            resolution = resolve_aggregator_to_original_url(
                target_url, client=client, resolve_fn=resolve_fn
            )
            if resolution.resolved_url:
                target_url = resolution.resolved_url
                resolved_evidence.append(resolution.reason)
                reference = resolve_ats_reference(target_url, listing_id=listing.listing_id)
    explicit_source_binding = False
    if reference is None and listing.source_id.lower() == "greenhouse" and listing.source_target and re.fullmatch(r"\d{1,20}", listing.source_record_id) and is_public_https_reference(target_url):
        reference = AtsReference("greenhouse", listing.source_target, listing.source_record_id,
            f"https://boards-api.greenhouse.io/v1/boards/{listing.source_target}/jobs/{listing.source_record_id}")
        explicit_source_binding = True
    if reference is None:
        live = listing.source_id.lower() in {"greenhouse", "lever", "adzuna", "remotive"}
        return SourceFreshness(
            status="unknown" if live else "manual_unverified",
            resolved_canonical_url=target_url if resolved_evidence else None,
            domain_verification_evidence=resolved_evidence,
            reason=(
                resolved_evidence[0]
                if resolved_evidence
                else (
                    "No supported original ATS reference is available; live-source verification is pending."
                    if live
                    else "Manual source: live availability and employer identity have not been verified."
                )
            ),
        )
    base = {"provider": reference.provider, "record_id": reference.record_id}
    if listing.source_target and listing.source_target != reference.tenant:
        return SourceFreshness(**base, status="unknown", reason="Snapshot board/site does not match the ATS posting reference.")
    if listing.source_id.lower() in {"greenhouse", "lever"} and listing.source_id.lower() != reference.provider:
        return SourceFreshness(**base, status="unknown", reason="Snapshot source label and ATS provider do not match.")
    if listing.source_id.lower() not in {"adzuna", "remotive"} and str(listing.source_record_id).casefold() != reference.record_id.casefold():
        return SourceFreshness(**base, status="unknown", reason="Snapshot and ATS record identifiers do not match.")
    permitted, _ = is_target_permitted(reference.provider, reference.tenant)
    if not permitted:
        return SourceFreshness(**base, status="unknown", reason="Source target is not authorized for automated verification.")

    def fetch():
        return safe_stream_get_typed(reference.api_url, source_id=reference.provider,
            client=client, resolve_fn=resolve_fn, approved_hosts=(urlparse(reference.api_url).hostname,),
            timeout=3.5, max_bytes=256_000, max_redirects=0,
            allowed_mime_prefixes=("application/json",))

    try:
        kwargs = {"sleep_fn": sleep_fn} if sleep_fn else {}
        response, _ = run_with_bounded_retry(fetch, max_retries=1, backoff_base=0.25, **kwargs)
        def reject_constant(_):
            raise ValueError("Non-standard JSON number")
        payload = json.loads(response.text, parse_constant=reject_constant)
    except ConnectorError:
        return SourceFreshness(**base, status="unknown", reason="ATS verification failed or was unavailable; no closure was inferred.")
    except (ValueError, TypeError):
        return SourceFreshness(**base, status="unknown", reason="ATS response could not be validated.")
    if not isinstance(payload, dict) or isinstance(payload.get("id"), bool) or str(payload.get("id", "")).casefold() != reference.record_id.casefold():
        return SourceFreshness(**base, status="unknown", reason="ATS response did not contain the matching posting ID.")
    title = payload.get("title" if reference.provider == "greenhouse" else "text")
    body = payload.get("content") if reference.provider == "greenhouse" else posting_description(payload)
    canonical = payload.get("absolute_url" if reference.provider == "greenhouse" else "hostedUrl")
    if not isinstance(title, str) or not title.strip() or not isinstance(body, str) or not body.strip() or not is_public_https_reference(canonical):
        return SourceFreshness(**base, status="unknown", reason="ATS response lacked a title, description or safe source-returned HTTPS link.")
    if (explicit_source_binding or reference.custom_host) and canonical != target_url:
        return SourceFreshness(**base, status="changed", reason="The current source-returned application URL differs from the reviewed snapshot. Refresh discovery and review the new link.")
    returned = reference if explicit_source_binding else resolve_ats_reference(
        canonical,
        listing_id=listing.listing_id,
        custom_domains={
            ** _custom_greenhouse_domains(),
            **({(urlparse(canonical).hostname or "").lower(): reference.tenant} if reference.provider == "greenhouse" and reference.custom_host else {}),
        },
    )
    employer_verified = False
    domain_evidence = list(resolved_evidence)
    if returned is None:
        if reference.provider == "greenhouse":
            ok, msg, _verified_host = verify_custom_greenhouse_domain(
                canonical,
                reference.tenant,
                reference.record_id,
                client=client,
                resolve_fn=resolve_fn,
                sleep_fn=sleep_fn,
            )
            if not ok:
                return SourceFreshness(
                    **base,
                    status="changed",
                    resolved_canonical_url=canonical,
                    domain_verification_evidence=[*domain_evidence, msg],
                    reason=f"The current source returned a custom application link whose provenance check did not verify ({msg}).",
                )
            employer_verified = True
            domain_evidence.append(msg)
        else:
            return SourceFreshness(**base, status="unknown", reason="Source-returned link is not a supported Lever ATS posting.")
    elif (returned.provider, returned.tenant, returned.record_id.casefold()) != (reference.provider, reference.tenant, reference.record_id.casefold()):
        return SourceFreshness(**base, status="unknown", reason="Source-returned link belongs to a different posting.")
    elif reference.provider == "greenhouse" and returned.custom_host:
        ok, msg, _ = verify_custom_greenhouse_domain(
            canonical,
            reference.tenant,
            reference.record_id,
            client=client,
            resolve_fn=resolve_fn,
            sleep_fn=sleep_fn,
        )
        if not ok:
            return SourceFreshness(
                **base,
                status="changed",
                resolved_canonical_url=canonical,
                domain_verification_evidence=[*domain_evidence, msg],
                reason=f"Custom Greenhouse domain failed two-way binding verification ({msg}).",
            )
        employer_verified = True
        domain_evidence.append(msg)
    if reference.provider == "lever" and (not returned or urlparse(canonical).hostname != urlparse(target_url).hostname):
        return SourceFreshness(**base, status="unknown", reason="Lever hosted link did not match the requested region and record.")
    location_data = payload.get("location" if reference.provider == "greenhouse" else "categories")
    location = location_data.get("name" if reference.provider == "greenhouse" else "location", "") if isinstance(location_data, dict) else ""
    if not isinstance(location, str):
        return SourceFreshness(**base, status="unknown", reason="ATS location could not be validated.")
    if _normalized(title) != _normalized(listing.title) or _normalized(body) != _normalized(listing.description) or _normalized(location) != _normalized(" / ".join(listing.locations)):
        return SourceFreshness(**base, status="changed", reason="Current ATS title, full description or location differs from the reviewed snapshot. Refresh discovery and review a new packet.")
    deadline = payload.get("application_deadline")
    if deadline is not None:
        current_deadline = explicit_application_deadline(deadline)
        if current_deadline is None or not listing.deadline or current_deadline != listing.deadline[:10]:
            return SourceFreshness(**base, status="changed", reason="The current structured ATS deadline differs from the reviewed snapshot. Refresh discovery.")
    digest = hashlib.sha256(json.dumps(payload, sort_keys=True, ensure_ascii=True, separators=(",", ":")).encode()).hexdigest()
    if expected_digest and digest != expected_digest:
        return SourceFreshness(**base, status="changed", digest=digest, domain_binding_verified=employer_verified, resolved_canonical_url=canonical, domain_verification_evidence=domain_evidence, reason="The published source payload changed after packet preparation. Generate and review a new packet.")
    return SourceFreshness(
        **base,
        status="matched",
        digest=digest,
        domain_binding_verified=employer_verified,
        resolved_canonical_url=canonical if (employer_verified or resolved_evidence) else None,
        domain_verification_evidence=domain_evidence,
        reason=(
            f"Current public ATS snapshot and careers-page posting backlink corroborated; employer identity remains unverified ({canonical})."
            if employer_verified
            else "Current public ATS snapshot matches the reviewed listing; employer identity remains unverified."
        ),
    )
