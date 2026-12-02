# Production agent objective and acceptance map

Source: user goal-objective.md, read 2 December 2026. Existing report and HumanBot presentation remain the product specification. Work is local; no commit, push or deployment is authorized by this objective. Existing UI and team modules are retained.

| Module | Required final behavior | Proof required |
|---|---|---|
| hosted-model | Configurable hosted LLM, structured output, validated function calls, limits and sanitized failures; no silent deterministic production fallback | Real authenticated provider calls plus malformed/refusal/429/timeout tests; recorded model and usage |
| agent-discovery | LangGraph owns perceive→plan→act→observe→vet→rank→generate→approve→record; observation-driven replanning capped at three | Two distinct goals cause different actual query/tool executions; empty/failing sources produce real re-plans |
| authorized-sources | Broad query APIs and employer feeds with terms, timestamps, original links and per-source health | Live read-only runs and permission/capability register; no unauthorized scraping |
| resume-intelligence | AI extracts identity, academic details, skills, projects and experience with exact document evidence; missing facts stay unknown and require confirmation | Diverse real PDF/DOCX layouts; invented/mismatched values rejected; user approval gates |
| eligibility-ranking | Hard eligibility and genuine embeddings; uncertainty, factors, unknown skills and coverage visible | Class-wise fixtures, model/runtime identity and changed-profile ordering checks |
| listing-verification | Freshness, original URLs, identity evidence, deduplication and heuristic scam signals | Live source provenance and adversarial URL/duplicate/stale cases |
| application-studio | Role-specific ATS materials; every factual claim checked against confirmed evidence | Actual model output, full claim audit, edited packet rejection and explicit approval |
| preparation | Personalized interview questions, assessments and evidence-based preparation recommendations | Distinct profiles/roles yield distinct structured outputs, scored answers and no invented experience |
| memory-tracker | Isolated profiles, goals, runs, checkpoints, feedback, applications and deadlines | Restart/reconnect, cross-user negatives, idempotency, full managed-store deletion |
| frontend | Existing UI reaches real backend; streams actual node/tool/replan/failure events | Browser résumé→goal→live results→audit→approve→tracker; no fixed progress sequence |
| operations | Durable/background execution, retries, caching, quotas, security and PII-safe observability | Restart/failure injection, bounded budgets, native dependency audits, measured logs/metrics and production build |

Build order: hosted-model → authorized-sources → agent-discovery → resume-intelligence and preparation → frontend/operations → integrated verification. Existing deterministic eligibility/security calculations are preserved. Deterministic model/planner behavior is permitted only as explicitly selected development/test mode, not the production default.

## Commands and evidence policy

- Backend: `.venv/bin/python -m pytest -q`; targeted Ruff checks on new/modified modules.
- Frontend: Node 22; `npm ci --ignore-scripts`, `npm run test:unit`, `npm run typecheck`, `npm run lint`, `npm run build`, `npm audit`.
- Integration: start authenticated FastAPI and Next.js locally using dedicated synthetic test workspaces, then execute HTTP and browser checks. Real student documents must not be transmitted to external models without explicit provider consent.
- Live proofs report actual source/model/runtime, queries, counts, failures, limits and hashes. Mock tests establish contracts only. Existing evaluation artifacts are historical; new runs use separate output directories.
- Missing credentials are an explicit configuration blocker, never replaced by invented jobs, fake scores, generated URLs or apparent success.
- Completion requires every row above to have direct execution evidence. Work remains active otherwise.
