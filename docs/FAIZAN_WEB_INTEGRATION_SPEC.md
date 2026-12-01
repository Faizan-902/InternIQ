# Faizan web verification integration

Scope approved in the user's task: authoritative Python ranking, three-state skill evidence, server-side eligibility/risk and claim approval gates, explicit generation provenance, current software acceptance and reproducibility evidence. Real participant collection remains pending.

## Design

- Reuse `tools/ranker.py`, `tools/eligibility.py`, `tools/scam_check.py`, `tools/docgen.py` and `agent/verifier.py` through a stateless authenticated Python verification service. This is not deployment of the entire LangGraph orchestration service.
- Next.js remains the browser-facing service. Service credentials stay server-side; failure to reach verification fails closed. No TypeScript replacement ranker or claim verifier may silently take over.
- Neon remains workspace storage. Server-owned tracker records are separated from browser snapshots. Explicit confirmation, current eligibility/risk checks and a fresh Python claim audit precede packet approval or marking applied. Other application stages require an existing confirmed application.
- A profile review action confirms student-supplied facts. Parsing alone never confirms them. Positive, negative and unknown skills remain distinct. All four Python factors, effective weights, backend/revision and coverage are exposed.
- Hosting omits torch/model weights and reports the actual TF-IDF semantic fallback. Generation defaults explicitly to deterministic profile-grounded output; the laptop's local Ollama is not configured as an online provider.
- Build a minimal deployment bundle from the canonical source files with SHA-256 manifests, rather than maintaining a second Python implementation. Keep the Python 3.11 local environment; record the provider-supported hosted runtime separately.

## Acceptance

Compare portal ranking with direct canonical Python calls on the same input. Reject unsupported edited claims, expired/ineligible/risky approvals, forged snapshot approval flags, cross-session access and duplicate record creation. Cover shorter lists, missing deadlines, explicit absence, sparse evidence, provider failure, deletion and reload. Execute regression and evaluation commands against the integrated source, report raw counts and limitations, and preserve previous evidence rather than overwriting it.

## Other-member boundaries

Full LangGraph website pause/resume, planner wiring, FAISS persistence, source authorization and connector hardening remain their owners' tasks. The verification-service integration must not present those as completed. No application submission exists.
