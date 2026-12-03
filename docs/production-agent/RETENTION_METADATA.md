# Deleted workspace content and retained revocation metadata

Deletion erases the workspace content tables and run checkpoints listed in its receipt. SQL closure prevents a deleted workspace from accepting late writes. Per-instance FAISS/cache cleanup is separate; downloaded copies and provider-managed backups are outside application deletion control.

Two minimal operational tables intentionally remain:

| Table | Retained fields | Purpose |
|---|---|---|
| workspace_lifecycle | Workspace identifier, closure status and creation/expiry/deletion timestamps | Reject late writes and access to closed or expired scopes |
| revoked_checkpoint_threads | Legacy or namespaced checkpoint thread identifier | Reject checkpoint replay after content erasure |

These identifiers are pseudonymous operational metadata, not anonymous data. They contain no resume text, profile fields, application drafts or interview answers. The code currently has no automatic removal policy for these revocation rows. A future bounded-retention design must preserve rejection of late writes and checkpoint replay; none is claimed here.

Earlier wording claimed every application-managed database record was erased. That was too broad because the revocation metadata remained. The receipt, export notices and website privacy text now distinguish content erasure from these retained identifiers. No erasure logic, permissions, cookie policy or retention duration for workspace content changed. The legacy delete_all_user_data method name is retained for compatibility and its docstring no longer claims legal compliance.

Verification: the existing deletion/lifecycle/batching suites passed 21 tests, including other-workspace isolation, repeat deletion, checkpoint revocation and rejection of delayed writes. Typecheck and lint passed for the copy update. Full runtime CI receipts identify their own source revisions. No new legal-compliance certification or fully anonymous retention claim is made.
