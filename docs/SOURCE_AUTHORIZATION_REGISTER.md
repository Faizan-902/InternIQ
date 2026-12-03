# InternIQ Source Authorization & Access Register

**Owner:** Sadiqua Parween (Team HumanBot)

**Specification:** Technical Report Section 2.1, Section 6.1, FR-03


This register records the exact permitted access routes, configured targets, rate/size limits, provenance rules, and fallback status for InternIQ's discovery connectors (`tools/fetchers/sources.py`).

## 1. Live Connector Configuration & Limits

| Source ID | Provider | Access Route | Method | Limits | Provenance Preserved | Status |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| `greenhouse` | Greenhouse Job Board API | `https://boards-api.greenhouse.io/v1/boards/{board_token}/jobs?content=true` + optional `INTERNIQ_GREENHOUSE_CUSTOM_DOMAINS` exact posting corroboration (`?gh_jid=`) | Read-only `GET` (POST submission excluded) | Timeout `10s`, max response `5 MB`, max `200` listings/board, max `2` transient retries | `listing_id`, `source_id`, `source_record_id`, `canonical_url`, `retrieved_at`, `content_hash`, `domain_verification_evidence` | Configured via `INTERNIQ_GREENHOUSE_BOARDS` (or `pending_configuration` with CSV fallback); verified live on public `vercel` board |
| `lever` | Lever Postings API | `https://api.lever.co/v0/postings/{site}?mode=json` (`api.eu.lever.co` for EU) | Read-only `GET` (POST submission excluded) | Timeout `10s`, max response `5 MB`, max `200` listings/site, max `2` transient retries | `listing_id`, `source_id`, `source_record_id`, `canonical_url`, `retrieved_at`, `content_hash` | Configured via `INTERNIQ_LEVER_SITES` (or `pending_configuration` with CSV fallback) |
| `adzuna` | Adzuna Job Search API | `https://api.adzuna.com/v1/api/jobs/{country}/search/1` (`resolve_original_urls` SSRF-safe hop resolution option) | Read-only `GET` | Requires `ADZUNA_APP_ID` & `ADZUNA_APP_KEY`; daily quota ledger (`ADZUNA_DAILY_REQUEST_LIMIT`) | `listing_id`, `source_id`, `source_record_id`, `canonical_url`, `retrieved_at`, `source_evidence` | `pending_credentials` locally (`ADZUNA_APP_ID` / `ADZUNA_APP_KEY` not supplied; returns `not_configured` cleanly) |
| `remotive` | Remotive Remote Jobs API | `https://remotive.com/api/remote-jobs` | Read-only `GET` | **Terms verified (`github.com/remotive-com/remote-jobs-api`):** max ~4 requests/day (>2 req/min blocked), mandatory Remotive attribution & backlink, 24h listing delay notice, no syndication to aggregators, no email/signup gating | `attribution`, `freshness_notice` ("24-hour delay"), `source_evidence` | **Intentionally Disabled** (`REMOTIVE_ENABLED=0`, `REMOTIVE_TERMS_ACKNOWLEDGED=0`) until operator signs off on attribution/backlink UI obligations |
| `manual_csv` | User-Supplied CSV | Local CSV upload (`import_csv`) | Local parse | Max `512 KB`, max `200` listings | `listing_id`, `source_id`, `source_record_id`, `canonical_url`, `retrieved_at`, `content_hash` | `fallback_ready` |
| `user_url` | User-Supplied Public HTTPS URL | `https://{approved_host}/{path}` (`import_url_opportunity`) | Read-only `GET` | Timeout `8s`, max `2 MB`, max `3` validated redirects, fail-closed DNS | `listing_id`, `source_id`, `source_record_id`, `canonical_url`, `retrieved_at`, `content_hash` | `fallback_ready` |
| `aicte` | AICTE National Internship Portal | `none` | `NONE` | `0` | N/A | `not_authorized` (**AICTE access is never assumed**) |

