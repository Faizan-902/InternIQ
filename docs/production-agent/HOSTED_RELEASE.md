# Hosted release evidence — 3 December 2026

The production portal is https://interniq-sigma.vercel.app. Revision 6167aee was deployed as dpl_E1DJsZY98BrKpUWZNrFJSUwzeFzL. The frontend uses a private Python engine and a separate Singapore daemon with shared Neon PostgreSQL. Gemini is configured server-side. Preview deployments are disabled and the older verification project is paused.

The actual hosted acceptance receipt `evidence/production-acceptance-complete.json` records 17 checks with synthetic data, including real Gemini generation, unsupported claim blocking, explicit approval and duplicate rejection, isolation, preparation, retention and cleanup. Browser testing additionally verified a saved approved packet after reload. These are software checks, not a student study. Earlier failed receipts are retained.

Automatic hosted maintenance removed an already-expired synthetic workspace; the daily GitHub job was manually dispatched successfully. An automatic daily GitHub or Vercel cron event has not yet been observed. A restart command was accepted but the replacement was not observed within the test window; that test failed. A separate controlled scale-down and reset produced a new daemon and restored health, but did not test a crash during an active node.

Two health requests reported the backend unreachable before later recovering. A five-second frontend health timeout was shorter than the observed startup duration; commit 7014c55 increases that limit to 30 seconds. Deployment dpl_Ggth4kKTkM9KKgHuDFtBmmrUvyaY reached Ready and received the production alias. The first observed startup probe returned the actual backend response in 12.6 seconds with the worker still starting. The subsequent probe returned HTTP 200 in 1.1 seconds with a live worker. This does not establish the root cause of all startup failures.

Continuous 2 GiB daemon usage may exhaust Hobby allowances before month end. Adzuna is disabled without an authorized account; Greenhouse and Lever coverage is limited to configured employers. Participant timings, independent labels and attribution of individual team contributions remain outstanding. No automatic job applications are submitted.
