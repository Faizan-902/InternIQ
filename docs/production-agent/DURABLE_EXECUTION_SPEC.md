# Durable workflow acceptance contract

The LangGraph remains the only production orchestrator. HTTP streaming becomes an owned view of persisted events rather than the owner of graph execution.

## Selected-packet preparation

`operation=prepare_packet` starts a new owned durable run for exactly one selected
listing, with `max_packets=1` and no CSV/discovery configuration. The Next.js server
resolves that listing from the saved owned workspace; client listing bodies are not
authoritative. Its actual path is Perceive → Vet → Rank → Generate → Approve → Record.
It does not display or execute a new search for an already selected opportunity.
Eligibility, scam and claim checks are repeated, and the review/record nodes,
checkpoints, leases, quotas, expiry, deletion and replay behavior are shared with
discovery runs. Expired, unknown, risky or previously applied listings cannot acquire
a normal eligible packet through this operation.

Additional shortlist entries outside the discovery packet limit use this operation,
with the resulting packet's own run ID. Edits after a closed review first establish
a new review and are then independently audited. Production stateless draft editing
and direct `Packet Approved`/`Applied` tracker writes are rejected; manual submission
confirmation uses a graph approval command and does not submit any application.

## Shared execution controls

- Persist initial inputs and approved resume commands before returning a run ID. Browser disconnects cancel only the subscriber. No job is considered complete merely because an HTTP stream ended.
- A database-backed single-writer worker lease serializes normal execution in the current FAISS/checkpoint deployment. Per-run leases and conditional writes fence event/status updates. Recovery is at-least-once from the last committed LangGraph checkpoint, with at most three graph execution attempts per operation. A fourth administrative claim records retry exhaustion without accessing the graph. Model/tool work in an unfinished node may repeat; no exactly-once external execution or distributed checkpoint fencing is claimed.
- Approval interrupts remain paused. Only a validated student command may resume them. A checkpoint with pending work is not automatically labeled awaiting approval; inspect actual interrupt state. Edit/resume mutations acquire the same durable review lock, and stale packet versions are rejected under that lock.
- Persist ordered, workspace-owned events with cursors and replay them on reconnect. Initial queueing, actual node execution, re-planning, interruptions and terminal failures must be distinguishable. All event history, queued inputs and commands are private, exportable and erasable with the workspace.
- Production uses a persistent worker process, not an assumed background task inside a Vercel request. Development may run an inline worker on its persistent API event loop. Queues survive process death; expired leases allow bounded recovery. SQLite uses a persistent shared disk; API/worker replicas on separate hosts require the shared PostgreSQL/Neon backend. The selected FAISS writer remains globally serial.
- Verify disconnect, process/service restart, checkpoint resume, lease exclusion, retry exhaustion, event replay/cursor ownership, edit/approval races, no pre-approval tracker write, idempotent recording, deletion and bounded quotas. Test mocks/synthetic profiles are not live AI proof.

Official interfaces: https://docs.langchain.com/oss/python/langgraph/interrupts and https://docs.langchain.com/oss/python/langgraph/persistence ; atomic conditional updates follow SQLite/PostgreSQL UPSERT semantics. No deployment is authorized by this change.

## Approval-time source freshness contract

For production packets with a supported Greenhouse/Lever posting reference, capture
an independently fetched, record-bound source digest before generation. The source
ID, title, full normalized description, location and supplied structured deadline
must agree with the reviewed snapshot. Refetch through authorized, pinned-IP,
bounded GET transport immediately before recording. A changed digest, mismatched
snapshot, failed lookup or missing baseline prevents a tracker event and requires
fresh discovery/review. Do not silently refresh facts under an existing approval.
Do not label a transport failure as closure or verify employer identity from ATS
presence. Manual CSV/URL inputs remain explicitly unverified; unsupported live
aggregator/original-link resolution remains pending and cannot bypass the live-source
gate by claiming a verified source. Development fixtures may inject the verifier;
production has no flag that disables this requirement.

## Shared provider reservations and readiness correction

Daily provider quota and minimum request interval must be accepted or rejected in
one conditional database UPSERT on a provider-keyed ledger. Carry forward existing
quota/interval usage before switching; reject invalid limits and backward clocks.
Rejected reservations must not consume quota or advance the interval. SQLite and
PostgreSQL must enforce the same rules under concurrent independent instances.

Health reporting must propagate actual backend readiness, distinguish configured
provider access from a successful live completion, and observe worker heartbeats
rather than treating an inline-worker flag or the transient graph-writer lease as
proof that a worker is alive. No health probe sends profile data or paid model calls.
