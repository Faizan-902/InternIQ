# Current release status — 3 December 2026

Live portal: https://interniq-sigma.vercel.app. The deployed design uses the private Python engine, one 2 GiB workflow daemon in Singapore and shared Neon storage for records, queues, checkpoints, source cache and quotas. No paid plan change was made. See `HOSTED_RELEASE.md` for earlier release evidence and `evidence/CURRENT_COMPLETION_AUDIT.json` for current boundaries.

## Verified software and live search

- Current source: 572 Python tests pass on Python 3.11.15 macOS. The latest frontend verification passed 76 tests, typecheck, lint and build. Earlier Linux image tests remain historical packaging evidence.
- A browser run on the deployed website uploaded the supplied résumé, extracted graduation year 2029 from its education table, confirmed the profile and retrieved 73 live postings. Nine skills-based candidates had explicit eligibility review reasons; these are not nine verified eligible opportunities.
- Discovery reads four configured Greenhouse and six Lever employer boards plus authorized Himalayas keyword search. Country, internship, expiry, rate and quota filters apply. Apply URLs are preserved and attribution is visible. Adzuna is disabled because no authorized account is available. No LinkedIn or Glassdoor connector is enabled.
- The current runtime revision `0749bed` passed all 22 hosted acceptance checks with disposable synthetic workspaces: Gemini generation, unsupported edited-claim blocking, explicit approval, duplicate rejection, tracker persistence, isolation, preparation, retention and cleanup. Both test workspaces were deleted successfully. Earlier provider failures remain recorded; this successful run does not establish sustained availability.
- Real structured-output requests passed on Gemini 2.5 Flash and 3.5 Flash-Lite. The configurable fallback uses the second model only for transient HTTP failures within the existing two-attempt limit. Metadata records the actual model. Production forbids silent deterministic generation. A passing component request is not sustained service reliability evidence.

Private match feedback is available through discovery details. It is scoped to the cookie owner and owned discovery checkpoint before packet approval. The Profile opt-in enables bounded heuristic adjustment for eligible-result ranking. Repeated assessments use the latest signal per role; the provenance is content-versioned. Feedback is included in export, expiry and deletion. See [feedback contracts](FEEDBACK_SPEC.md).

## Operating limits

Hosted graph execution has a 90-second active budget, a bounded candidate batch and tool-call limits. Default local graph execution remains 30 seconds. Missing or ambiguous requirements stay UNKNOWN; no eligible result or employer legitimacy is fabricated. Source freshness and skills relevance are distinct from complete academic eligibility. No automatic applications are submitted.

Retention manual dispatch and persistent-host maintenance have passed. Daily GitHub/Vercel schedules are configured; their automatic daily events have not yet been observed. SQL revocation blocks closed workspace access before eventual per-instance vector-cache erasure. Downloaded copies are outside application control.

The continuous 2 GiB daemon consumes 48 GB-hours/day and may exhaust Hobby allowances before month end. Monitor usage and provider limits. Neither uninterrupted hosting nor a security certification is established.

## Academic evidence still outstanding

Real participant timing observations, independently reviewed relevance labels, actual team contributions, complete individual AI-use disclosures and the institutional report-length rule require external evidence. The authored failure protocol records 7/10 full recoveries and 3/10 safe escalations; it does not achieve the proposed 90% recovery target. All academic success targets remain proposed unless a specific measured protocol supports a result. Original PDFs remain unchanged.

Deployed browser follow-up on revision `ee2282a` passed résumé upload, default-off/editable feedback opt-in, visible feedback submission, full reload restoration and mobile layout. It retrieved 73 live postings; all nine résumé skill matches remained after reload. The private test workspace was deleted with HTTP 200. Receipt: `evidence/browser-feedback-restoration.json`. Review-needed results currently lack canonical graph relevance scores; this report-alignment item remains under review and must not be confused with eligibility approval.
