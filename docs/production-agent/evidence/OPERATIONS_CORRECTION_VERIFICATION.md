# Shared quota and readiness correction - 2 December 2026

Base: `cac6291`. These follow-up changes are local and uncommitted; no push,
deployment, billing change or hosted migration was performed.

## Implemented

- Replaced the separate read/check/write provider interval with a single conditional
  UPSERT on `source_request_reservations`. The same atomic row decision governs the
  daily quota, UTC day rollover, backward-clock rejection and minimum interval.
  Rejections consume neither usage nor an interval. Initialization carries forward
  the latest legacy quota and interval. Quiesce all older API/worker versions before
  rollout; mixed legacy/new reservation writers are not supported.
- Independent worker heartbeats remain observable while idle and during execution.
  Stale/far-future observations, an inline configuration flag or the writer lease
  alone cannot assert readiness. Graceful worker exit removes only its heartbeat.
- Health classifies actual checkpointer configuration; ephemeral memory is not
  called durable because the tracker happens to use SQLite/Postgres. `/api/live`
  reports process liveness only. Docker's readiness check requests strict health.
- Next.js reports HTTP 503 for missing workflow configuration, degraded or malformed
  backend readiness, and backend transport failures. HTTP 200 alone cannot promote
  a degraded backend to healthy.
- Provider diagnostics validate through the same hosted adapter constructor, label
  their scope configuration-only, and state that access has not been probed. They
  make no paid model calls. This is not a successful model or billing check.
- Restored required live preparation acceptance in the scope document. Missing keys
  are a blocker; the original required feature is not redefined as optional.

## Executed verification

- Full Python regression: **511 passed**, `operations-correction-python.txt`.
- Frontend unit suite: **54 passed**, `operations-correction-web-tests.txt`.
- Frontend lint and production build passed; logs are alongside this record.
- Targeted Ruff checks on the new/corrected quota, provider, heartbeat and test
  modules passed after one import-order fix.
- `node web/scripts/verify-combined-local.mjs --verify-ops`: **25 checks passed**,
  receipt `operations-readiness-local.json`. Actual built Next.js, Python HTTPS API,
  a separate worker and disposable PostgreSQL were exercised.
- Two independent PostgreSQL cache clients accepted exactly one reservation for a
  60-second interval. Eight clients accepted exactly three daily reservations at
  limit three. Legacy quota migration preserved exhausted usage and day rollover.
  These execute the actual Python cache SQL through the synthetic Neon transport
  bridge to local PostgreSQL; they are not a live Neon multi-host deployment test.
- Website readiness was degraded before worker start, became ready after an idle
  worker heartbeat, explicitly retained hosted-access-unverified status, and
  degraded after worker shutdown. The previous source-change, unsupported-claim,
  approval, outage, expiry and deletion checks also passed.
- Unit tests include concurrent SQLite clients, non-spending rejections, malformed
  limits/clocks, stale/future heartbeats, fake inline flags, ephemeral checkpoints,
  malformed backend health, and unsafe provider endpoints.

The combined applicant/source/model inputs remain synthetic and explicitly use
rules generation. No live hosted planning, extraction, drafting or preparation
success is established by this increment.

## Current external blockers and remaining acceptance

The current process and inspected local environment files contain no configured
hosted provider API key or Adzuna credentials. The saved Vercel OIDC token is
expired. No secret values were printed. A user input request asks for server-side
configuration without sending keys in chat. Docker's daemon is still unavailable.

Required next execution: working hosted model plus authorized query-provider access;
full real-source/hosted website acceptance; aggregator original-link resolution and employer
corroboration; Linux image execution, hosted migrations/scheduling/operations; final
build evaluation and later consented participant/independent-label collection.
Source-control publication and deployment still require user authorization.

Primary SQL contracts: https://www.sqlite.org/lang_upsert.html and
https://www.postgresql.org/docs/15/sql-insert.html#SQL-ON-CONFLICT .

## Source provenance and checkpoint follow-up

- Greenhouse board tokens and posting IDs survive Python discovery, frontend mapping,
  saved opportunities, URL import and the selected-packet workflow. Custom-domain
  URLs are checked only by a fixed authorized Greenhouse GET API; the returned URL
  must exactly match the saved custom URL. Conflicting context is rejected before
  egress. Employer identity/domain ownership remains explicitly unverified.
- The combined suite verifies the actual saved-opportunity fallback through Next.js,
  durable PostgreSQL job input and Python source freshness, with no tracker write
  before approval. Its first new fixture run correctly excluded a missing-deadline
  opportunity; adding the fixture's actual deadline allowed the intended packet path.
- Both SQLite checkpoint savers, the shared tracker saver and the in-memory graph
  use explicit domain-type deserialization allowlists with pickle fallback disabled.
  Domain round-trips, blocked unregistered imports and rejected pickle are tested.
  Private storage protections remain necessary; this is not a client checkpoint import API.
- The final 511-test Python run and 25-check combined run were repeated after this
  serializer change. Frontend source did not change after its 54-test/lint/build pass.
- Scoped Ruff checks pass. A comparison of every changed/new Python file against
  the base finds zero added diagnostics; 27 existing findings remain across nine
  files. See `local-followup-ruff-comparison.json`; repository-wide clean lint is
  not claimed.

## Fresh synthetic evaluation

`eval/results/local_followup_final_2026_12_02/` records the current uncommitted
build, dependencies, source/dataset hashes, immutable embedding revision, weights,
normalization and prompt version. All six software gates passed. Actual counts:
42/42 eligibility cases correct (24 eligible, 16 ineligible, 2 unknown); false-eligible
share 0/24 and actual-ineligible false-positive rate 0/16; 0 unsupported among
100 audited claims, 2/2 unsupported controls rejected; 20/20 task protocols passed;
7 recoveries plus 3 safe escalations across 10 injected failures. Frozen-corpus
P@10 is 1.00 for full, keyword-only and embedding-only ranking. On four additional
synthetic queries the macro P@10 is 1.00, 1.00 and 0.95 respectively. These are small
authored fixtures, not independent labels, live-hosted acceptance, participant
timings or evidence of achieved empirical course targets. No hosted model was
invoked by this evaluation.

Official source contracts rechecked: [Greenhouse Job Board API](https://docs.greenhouse.io/job-board.html),
[Lever Postings API](https://github.com/lever/postings-api), and
[LangGraph persistence](https://docs.langchain.com/oss/python/langgraph/persistence).
The installed JsonPlusSerializer constructor and deserialization hooks were also
inspected to match the exact dependency behavior.
