# Full application workflow

agent/pipeline.py adds the verification and approval stages to the existing bounded discovery loop. build_search_loop_graph retains its existing search-only behavior.

The full graph executes perceive, plan, act, observe, vet, rank, generate, approve, and record. Search can repeat within the existing budget. A stopped planner now terminates the search branch.

Only eligible listings with no risk flags enter the shortlist. Unknown and ineligible records retain their reasons in the run state. Generated packets include claim audits and factor explanations.

## Human review

`build_application_graph` accepts an `ApplicationTracker` and an optional LangGraph checkpointer. When using a disk-backed `ApplicationTracker`, it defaults to `HybridSqliteCheckpointer` (dual sync `SqliteSaver` + async `AsyncSqliteSaver` with SQLite WAL mode) so paused runs survive backend restarts.

The graph interrupts with the review packets and excludes human review pause duration from the automated `ExecutionBudget` execution timeout. Resume using a LangGraph `Command` whose resume payload follows `tools.schemas.Approval`. The run ID, `workspace_id`, `profile_id`, and `packet_version` must match. Supported actions are `save_draft`, `update_tracker`, `reject`, `cancel`, and `edit`. `update_tracker` records the student's confirmation that they manually submitted the application. Edits call `ClaimVerifier`, increment `packet_version`, and require a fresh audited review. Reject, cancel, and edit decisions create no tracker event.

Eligibility, risk signals, and claim grounding are checked again after the pause. Expired or invalid packets cannot be recorded. A deterministic run/listing/action event key prevents duplicate application events on retry.

## Python API

Install requirements and run the backend service (with `INTERNIQ_BACKEND_API_KEY` set in production):

    .venv/bin/uvicorn backend.main:app --host 127.0.0.1 --port 8000

`POST /api/agent/run` accepts `profile` and `preference` using the Python Pydantic schemas, plus optional `listings`, `csv_content`, `source_config`, `max_packets`, and `use_feedback_weights`. `WorkflowService` isolates runs per `X-InternIQ-Workspace` header using `workspace_runs`.

The SSE event stream emits live node progress updates (`perceive`, `plan`, `act`, `observe`, `vet`, `rank`, `generate`, including real `replan` cycles) followed by `approval_required` with `runId` and versioned packets, or `complete` when finished. `POST /api/agent/runs/{runId}/edit` re-verifies edited bullets/cover letters and bumps `packet.version`. `POST /api/agent/runs/{runId}/resume` accepts the `Approval` payload (rejecting stale `packet_version` with `409`). `DELETE /api/agent/runs/{runId}` deletes a single run, and `DELETE /api/workspaces/{workspaceId}` purges all SQLite checkpoints, `workspace_runs`, FAISS embeddings, and SQLite records for that workspace.

Legacy catalog responses now evaluate the demonstration corpus against available facts. Imported CSV sources are retained for the current process. Fixture records carry benchmark provenance and their URLs have not been certified as employer-owned. Tracker routes require confirmed=true for writes and store actual SQLite events.


### Durable preparation for another selected listing

In the local production-agent worktree, `operation` is `discover` (default) or
`prepare_packet`. The latter requires exactly one listing, `max_packets=1`, and no
CSV or source configuration. Its graph path is Perceive → Vet → Rank → Generate →
Approve → Record; it does not rerun discovery. The Next.js `POST /api/agent/packet`
resolves the selected listing from the owned saved workspace and returns an SSE
stream of real worker events. New packets have their own run IDs. Edits and
explicit decisions use that run's existing `/edit` and `/resume` contracts.
`drafts/generate` now aliases this SSE preparation path; callers expecting its
former stateless JSON response must migrate. Production `drafts/verify` and direct
tracker `Packet Approved`/`Applied` writes are rejected. Other tracker stages and
notes retain their existing confirmed update routes.

These are local uncommitted changes, not a declaration of hosted deployment.
See [the current verification evidence](production-agent/evidence/SELECTED_PACKET_VERIFICATION.md).
