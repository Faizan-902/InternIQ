# InternIQ architecture and acceptance reconciliation

Updated 3 December 2026. The current software is deployed on Vercel with shared Neon storage. The hosted runtime passed scoped synthetic acceptance; empirical student outcomes remain unverified. See [current release status](production-agent/CURRENT_STATUS.md).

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

Current source passes 572 Python tests; the latest frontend verification passed 76 tests. A real Vercel/Gemini/Neon workflow passed 17 checks using disposable synthetic applicants and test opportunities, including extraction, worker generation, claim edits, approval, exactly-once records, isolation, preparation, retention and deletion. Separately, a deployed run with the supplied résumé retrieved 73 live postings and displayed nine skills-based candidates with eligibility review reasons. These checks do not establish empirical student benefit or universal search coverage. Current counts and receipts are in [the completion audit](production-agent/evidence/CURRENT_COMPLETION_AUDIT.json); [the earlier verification record](production-agent/evidence/TEAM_COMPLETION_VERIFICATION.md) is historical.

Public posting backlinks can corroborate the exact ATS board/posting URL. They cannot verify employer legitimacy or domain ownership: `domain_binding_verified` may be true, while `employer_identity_verified` remains false. Bare IDs and lookalike links do not establish binding. Aggregator resolution is authorization-gated and yields candidate destinations, not automatic employer verification. AICTE is not authorized; no automated integration is provided.

## Responsibilities requiring team confirmation

| Member | Assigned scope | Relevant files |
|---|---|---|
| Samriddhi Raj | Agent, durable workflow, portal integration and operations | `agent/`, `backend/`, `web/` |
| Sadiqua Parween | Source access, parsing, packets and persistence | `tools/fetchers/`, `tools/parser.py`, `tools/packet.py`, `tools/tracker.py` |
| Mohd Faizan Khan | Eligibility, ranking, claims and evaluation | `tools/eligibility.py`, `tools/ranker.py`, `agent/verifier.py`, `eval/` |

This is an assignment map, not proof of individual authorship. Team members must reconcile commits and artifacts before claiming personal contributions.

## Remaining acceptance and external evidence

- Collect consented paired student timings, independent relevance/extraction reviews and actual exploratory interviews/survey responses. Authored software fixtures cannot establish research targets or validate demand. Blank worksheets remain uncompleted.
- Confirm actual individual contributions, complete AI-use statements and the institutional report-length rule. The updated short report has five pages including its verification appendix; acceptance of that format has not been confirmed.
- Observe automatic daily scheduler events and sustained availability under Vercel and provider quotas. Manual retention and persistent maintenance are verified; continuous reliability is not established by one passing run.
- Preserve the current 7/10 full-recovery result. Empty sources, an exhausted budget and an expired review safely stop with zero writes. New source data, a separate bounded run or fresh review are prerequisites for continuation; do not weaken the controls or relabel escalations to meet the 90% proposed target.

## Previously pending software work now verified

Gemini credentials and accessible models are configured privately. Hosted planning, extraction, drafting and preparation have actual scoped receipts. Public keyword discovery uses authorized Himalayas access plus ten configured employer boards; Adzuna remains disabled without an account. Two-goal source/planner checks and bounded re-planning have earlier live receipts. Authorized publication, backed-up Neon migration and Vercel deployment were performed. The current full hosted receipt passed 17 checks and deleted both synthetic workspaces. See [hosted release evidence](production-agent/HOSTED_RELEASE.md) for exact revisions and failed attempts. These checks do not establish a successful real eligible application or permission to scrape other platforms.

## AI assistance and safety scope

Codex assisted code changes, test execution and documentation in this increment. Runtime adapters support typed planning, consented quote-grounded extraction, audited drafting and advisory preparation assessment. Full team AI-use disclosure still requires confirmation. Production failure is explicit; do not claim every path falls back successfully. There is no automatic application submission, CAPTCHA bypass or unauthorized scraping.
