# Authoritative session expiry and idle cleanup

The frontend workspace row owns the browser session deadline. Server-to-server owned requests must carry that database deadline, never a client-supplied body value. The backend binds a workspace to the earlier of its existing deadline and the trusted frontend deadline; later requests cannot extend it. Expired identities stay closed. Authentication must precede deadline processing.

Expired frontend rows remain inaccessible, but must not be erased before backend cleanup succeeds. A protected scheduled route selects a bounded batch, requests backend erasure, then deletes that exact still-expired frontend row so foreign-key cascades remove approvals/tracker data. Failure retains the row as a retry target. Concurrent/repeated cleanup must be idempotent. No resume or private snapshot belongs in cron output/logs.

Configure a daily Vercel schedule and CRON_SECRET authentication, with a bounded wall-time/batch budget. This configuration does not establish deployment or actual scheduler execution. The persistent backend retains its independent five-minute maintenance pass. Daily scheduling creates a documented physical cleanup delay even though logical access expires at the exact deadline.

Verify deadline propagation, invalid/expired deadlines, shortening without extension, authenticated ownership, backend failure/retry, SQL cascades, expired access denial, and actual local Next.js→backend behavior. Hosted Neon/scheduler execution requires separate evidence. No production migration or deployment is performed here.
