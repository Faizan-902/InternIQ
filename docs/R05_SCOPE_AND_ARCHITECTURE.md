# InternIQ architecture and acceptance reconciliation

Updated 3 December 2026. This describes locally verified code, not a completed hosted release.

## Architecture

```mermaid
flowchart LR
 B[Student browser] --> N[Next.js portal]
 N --> P[Private workspace PostgreSQL]
 N --> A[Authenticated FastAPI]
 A --> Q[Durable queue and checkpoints]
 Q --> W[Separate worker]
 W --> G[Bounded nine-stage LangGraph]
 G --> R[Eligibility, risk, ranking and claim verification]
 G --> M[Configured hosted model]
 G --> S[Authorized read-only sources]
 G --> H[Human review interrupt]
 H --> V[Source refetch and repeated server checks]
 V --> T[Record approved packet, never submit]
```

The main loop is perceive–plan–act–observe–vet–rank–generate–approve–record, with bounded re-planning. Selected packets use their own durable graph run. Production requires hosted inference and the pinned embedding backend; deterministic execution is an explicitly identified development mode. Unsupported edited claims prevent approval. Source changes require a fresh review.

## Current verified scope

Local Python, Next.js, worker and disposable PostgreSQL checks exercise profile consent/confirmation, extraction, ranking, packet edits, approval, isolation, quotas, worker readiness, export and deletion. The combined harness uses synthetic source transport and data. It does not establish real hosted inference, production Neon rollout or empirical student benefit. Current counts and raw receipts are in [the verification record](production-agent/evidence/TEAM_COMPLETION_VERIFICATION.md).

Public posting backlinks can corroborate the exact ATS board/posting URL. They cannot verify employer legitimacy or domain ownership: `domain_binding_verified` may be true, while `employer_identity_verified` remains false. Bare IDs and lookalike links do not establish binding. Aggregator resolution is authorization-gated and yields candidate destinations, not automatic employer verification. AICTE is not authorized; no automated integration is provided.

## Responsibilities requiring team confirmation

| Member | Assigned scope | Relevant files |
|---|---|---|
| Samriddhi Raj | Agent, durable workflow, portal integration and operations | `agent/`, `backend/`, `web/` |
| Sadiqua Parween | Source access, parsing, packets and persistence | `tools/fetchers/`, `tools/parser.py`, `tools/packet.py`, `tools/tracker.py` |
| Mohd Faizan Khan | Eligibility, ranking, claims and evaluation | `tools/eligibility.py`, `tools/ranker.py`, `agent/verifier.py`, `eval/` |

This is an assignment map, not proof of individual authorship. Team members must reconcile commits and artifacts before claiming personal contributions.

## Required remaining acceptance

- Configure the promised Gemini key privately and an account-accessible model, then execute actual planning, extraction, drafting and preparation acceptance. No successful current hosted call is evidenced.
- Configure authorized query discovery and verify two distinct goals plus adaptive re-planning against live sources. Greenhouse/Lever APIs are employer-specific, not universal job search.
- Publish and deploy reviewed changes only after authorization; connect the current API and separate worker, verify strict readiness, retention scheduling, recovery, quotas and managed deletion on the deployed environment.
- Collect consented paired student timings and independent relevance/extraction labels after implementation. Synthetic gates cannot establish the proposed research targets.
- Confirm the course's 3–5-page requirement: the supplied summary is four pages, while the updated report adds a verification appendix. Institutional acceptance of that appendix has not been confirmed.

## AI assistance and safety scope

Codex assisted code changes, test execution and documentation in this increment. Runtime adapters support typed planning, consented quote-grounded extraction, audited drafting and advisory preparation assessment. Full team AI-use disclosure still requires confirmation. Production failure is explicit; do not claim every path falls back successfully. There is no automatic application submission, CAPTCHA bypass or unauthorized scraping.