## 2. Explicit Governance Rules

1. **No Automatic Submission:** Connectors expose read-only `GET` capabilities only. Authenticated `POST` application submission endpoints are strictly excluded.
2. **AICTE Exclusion:** Per AICTE National Internship Portal Terms and Conditions, automated collection is prohibited without explicit institutional authorization. `is_target_permitted("aicte", ...)` always returns `False`.
3. **Traceable Fallback:** When `INTERNIQ_GREENHOUSE_BOARDS` or `INTERNIQ_LEVER_SITES` are unset, `get_source_readiness_summary()` explicitly reports `live_source_status = "pending_configuration"` and `csv_fallback_active = True`.
4. **Target Slug Validation:** All board tokens and site slugs are strictly validated against `^[a-zA-Z0-9_-]{1,80}$` prior to URL construction.
5. **Remotive Compliance Hold:** Public Remotive API documentation (`github.com/remotive-com/remote-jobs-api`) mandates explicit Remotive attribution + backlink to original posting URLs, warns of a 24-hour listing delay, forbids reselling/syndicating feeds to external job aggregators (e.g., LinkedIn, Google Jobs, Jooble, Neuvoo), and forbids gating listings behind user signup walls. InternIQ leaves `REMOTIVE_ENABLED=0` and `REMOTIVE_TERMS_ACKNOWLEDGED=0` by default.
6. **Custom-domain corroboration and aggregator candidates:** Exact public HTTPS backlinks to the matching ATS board/posting can set `domain_binding_verified=True`; `employer_identity_verified` remains false. A matching bare `gh_jid` alone is insufficient. Fetches validate public DNS/IPs, pin connections, bound bytes/time and revalidate redirects. Python resolution requires a configured registered provider, matching source hostname and credentials/terms; website inspection additionally requires `INTERNIQ_AUTHORIZED_REDIRECT_PROVIDERS`. This flag records an operator choice, not permission itself. Redirect destinations remain candidates until independently checked against the authorized ATS source. Remotive remains disabled until its use restrictions and the actual UI are reviewed.

## Current verification limits

The current real two-goal graph receipt (`docs/production-agent/evidence/live-sources-2026-12-03/two-goal-graph.json`) records both Greenhouse Figma and Lever Palantir read-only fetches with actual Gemini plans. Its latest snapshot contains 35 internships (9 Greenhouse and 26 Lever), all without explicit deadlines. The engineering goal used one bounded re-plan. Source counts are observations at that time, not stable market totals or employer-legitimacy proof. Earlier direct receipts contain different snapshots; they are retained rather than overwritten.

Lever requests use `mode=json`, a bounded `limit` (at most 200), and documented OR-ed `commitment=Intern` / `commitment=Internship` filters. Other employer commitment labels may be missed. Description normalization retains requirements lists and additional clauses, with the same canonicalization used at approval-time freshness checks. Greenhouse/Lever endpoints retrieve configured employer feeds; model-generated query text does not create universal search capability. Missing/unparsed requirements remain unknown/reviewable, and expired or explicitly ineligible records cannot enter normal eligible approval.

The combined website source tests additionally use synthetic ATS transport and establish only their stated integration scope. Broad search credentials remain unavailable locally. No AICTE API capability or automated permission is asserted. Hosted two-goal browser acceptance and live eligible-packet success remain unverified.


## Himalayas query search, verified 3 December 2026

The official API documentation explicitly permits display in an operated job board or app, including AI workflows, without requesting prior permission. Source attribution is required, applicationLink must remain unchanged, expired listings must be removed, and onward syndication to other job boards is excluded. The public API requires no key. InternIQ uses country, employment-type and timezone restrictions, caps responses at 3 MB and 20 records, and shares the source quota/cache across workers. Feed expiry remains distinct from an employer deadline. Original employer availability remains unverified until separately checked.

- https://himalayas.app/api
- https://himalayas.app/terms
