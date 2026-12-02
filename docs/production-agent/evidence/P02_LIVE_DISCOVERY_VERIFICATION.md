# P02 Live Source Authorization & Read-Only Verification Receipt

**Owner:** Sadiqua Parween (Team HumanBot)  
**Date:** 2026-12-02

## 1. Environment & Credential Audit

- **Adzuna (`ADZUNA_APP_ID`, `ADZUNA_APP_KEY`):** **Not supplied** in local environment (`.env` / `web/.env.local`). Verified `search_opportunities()` returns `status="not_configured"` without fabricated results and without outbound network calls when credentials are absent. Live Adzuna search execution remains **blocked pending valid Adzuna API credentials**.
- **Remotive (`REMOTIVE_ENABLED`, `REMOTIVE_TERMS_ACKNOWLEDGED`):** Terms verified from public API documentation (`github.com/remotive-com/remote-jobs-api`): explicit Remotive attribution and backlink to original URL required, 24-hour listing delay disclosure, no syndication to external job aggregators, no email/signup walls, and strict daily rate limit (`<= 4` fetches/day; `> 2` req/min blocked). Intentionally kept **disabled (`0`)** until deployment operators confirm UI attribution and backlink obligations.
- **AICTE Portal:** Kept explicitly **`not_authorized`** per Section 2 of `docs/SOURCE_AUTHORIZATION_REGISTER.md`.

## 2. Observed Read-Only Public ATS Checks (2026-12-02)

Executed `GreenhouseConnector.fetch_board_result()` read-only `GET` checks against public Greenhouse boards:

| Board Token | HTTP / Connector Result | Listings Returned | Observations |
| :--- | :--- | :--- | :--- |
| `vercel` | `status=ok` (HTTP 200) | `84` (`1` matching `"intern"`) | Parsed valid public `Listing` records with provenance (`gh_vercel_6231047004`). |
| `stripe` | `status=error` (`MALFORMED_RESPONSE`) | `0` | Cleanly rejected by the `5 MB` (`5,242,880` bytes) response safety limit instead of buffering unbounded feeds. |
| `cloudflare` | `status=error` (`MALFORMED_RESPONSE`) | `0` | Cleanly rejected by the `5 MB` response safety limit. |
| `mistral` (Lever) | HTTP `404` | `0` | Unconfigured/non-existent slug rejected fail-closed. |
