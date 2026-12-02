# Approval-time source freshness — 2 December 2026

## Implemented contract

Production Greenhouse/Lever packets with supported original posting references use
`tools/source_freshness.py` before generation and again immediately before recording.
It verifies source/record identifiers, a nonempty title/description, the source-returned
HTTPS link, full normalized snapshot description/location and any supplied structured
application deadline. A SHA-256 fingerprint binds the full parsed public payload,
including fields outside the main description. Changed payloads, failed/unauthorized
lookups, missing baselines and execution-budget expiry prevent a tracker event.
The graph does not silently replace the facts underneath an existing human approval.
A source-blocked candidate becomes UNKNOWN and cannot obtain a normal eligible packet.

GET calls use the existing source-target policy, hostname allowlist, DNS/IP validation
and pinning, no redirects, JSON MIME constraint, 256 KB limit, 3.5-second request
timeout and at most one retry. Errors remain unknown; no closure or employer-identity
verification is inferred. No applicant/profile/draft text is sent to the source API.
Greenhouse's explicit `application_deadline` is now read as a validated ISO date;
update timestamps are not treated as deadlines.

Manual CSV/URL inputs remain clearly unverified and require explicit human approval.
Unsupported live aggregator links and custom Greenhouse-domain bindings are pending
and cannot claim a matched live-source baseline. Exact payload fingerprints can also
invalidate a review after a benign provider metadata change: this is conservative,
and the student must prepare and review a new packet. This checks source consistency;
it does not prove employer identity or correctness of every extracted eligibility rule.

Source-check status/reason/timestamp survive packet editing and workspace validation,
are bound into the signed packet, and are carried into the tracker record after the
latest successful recording check. The UI displays these facts without claiming that
manual imports are live-verified.

## Executed evidence

- Current Python regression: **473 passed**, `publication-python.txt`. New cases cover
  matching/stable fingerprints, changed content/location/deadline/other metadata,
  mismatched IDs/URLs/regions, missing evidence, 403/404/429/503, bounded retries,
  private DNS, rejected redirects, authorization, manual versus live-unresolved input,
  malformed dates, default production enforcement, missing baseline, no pre-approval
  events, rejection without refetch, unchanged-source recording and execution-budget
  expiry before/during the final source check.
- Frontend: **52 tests passed**, lint and production build passed. Tests include source
  evidence mapping, rejection of employer-guarantee flags, workspace schema survival,
  and source-evidence seal tampering. Logs are named `publication-*`.
- Native npm lockfile audit: **zero vulnerabilities** (`publication-npm-audit.json`).
- Combined command: `node web/scripts/verify-combined-local.mjs --verify-source-freshness`.
  Its `source-freshness-local.json` receipt records **18 passed** on actual local built
  Next.js, Python HTTPS API, a separate durable worker and disposable PostgreSQL.
  In addition to the previous checks, changing a synthetic source payload after review
  blocked writes in both tracker stores. A new preparation/run and explicit approval
  then recorded Packet Approved with matched source evidence.

The source transport in that combined test uses an explicit fixture-only bootstrap
and exact synthetic ATS namespace forwarded to a disposable local HTTP server. It
executes the actual verifier, but is **not a live ATS, hosted LLM or hosted Neon test**.
No production code imports the test bootstrap or offers a source-check disable flag.

## Browser observations

A fresh disposable session uploaded the synthetic DOCX, confirmed the profile and
ran one-packet discovery on five synthetic CSV listings. The editor displayed the
manual/unverified source reason and timestamp clearly; its footer was scrolled and
visually inspected. Explicit packet approval produced Packet Approved. The Apply
page retained the source warning, and Verify live link returned unknown for the
unsupported manual link. A subsequent explicit tracker status confirmation passed
through the durable packet workflow and persisted Applied after reload. This was a
synthetic status-confirmation test: no external application link was followed and
no real application was submitted. The generation badge identified deterministic
development generation throughout. No screenshot artifact is included.

## Outstanding acceptance

Successful hosted generation, real distinct-goal live searches, custom-domain and
aggregator resolution, employer/domain ownership, Linux/container execution,
hosted migration/scheduling/operations and real participant measurements remain
pending. The latest provider access observation was customer_verification_required;
no successful hosted completion is claimed. These results do not establish any
proposed faculty-report target or production readiness.

Official contracts: https://docs.greenhouse.io/job-board.html#retrieve-a-job and
https://github.com/lever/postings-api#get-a-specific-job-posting .
