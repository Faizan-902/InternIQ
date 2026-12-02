# Production agent work in progress

This implementation is prepared on `codex/production-agent-local`. Hosted deployment and acceptance remain pending. See [publication verification](evidence/PUBLICATION_VERIFICATION.md) for the checked code and GitHub publication scope.
The full acceptance map is [OBJECTIVE_AND_ACCEPTANCE.md](OBJECTIVE_AND_ACCEPTANCE.md).
Passing contract tests does not establish production readiness or user-study targets.

Current evidence: [durable execution](evidence/DURABLE_VERIFICATION.md), [semantic listing memory](SEMANTIC_MEMORY.md), [workspace closure](evidence/WORKSPACE_LIFECYCLE_VERIFICATION.md) and [session expiry alignment](evidence/SESSION_EXPIRY_VERIFICATION.md). The latest Python regression is 473 passed, with 52 frontend tests and eighteen combined local Next.js–Python-worker–PostgreSQL checks (including simulated ATS transport and source-change cases). Earlier separate checks covered nine backend process checks, two local Next.js route checks and ten disposable PostgreSQL checks. [Selected-packet verification](evidence/SELECTED_PACKET_VERIFICATION.md) records the latest additional-packet and browser evidence. Hosted generation remains unverified.

## Implemented in this increment

- A bounded hosted OpenAI-compatible adapter supports strict Pydantic JSON schemas and a validated, forced `search_opportunities` function call. Only server-configured provider endpoints are accepted. Authentication, billing/access, refusal, truncation, schema, timeout and rate-limit failures are classified without exposing provider bodies or prompts. Production configuration forbids deterministic planner/generator fallback.
- Query-based Adzuna and explicitly opted-in Remotive connectors execute model-proposed public search terms, preserve returned URLs and provenance, exclude non-internship vacancies, cap bytes/time/results and expose actual source outcomes. Cached public responses expire after six hours; query strings are omitted from stored response payloads. SQLite request reservations enforce provider limits on one shared database file. A replicated deployment still needs a shared quota/cache implementation.
- LangGraph's initial and re-planner receive the natural-language goal. Its Act node executes bounded generated queries and records tool outcomes, timing, attribution and source status. Failed production planners stop both graph entry points and emit an API error, never a successful completed run. Configured employer board identifiers are read from the authorization register.
- Hosted résumé extraction requires affirmative consent and typed outputs with independently checked verbatim document quotes for every non-null value. Institution, degree, branch, year, GPA, explicit scale, skills, projects and experience are represented. Absent scales remain unknown; malformed numerical evidence is rejected. Extracted facts/profile remain unconfirmed. DOCX tables are extracted in document order, and PDF page/content and DOCX expanded-size limits apply. Scans without readable text produce an explicit OCR requirement; OCR is not implemented here.
- SQLite/Neon-compatible tracker migrations persist experience, extraction/consent metadata, confirmation state and full normalized listing snapshots. Legacy profile rows require renewed confirmation. Workspace deletion operates on the same profile/listing rows; new fields do not create a separate untracked personal-data store.
- The existing profile screen routes configured uploads to Python, presents consent, source quotes, extraction warnings and editable experience. Unknown grading scales have an explicit selection. Model credentials remain server-side. The mounted `/verification` API lets Next.js use the same Python runtime for canonical ranking and draft audits.
- Production semantic ranking rejects missing/failed embedding inference instead of silently substituting TF-IDF. Development retains its explicitly reported fallback. The pinned local MiniLM runtime was actually executed; this is not proof that deployment images include its weights.
- Production discovery requires the Python graph. Next.js no longer prefills it with feed results before planning. The optional public preview emits only real fetch/verification activity, without fabricated Generate/Approve/Record stages. Actual graph queries and tool outcomes appear in its trace. Shared public feed caching no longer captures the first student's profile in the fetch closure.
- Missing deadlines remain unknown in both portal and graph eligibility. A caller-supplied ATS source label alone no longer promotes a listing to eligible.

## Actual external blockers

A minimal authenticated Vercel AI Gateway request returned HTTP 403 with
`customer_verification_required` (payment-method verification required for the
connected team). No completion was produced. Billing was not changed.

No Adzuna application ID/key was available in the inspected project environment.
Remotive is disabled by default until the operator verifies its attribution,
link-back, no-email-gate and usage restrictions. API documentation establishes an
integration contract, not authorization for arbitrary reuse or universal coverage.

## Remaining acceptance work

