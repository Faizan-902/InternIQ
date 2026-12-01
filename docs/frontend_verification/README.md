# Frontend correction and organization — verification

Verified 1 December 2026. Source commit and per-file hashes are in `source_manifest.json`. These checks use synthetic engineering data. They are not student pilot results, independent relevance review, live-source authorization evidence or proof of achieved project targets.

## Changes

- One canonical frontend directory: `web/`. Portal screens are grouped under `src/features/`, browser requests under `src/lib/api/`, and Python transport/mapping/review under `src/server/workflow/`.
- Profile education/skill fields and career preferences are separate components. Shared navigation delegates portal routing and hydration to `StudentWorkspace`.
- Editor loading completes before its saved-packet dependency changes. Unsupported edits remain visible and block approval.
- Graph adapters preserve unknown/absent skills, coverage, weights, backend/revision, source provenance and generation audits. They do not infer that every project used every profile skill. Structured confirmed evidence is used consistently by both Python paths.
- Graph routes require an owned saved workspace, same-origin mutations and matching profile revision. Fresh server checks precede approval. Packet attestations survive workspace saves; approval records remain server-owned.
- The latest team tracker synchronization, scoped persistence, exports, source controls and reminder improvements were preserved during conflict resolution.
- Required stipend and uncertain GPA-scale controls reach the eligibility engine; default weight metadata uses the canonical 0.35/0.35/0.20/0.10 values.
- Unknown retrieval timestamps are normalized at the frontend service boundary. PostgreSQL deletion tombstones use an explicit text parameter type.
- The deployed verification bundle was refreshed. Authenticated runtime hashes match the merged canonical source.

## Executed checks

| Check | Observed result | Evidence |
|---|---|---|
| Python regression | 304 passed | `python_tests.txt` |
| Pure frontend adapter tests | 6 passed | `adapter_tests.txt` |
| Stateless website suite | 6 passed: 4 structural checks and 2 real HTTP/Neon integration tests; graph test skipped in this mode | `web_api_tests.txt` |
| Full graph website integration | 1 executed and passed separately; actual node stream, edit/version check, rejection, approval, Neon reload and workspace isolation | `graph_integration.txt` |
| Deletion failure/retry | Backend unavailable: 503 with workspace retained; after restart: 200, then old workspace access 401 | `deletion_recovery.json` |
| Frontend production build, type checking and lint | Passed with Node.js 22 | `production_build.txt` |
| npm audit | 0 known findings | `npm_audit.json` |
| Browser | Sample profile → explicit confirmation → discovery → editable packet → unsupported edit rejected visibly; no console errors observed | Manual browser verification |
| Responsive profile | Checked at 320, 768, 1024 and 1440 CSS pixels; page width equalled viewport width at each size | Manual DOM measurements and mobile screenshot inspection |

A temporary workspace-save failure was recovered through the visible retry control. No application was submitted.

The local graph smoke test uses TF-IDF fallback and deterministic generation. An initial macOS native OpenMP conflict prevented the model-enabled backend run; no unsafe duplicate-library override was used. Passing fallback integration does not certify model-enabled full-graph hosting. Python regression used `OMP_NUM_THREADS=1`. No new live-model or real participant evaluation is claimed.

The deployed Vercel website can use the stateless service. Full persistent graph hosting still requires a separately configured backend. Read `web/README.md` for the code walkthrough and exact configuration boundaries. Earlier evaluation artifacts remain version-specific and were not overwritten.
