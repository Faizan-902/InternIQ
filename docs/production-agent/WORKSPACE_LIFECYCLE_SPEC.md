# Workspace closure and retention contract

Deletion must revoke writes before erasing content. A durable workspace lifecycle row records active, deleting or deleted state and a fixed 30-day backend retention deadline. New writes must never reset that deadline. Database guards, rather than a request-local preflight alone, reject inserts/updates after closure or expiry. PostgreSQL row locks must serialize guarded writes with closure. SQLite uses its serialized write transactions. Global service quota rows are not student workspaces.

Deletion acquires the existing graph-writer lease before revocation and vector cleanup. Busy execution returns a retryable conflict. If cleanup fails, the workspace remains closed and deletion can be retried. Minimal lifecycle revocation metadata is retained to prevent stale identities from recreating erased content; it contains no resume, goal, draft, answer or credentials. No assertion of complete legal compliance follows from this engineering control.

Separate SQLite checkpoint storage must also revoke registry/checkpoint writes. PostgreSQL checkpoint deletion must use exact namespaced thread IDs, not just run UUIDs. Privacy tests must cover late profile/job/preparation writes, expiry, repeated deletion, workspace isolation and separate API/worker behavior. Cross-store closure is recoverable, not an atomic transaction across SQL, files and external services.

Retention maintenance must use the configured backend. Expired workspace cleanup must cover relational data, checkpoints and both vector stores before reporting success. Application-managed files/backups and frontend Neon sessions require their own verified lifecycle coverage; provider backups and downloaded copies are explicit external limits. Missing coverage remains pending.

Primary interfaces: https://www.sqlite.org/lang_createtrigger.html ; https://www.postgresql.org/docs/15/plpgsql-trigger.html ; https://www.postgresql.org/docs/15/explicit-locking.html . No production migration, deployment or publication is authorized by this local implementation.
