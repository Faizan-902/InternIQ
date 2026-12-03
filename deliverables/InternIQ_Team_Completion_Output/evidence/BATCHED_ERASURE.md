# Workspace deletion round trips — 3 December 2026

A real hosted acceptance reached all 22 functional checks but one cleanup request failed. Its exact synthetic workspace was recovered and deleted; that failure remains in the original receipt. The HTTP failure cause was not established by the old receipt.

Inspection found that deletion interleaved reads and writes for each table. The Neon adapter flushes queued writes before a SELECT, causing repeated HTTP requests. A local-to-Neon baseline on one empty synthetic workspace used 32 SQL HTTP requests and took 6.763 seconds, excluding tracker initialization.

Revision 07824db closes the workspace, revokes both legacy bare and namespaced run checkpoints before counting, collects table counts in one UNION ALL query, deletes checkpoint data before run identifiers in one atomic HTTP batch, and marks the workspace deleted. The final comparison used six requests and took 0.976 seconds. These are two individual observations, not a percentile, representative benchmark or proof of the earlier hosted failure cause. The five-request intermediate version is retained in the receipt; the final version intentionally performs early revocation separately.

The change retains parameterized workspace identifiers, closure guards, deletion counts, checkpoint revocation, other-workspace isolation and repeatable deletion. Managed relational/checkpoint erasure is distinct from subsequent per-instance cache cleanup and external provider/device deletion limits. Hosted workflow purging can still be busy; no unconditional availability claim is made.

Two new tests cover the fixed round-trip budget and actual SQLite ownership/checkpoint behavior. All 578 Python tests passed locally. Production acceptance and Linux CI receipts are separate evidence; the timing receipt alone does not prove either.

The acceptance tool now records cleanup HTTP status, duration and sanitized exception class, and retains only the identifiers of its own created workspaces in a private ignored ledger for scoped recovery. It stores no session cookie in that ledger.

Evidence: [benchmark receipt](evidence/batched-erasure-benchmark.json). SQL behavior: [PostgreSQL 15 INSERT](https://www.postgresql.org/docs/15/sql-insert.html), [official Neon transaction configuration](https://github.com/neondatabase/serverless/blob/main/CONFIG.md). The unchanged HTTP batch contract is implemented in tools/persistence.py.

Hosted startup initially returned 503 before creating a workspace; later strict readiness returned 200. The next hosted-extraction acceptance failed its extractor assertion after four checks, while its sole disposable workspace deleted successfully with HTTP 200 in 0.960 seconds. That receipt does not establish successful hosted extraction or all workflow checks. A separate normal document-text-path acceptance is identified explicitly, with hosted agent generation still required. The default hosted-extraction check remains strict.

Normal website document-text parsing acceptance on runtime 07824db passed all 22 functional checks with actual Gemini 2.5 Flash generation, audit/edit rejection, approval, owner isolation, preparation and retention. Both test workspaces deleted through HTTP 200 in 1.158s and 0.859s; no manual recovery. The separate hosted-extraction check failed and remains in its own receipt. These two cleanup measurements do not establish sustained reliability. Receipt: evidence/production-acceptance-batched-erasure-text-workflow.json.
