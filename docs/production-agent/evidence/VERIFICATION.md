# Executed verification for the current local increment

- Python 3.11.15: **351 passed** (JUnit receipt: `python-tests.xml`). These are software tests, including synthetic fixtures; they are not a real participant study or proof of hosted-provider success.
- Node 22.23.5: **17 unit tests passed**; TypeScript, ESLint and the Next.js production build passed.
- Native npm audit: **0 reported vulnerabilities** for the lockfile at this check. This does not prove that all application security requirements are complete.
- Targeted Ruff checks passed for the new runtime/provider/search/extraction modules and their new tests. Python compilation and `git diff --check` passed. Repository-wide Ruff compliance has not been established.
- Actual pinned MiniLM execution: two distinct role inputs produced distinct 384-dimensional vectors. See `semantic-runtime.json`. Deployment images/hosted embeddings remain unverified.
- Five local HTTP checks: backend résumé upload 200, mounted canonical ranker 200 with missing deadline preserved as UNKNOWN, synthetic Neon workspace creation 200, Next.js-to-Python table-DOCX upload 200 with unknown GPA scale preserved, and cross-origin upload 403. Development used explicit deterministic/rules mode, not a successful hosted LLM. See `local-http.json`.
- The local profile UI was visually inspected: consent wraps readably, the missing scale is shown as Unknown / not stated, and experience has an editable review field. Full responsive and complete agent-flow browser acceptance remains pending.
- Actual hosted-model probe: 403 `customer_verification_required`; no LLM completion obtained. See `hosted-provider-blocker.json`.
- Source/model contract mocks are not live source/model results. No actual student timings, independently reviewed labels, achieved report targets, production deployment, commit or push are claimed.

These receipts cover this increment, not the full definition of done. See `../LOCAL_IMPLEMENTATION.md` for unfinished requirements and configuration.