- Actual successful hosted model planning, extraction and drafting; empirical extraction accuracy over diverse documents; real source queries for distinct goals and adaptive re-planning.
- Successful hosted preparation generation/assessment and complete user-flow acceptance. The local preparation service and UI are implemented and tested as described below.
- Employer/original-application-link and freshness evidence beyond source retrieval/heuristic checks. An aggregator URL is not an original employer URL.
- Final hosted-provider/browser acceptance for the implemented durable worker; shared multi-instance quotas/cache, production telemetry and complete retention/deletion/recovery validation. Local process recovery and scoped semantic deletion evidence are linked below.
- Full browser résumé→goal→live results→edited claim audit→approval→tracker flow using the final hosted provider/source setup. Existing public previews are not this proof.
- Execution of the new container packaging with pinned model weights, Linux dependency/image reproducibility, combined acceptance evidence and final release instructions. Compose configuration validates; the Docker daemon is unavailable locally.
- Real participant timings and independently reviewed labels. No user-study target has been achieved by the synthetic software tests.

## Development commands

Python 3.11 and Node 22 are required. Install into an isolated environment:

```sh
uv venv --python 3.11 .venv
uv pip install --python .venv/bin/python -r requirements.lock.txt
cd web
npm ci --ignore-scripts
cd ..
```

For local development, explicitly select deterministic mode (`ENV=development`,
`LLM_PROVIDER=deterministic`). This exercises rules and infrastructure, not genuine
AI acceptance. Set `INTERNIQ_BACKEND_API_KEY` to a private random service secret,
`SQLITE_DB_PATH` to a local database, and run:

```sh
.venv/bin/python -m uvicorn backend.main:app --host 127.0.0.1 --port 8000
```

In the Next.js process set `INTERNIQ_BACKEND_URL=http://127.0.0.1:8000`, the same
`INTERNIQ_BACKEND_API_KEY`, and `DATABASE_URL` for the existing private Neon workspace.
Then run `npm --prefix web run dev`. No model service or original résumé file is
stored in browser localStorage.

For hosted-model acceptance, set `LLM_PROVIDER=vercel`, a catalog-verified
`LLM_MODEL`, and `AI_GATEWAY_API_KEY` (or a fresh authorized Vercel OIDC token).
Alternatively select `openai` with `OPENAI_API_KEY`. Never put keys in
`NEXT_PUBLIC_*`. `INTERNIQ_RUNTIME_MODE=production` makes missing model access,
embedding inference and workflow configuration explicit failures. Use HTTPS for
production backend connections. Provider processing must be accepted by the student
for résumé extraction, and operator data-processing/retention arrangements remain
required.

Run software checks with:

```sh
OMP_NUM_THREADS=1 .venv/bin/python -m pytest -q
npm --prefix web run test:unit
npm --prefix web run typecheck
npm --prefix web run lint
npm --prefix web run build
```

`OMP_NUM_THREADS=1` limits local CPU parallelism. It is not permission to disable
native-library safety checks. Local model execution and deployment verification
must still be evaluated separately.

## Official interface references

