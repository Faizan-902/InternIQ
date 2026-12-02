# Durable selected-packet verification — 2 December 2026

## Scope and result

Local uncommitted worktree `codex/production-agent-local`. No GitHub push,
hosted migration or deployment was performed. This increment removes the separate
stateless additional-packet path from the production website and shares the
existing LangGraph review/record machinery. It does not prove hosted AI readiness.

## Executed software checks

- Python regression: **433 passed**, recorded in `selected-packet-python.txt`.
- Frontend unit checks: **37 passed**, in `selected-packet-frontend.txt`.
- Frontend lint and production build passed; their logs are included separately.
- `combined-local-retention.json`: **12 passed** across actual built Next.js,
  Python HTTPS API, separate worker, and disposable PostgreSQL. A test-only Neon
  transport bridge forwards actual SQL; it does not substitute canned query data.
  Inputs are synthetic and extraction/generation explicitly use development rules.
- Selected-packet graph tests verify exact executed nodes (no discovery/planner),
  no pre-approval tracker event, explicit recording, rejection of discovery inputs,
  and exclusion of expired/unknown/risky listings.
- Frontend stream tests cover fragmented records, missing/mismatched/unowned packets,
  provider errors and size limits. Tracker-client tests verify graph commands for
  approval and applied confirmation, no stateless fallback, and blocked unsupported
  claims or missing durable confirmations.
- Combined checks exercise another opportunity outside the initial packet batch,
  its separate persisted graph input/run, unsupported edits, and production direct
  tracker approval/application rejection. Existing expiry/outage/deletion checks
  remain included. No application was automatically submitted.

## Actual browser observations

A fresh private browser session used only disposable local synthetic files.
The résumé showed `Synthetic University`, Python/SQL evidence, rules extraction,
and an unconfirmed profile before manual test confirmation. With one packet per
run, discovery returned five listings and its real graph trace.

The initial packet belonged to CSV record `engineering-fixture-3`, discovery run
`5e32f1f4…`. Selecting `engineering-fixture-4` and opening its editor produced
packet v1 in a different durable run, `da5e475d…`. This verifies the actual
additional-packet UI path, rather than only the original batch path.

Appending “I won a Nobel Prize in Physics.” and saving produced v2 and a visible
`[unsupported]` audit warning. Clicking Approve & record still left review blocked
at v3. Restoring the original grounded letter and explicitly approving produced
v4 and a tracker row with **Packet Approved**. Reload preserved that status.
The Apply page separately retained **Confirm & mark applied**, displayed
**Imported listing · Live availability unverified**, and labelled the external
URL **Open application link**. Neither external link nor applied confirmation
was activated in this browser check. A desktop screenshot was visually inspected;
no screenshot file is included in this evidence directory.

The tracker-client routing addition was subsequently covered by unit checks and
the final production build; its status-dropdown interaction has not yet received
an additional browser pass. This distinction prevents extending browser evidence
beyond the actions actually observed.

## Limits and next acceptance gates

The generation badge correctly identified deterministic development generation;
no successful hosted LLM completion is claimed. No real participant timing,
independent relevance review, employer-identity validation or broad live-source
acceptance is established by these fixtures. Vercel Gateway's last observed
customer-verification blocker and missing Adzuna credentials remain external
configuration blockers. Container/Linux execution, hosted migration and cleanup
scheduling, production monitoring/scaling, final hosted browser acceptance and
fresh full evaluation/reproducibility evidence remain pending.

`selected-packet-manifest.json` identifies this increment's source files and log
hashes against the uncommitted base. It is a local evidence snapshot, not an
immutable released commit or the final deployment manifest.
