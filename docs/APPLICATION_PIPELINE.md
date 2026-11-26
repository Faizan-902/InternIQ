# Full application workflow

agent/pipeline.py adds the verification and approval stages to the existing bounded discovery loop. build_search_loop_graph retains its existing search-only behavior.

The full graph executes perceive, plan, act, observe, vet, rank, generate, approve, and record. Search can repeat within the existing budget. A stopped planner now terminates the search branch.

Only eligible listings with no risk flags enter the shortlist. Unknown and ineligible records retain their reasons in the run state. Generated packets include claim audits and factor explanations.

## Human review

build_application_graph accepts an ApplicationTracker and an optional LangGraph checkpointer. Every run needs a unique configurable.thread_id. The default checkpointer is in memory and lasts for the process lifetime. Pass a durable checkpointer to retain paused runs across restarts.

The graph interrupts with the review packets. Resume using a LangGraph Command whose resume payload follows tools.schemas.Approval. The run ID and listing must match. Supported actions are save_draft and update_tracker. update_tracker records the student's confirmation that they manually submitted the application. Edits require a new audited review. Reject, cancel, and edit decisions create no tracker event.

Eligibility, risk signals, and claim grounding are checked again after the pause. Expired or invalid packets cannot be recorded. A deterministic run/listing/action event key prevents duplicate application events on retry.

## Python API

Install requirements.txt and run the local service.

    .venv/bin/uvicorn backend.main:app --host 127.0.0.1 --port 8000

POST /api/agent/run accepts profile and preference using the Python Pydantic schemas, plus optional listings, csv_content, source_config, and max_packets. This is the Python API contract. The Next.js portal has its own profile schema and routes.

The event stream emits progress updates followed by approval_required with runId and packets, or complete when there is nothing to review. POST /api/agent/runs/{runId}/resume accepts the Approval payload. A second concurrent decision or a decision for another run is rejected. DELETE /api/agent/runs/{runId} releases a completed or paused run. A run can fail or disconnect, in which case its status is retained until deletion.

The service is intended for local single-user operation. Paused runs live in process memory. The tracker persists to SQLite. A production multi-user service requires authentication, isolation of per-user state, and a durable checkpointer.

Legacy catalog responses now evaluate the demonstration corpus against available facts. Imported CSV sources are retained for the current process. Fixture records carry benchmark provenance and their URLs have not been certified as employer-owned. Tracker routes require confirmed=true for writes and store actual SQLite events.
