# InternIQ Source Authorization & Access Register

**Owner:** Sadiqua Parween (Team HumanBot)  
**Specification:** Technical Report Section 2.1, Section 6.1, FR-03  

This register records the exact permitted access routes, configured targets, rate/size limits, provenance rules, and fallback status for InternIQ's discovery connectors (`tools/fetchers/sources.py`).

## 1. Live Connector Configuration & Limits

| Source ID | Provider | Access Route | Method | Limits | Provenance Preserved | Status |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| `greenhouse` | Greenhouse Job Board API | `https://boards-api.greenhouse.io/v1/boards/{board_token}/jobs?content=true` | Read-only `GET` (POST submission excluded) | Timeout `10s`, max response `5 MB`, max `200` listings/board, max `2` transient retries | `listing_id`, `source_id`, `source_record_id`, `canonical_url`, `retrieved_at`, `content_hash` | Configured via `INTERNIQ_GREENHOUSE_BOARDS` (or `pending_configuration` with CSV fallback) |
| `lever` | Lever Postings API | `https://api.lever.co/v0/postings/{site}?mode=json` | Read-only `GET` (POST submission excluded) | Timeout `10s`, max response `5 MB`, max `200` listings/site, max `2` transient retries | `listing_id`, `source_id`, `source_record_id`, `canonical_url`, `retrieved_at`, `content_hash` | Configured via `INTERNIQ_LEVER_SITES` (or `pending_configuration` with CSV fallback) |
| `manual_csv` | User-Supplied CSV | Local CSV upload (`import_csv`) | Local parse | Max `512 KB`, max `200` listings | `listing_id`, `source_id`, `source_record_id`, `canonical_url`, `retrieved_at`, `content_hash` | `fallback_ready` |
| `user_url` | User-Supplied Public HTTPS URL | `https://{approved_host}/{path}` (`import_url_opportunity`) | Read-only `GET` | Timeout `8s`, max `2 MB`, max `3` validated redirects, fail-closed DNS | `listing_id`, `source_id`, `source_record_id`, `canonical_url`, `retrieved_at`, `content_hash` | `fallback_ready` |
| `aicte` | AICTE National Internship Portal | `none` | `NONE` | `0` | N/A | `not_authorized` (**AICTE access is never assumed**) |

## 2. Explicit Governance Rules

1. **No Automatic Submission:** Connectors expose read-only `GET` capabilities only. Authenticated `POST` application submission endpoints are strictly excluded.
2. **AICTE Exclusion:** Per AICTE National Internship Portal Terms and Conditions, automated collection is prohibited without explicit institutional authorization. `is_target_permitted("aicte", ...)` always returns `False`.
3. **Traceable Fallback:** When `INTERNIQ_GREENHOUSE_BOARDS` or `INTERNIQ_LEVER_SITES` are unset, `get_source_readiness_summary()` explicitly reports `live_source_status = "pending_configuration"` and `csv_fallback_active = True`.
4. **Target Slug Validation:** All board tokens and site slugs are strictly validated against `^[a-zA-Z0-9_-]{1,80}$` prior to URL construction.