- [Vercel OpenAI-compatible Chat Completions](https://vercel.com/docs/ai-gateway/sdks-and-apis/openai-chat-completions)
- [Vercel OIDC authentication](https://vercel.com/docs/ai-gateway/authentication-and-byok/oidc)
- [OpenAI function calling](https://developers.openai.com/api/docs/guides/function-calling)
- [OpenAI structured outputs](https://developers.openai.com/api/docs/guides/structured-outputs)
- [Adzuna documented query API](https://developer.adzuna.com/overview)
- [Remotive API, restrictions and delayed listings](https://github.com/remotive-com/remote-jobs-api)
- [Pydantic validation](https://docs.pydantic.dev/latest/concepts/validators/)
- [python-docx ordered content iteration](https://python-docx.readthedocs.io/en/latest/api/document.html#docx.document.Document.iter_inner_content)
- [pypdf extraction limits and scanned-image limitations](https://pypdf.readthedocs.io/en/stable/user/extract-text.html)

## Preparation assistant increment

`tools/preparation.py` now generates three hosted-model practice questions and exercises from bounded, server-assigned skill topics. Confirmed presence, explicit absence and unknown evidence remain distinct. Rubric assessments require the exact criterion IDs and verbatim answer excerpts for met/partial judgments. The server computes an advisory score and exposes counts, evaluated denominator and uncertainty coverage. These are model judgments, not validated measures of competency.

`tools/preparation_store.py` persists sessions, submitted answers, assessments and purpose-specific consent in the configured backend. It checks profile revisions, idempotent session keys, expiration and workspace ownership. Conditional writes prevent a late model response from recreating deleted session/answer records. `tools/quotas.py` bounds preparation operations through atomic database counters shared by backend instances (20 per workspace/hour and 200 globally/hour). A logical operation can make up to two provider HTTP attempts; this is not a provider billing-budget guarantee. SQL semantics and concurrent limits were exercised locally; real Neon execution for these new tables remains unverified.

The existing Apply page contains `PreparationPanel`, with explicit processing consent, persistence restore, questions/rubrics, editable answers, assessment counts and follow-up exercises. It never marks an application submitted or approves a packet. Profile/listing changes invalidate stale client responses. Browser verification covered the consent gate, a real unavailable-provider error and layout bounds at 320, 768, 1024 and 1440 pixels. No successful hosted preparation output was obtained.

Private workspace export now includes backend records, including preparation, and reports an error if the configured backend export fails instead of silently returning only browser state. Existing managed workspace deletion includes new preparation records and counters. Preparation data expires after 30 days; the persistent API runs expiry cleanup every five minutes. Serverless processes require an external scheduled maintenance runner:

```sh
.venv/bin/python -m backend.maintenance --once
```

The runner uses `SQLITE_DB_PATH` or the configured `DATABASE_URL`/`INTERNIQ_DATABASE_URL`. It covers backend expiry, profile/checkpoint/vector cleanup, preparation, quotas and public source cache. Frontend deadline binding and retryable idle cleanup are implemented locally. Combined successful Next.js/database/Python cleanup, hosted schema/scheduler acceptance and external backup/log retention remain outstanding; see the session expiry verification above.

## Source-access corrections

Greenhouse and Lever connectors in Python and Next.js now require an actual source-returned HTTPS application URL. Missing URLs are skipped instead of synthesized from IDs. Syntax checks reject credentials, IP literals and local destinations; they do not prove DNS safety, listing freshness or employer identity. All server fetches still require the existing fetch-time DNS/IP, allowlist and redirect protections.

Optional SimplifyJobs and Arbeitnow preview discovery is disabled until source usage/redistribution terms are reviewed and explicitly acknowledged through `INTERNIQ_SIMPLIFY_TERMS_ACKNOWLEDGED=1` or `INTERNIQ_ARBEITNOW_TERMS_ACKNOWLEDGED=1`. Their public availability alone is not recorded as reuse authorization. Source health reports `pending_authorization`. The operator still needs to document permission, required attribution and limits; setting a flag does not itself create permission.

During local UI verification, an explicitly configured Greenhouse employer board returned seven internships with source-returned application links. Their unspecified deadlines remained UNKNOWN; application confirmation stayed disabled. This verifies a live employer feed, not broad query discovery, complete employer identity checking or successful LLM orchestration. All normal eligible-only workflows must continue to respect unknown cases; an evidence-based resolution/review flow remains to be evaluated.


## Selected packets use the durable graph

Additional shortlist packets now start `operation=prepare_packet`, a one-listing
run using the same validation, eligibility, risk, ranking, generation, review,
checkpoint and record nodes. Its path deliberately omits discovery for an already
selected opportunity; the UI shows only actual worker events. The packet carries
its own run ID rather than borrowing the original discovery run. Closing an
additional review preserves a different active discovery run.

Edited or reopened packets are audited through the owned reviewing graph. Both
packet-editor approvals and tracker status confirmations use graph commands;
production direct tracker approval/application writes and stateless edit routes
are rejected. Approval never means submission: the browser check persisted
`Packet Approved` after reload and did not activate the external application link
or `Confirm & mark applied`. Imported listings explicitly say their live
availability is unverified, and the external link is labelled neutrally.

This closes the separate additional-packet orchestration gap. Successful hosted
model/source execution, production packaging/operations, employer verification
and participant evaluation remain open as listed above.


## ATS availability classification

The website now requires matching provider IDs/titles and source-returned HTTPS
links for active ATS lookup results. Network failures, missing records, malformed
responses and rate limits remain unknown rather than being described as closed.
Same-origin ownership is required for website checks. Employer identity remains
explicitly unverified. [ATS verification evidence](evidence/ATS_VERIFICATION.md)
records official contracts, fixture scope and the remaining need for authoritative
approval-time source refetching.


## Approval-time source fingerprints

Supported production Greenhouse/Lever packets capture a validated full source
payload fingerprint before generation. Recording refetches through the authorized,
allowlisted, DNS/IP-pinned, byte-limited GET transport. Snapshot mismatch, changed
payload, unavailable source, missing baseline or expired execution budget blocks
recording and requires a fresh review. The packet shows source-check evidence and
a timestamp, protected by its workspace seal and preserved through edits and
tracker storage. Manual imports remain explicitly unverified. Current limitations
include custom Greenhouse domain binding and aggregator-to-original resolution;
those live-source gaps cannot silently pass this production gate. See
[source freshness verification](evidence/SOURCE_FRESHNESS_VERIFICATION.md).
