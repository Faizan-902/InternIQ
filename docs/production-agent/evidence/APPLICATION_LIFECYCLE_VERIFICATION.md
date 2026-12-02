# P05 — Role-Specific Packet Generation & Claim/Approval Matrix Verification

## Executed Matrix (`application-lifecycle-matrix.json`)
Executed locally via `.venv/bin/python scripts/verify_application_lifecycle.py` and `tests/unit/test_workflows_api.py::test_role_specific_ats_packet_matrix_and_claim_audit`:
- Generated distinct, role-specific packets for `gh_ml_1` (`AlphaAI`, Greenhouse) and `lv_be_1` (`BetaCloud`, Lever).
- Audited edited draft with unsupported assertion -> bumped `version` to `2`, set `profileFactsVerified=false`.
- Rejected stale `packet_version=1` with HTTP `409`.
- Executed explicit `reject` -> `0` tracker events persisted.
- Audited repaired draft (`version=2`, `profileFactsVerified=true`) -> `update_tracker` -> `1` `applied` event persisted.

## Scope & Online Build Boundary
- Source-freshness HTTP refetch checks against live external Greenhouse/Lever boards and hosted LLM packet generation require live deployed credentials and online Vercel/Render verification (`hosted-provider-blocker.json`).
