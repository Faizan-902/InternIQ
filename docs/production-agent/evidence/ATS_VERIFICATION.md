# ATS availability verification — 2 December 2026

## Corrected behavior

Previously, every failed Greenhouse/Lever lookup became `closed`, including timeouts,
rate limits, HTTP errors, malformed JSON and unsupported URL paths. These now remain
`unknown`. Even a 404/410 is reported as missing at the supplied address, with an
unverified closure reason; this code does not fabricate proof of closure.

Supported HTTPS posting references map only to documented read-only provider API
origins. Credentials, custom ports, IP literals and unsupported paths do not trigger
lookup. An active result requires a matching provider record ID, non-empty title and
safe HTTPS source-returned posting link. Known ATS links must match the requested
record/tenant; Lever links also retain the correct global/EU region. Greenhouse may
return custom employer careers links: these retain source provenance without proving
custom-domain ownership or employer identity. The result explicitly includes
`employerIdentityVerified: false`. No application submission endpoint is called.

The website source-check route now requires an owned private session and same origin.
It omits the raw provider job body. The Apply page resets stale availability to
unknown when verification fails. Retried HTTP error bodies are cancelled before
another attempt. Existing response byte limits, timeouts and redirect rejection
remain in effect.

## Official contracts inspected

- Greenhouse Job Board API, retrieve a job:
  https://docs.greenhouse.io/job-board.html#retrieve-a-job
  Documents per-board published postings, record `id`, `title`, `company_name`, and
  source-provided `absolute_url`, which may be a custom careers page. Our HTTPS-only
  application policy is stricter than the historical HTTP example in the docs.
- Lever Postings API, get a specific posting:
  https://github.com/lever/postings-api#get-a-specific-job-posting
  Documents global/EU endpoints, `id`, `text`, `hostedUrl`, and separate `applyUrl`.
  Only GET is used. A public source API is not universal search coverage or proof
  of authorization for unrestricted reuse.

## Actual verification

- Frontend unit suite: **50 passed** (`ats-frontend-tests.txt`). Added cases cover
  exact endpoint mapping, unsafe/unsupported URLs without egress, HTTP 0/403/404/410/
  429/500, thrown transport errors, malformed or mismatched bodies, absent/insecure
  links, tenant/record/region mismatch, valid custom Greenhouse URLs and valid Lever
  hosted posting references. Fixtures contain synthetic records only.
- Frontend lint: passed without warnings (`ats-lint.txt`).
- Production build: passed (`ats-build.txt`).
- `node web/scripts/verify-combined-local.mjs --verify-ats`: **16 checks passed**;
  receipt `ats-local-verification.json`. The existing twelve combined worker/approval/
  retention checks ran, plus owned same-origin verification, matching active-record
  evidence, unknown failure outcomes, and exact two-attempt transient retry checks.
- The optional test-only fetch preload intercepts only the exact
  `boards-api.greenhouse.io/v1/boards/interniq_test_fixture/jobs/<id>` namespace when
  the explicit fixture flag is enabled, forwarding to disposable local HTTP fixture
  responses. Real SQL, Next.js, Python and worker processes are exercised. This is
  **not a successful live ATS call**, employer verification, or hosted acceptance.

## Remaining scope

This increment corrects the website read/check adapter. The authoritative graph still
rechecks eligibility/scams/claims against its stored listing at recording; it does
not yet independently refetch all latest source constraints during approval. Full
employer/domain ownership verification, aggregator-to-original-link resolution,
source-specific freshness policy and live distinct-goal acceptance remain pending.
No hosted migration, commit, push or deployment was performed. Previous Python
regression remains 433 passed; no Python source changed in this increment.


## Subsequent implementation

The [source freshness increment](SOURCE_FRESHNESS_VERIFICATION.md) adds authoritative
approval-time refetching for supported ATS references. The remaining-scope paragraph
above records the state at the earlier ATS lookup audit, not the final branch state.
