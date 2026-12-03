# Hosted release evidence — 3 December 2026

The production portal is https://interniq-sigma.vercel.app. Revision 6167aee was deployed as dpl_E1DJsZY98BrKpUWZNrFJSUwzeFzL. The frontend uses a private Python engine and a separate Singapore daemon with shared Neon PostgreSQL. Gemini is configured server-side. Preview deployments are disabled and the older verification project is paused.

The actual hosted acceptance receipt `evidence/production-acceptance-complete.json` records 17 checks with synthetic data, including real Gemini generation, unsupported claim blocking, explicit approval and duplicate rejection, isolation, preparation, retention and cleanup. Browser testing additionally verified a saved approved packet after reload. These are software checks, not a student study. Earlier failed receipts are retained.

Automatic hosted maintenance removed an already-expired synthetic workspace; the daily GitHub job was manually dispatched successfully. An automatic daily GitHub or Vercel cron event has not yet been observed. A restart command was accepted but the replacement was not observed within the test window; that test failed. A separate controlled scale-down and reset produced a new daemon and restored health, but did not test a crash during an active node.

Two health requests reported the backend unreachable before later recovering. A five-second frontend health timeout was shorter than the observed startup duration; commit 7014c55 increases that limit to 30 seconds. Deployment dpl_Ggth4kKTkM9KKgHuDFtBmmrUvyaY reached Ready and received the production alias. The first observed startup probe returned the actual backend response in 12.6 seconds with the worker still starting. The subsequent probe returned HTTP 200 in 1.1 seconds with a live worker. This does not establish the root cause of all startup failures.

Continuous 2 GiB daemon usage may exhaust Hobby allowances before month end. Adzuna is disabled without an authorized account; Greenhouse and Lever coverage is limited to configured employers. Participant timings, independent labels and attribution of individual team contributions remain outstanding. No automatic job applications are submitted.

## Current bounded-fallback release

Runtime `1d760c8`, deployment `dpl_HQzc5UVBXogWCfpi4G7LufyX9gpD`, reached Ready and the production alias. All 17 checks in `evidence/production-acceptance-model-fallback.json` passed, including extraction, worker generation, claim edits, approval, records, isolation, preparation and retention. Both disposable synthetic workspaces were deleted. Gemini 2.5 Flash remains primary; the configured 3.5 Flash-Lite alternate is used only after a transient HTTP failure, within two total attempts. The alternate passed real structured drafting and planner function-call checks; the hosted receipt does not establish that fallback was invoked. Earlier failed attempts are preserved. Current source has 568 passing Python tests; the last frontend suite has 70 passing tests.

The final fixture evaluation and reproducibility manifest are in `eval/results/final_integration_2026_12_03/`, with runtime source revision and hashes. Documentation edits made the working tree dirty; no uncommitted runtime edits were present. Recovery alone remains 7/10; 3/10 safe escalations are recorded separately. Real participant evaluation and sustained provider/hosting observation remain outstanding.

## Private ranking feedback release

Runtime `0749bed` reached Ready as `dpl_4nKwiYp2Q987fyV3mY5MKJFV8Yrs`. The new receipt `evidence/production-acceptance-ranking-feedback.json` passes 22 checks, including owned preapproval discovery feedback, explicit submission, reload, export, workspace isolation and deletion. Both synthetic workspaces were deleted. Current Python suite: 572 tests. Frontend suite after the separate saved-discovery restoration correction: 75 tests; its browser receipt is recorded separately. Earlier failed browser attempts exposed a strict locator and a real result-restoration bug; the first failed HTTP cleanup was recovered using the uniquely identified test workspace, and the second test deleted normally. No participant evaluation is claimed.
