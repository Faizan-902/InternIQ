# Private match feedback

Implements the report's FR-10 and episodic-memory feedback requirement through the deployed website. This is student opinion, not independently reviewed relevance ground truth. It must not be imported into the academic evaluation as independent labels.

## Student workflow

Discovery details provide an optional assessment (good match, poor match or irrelevant) and a reason of at most 500 characters. Saving is an explicit user action. The next visit restores the latest saved assessment. The Profile option to use feedback-adjusted weights is off by default; changing it requires profile reconfirmation through the existing workflow. Hard eligibility, risk and approval rules always remain mandatory.

The canonical graph's relevance ranker may use feedback only when opted in. Review-needed roles can receive relevance scores, but only eligible, risk-cleared IDs enter draft generation. Effective weights and score factors remain inspectable. The adjustment is a bounded, uncalibrated heuristic: skill mentions in reasons increase the skill factor; positive role/domain mentions increase semantic weight. A reason without those signals does not change weights. No model, demographic inference or hidden preference overwrite is involved. This heuristic is not a demonstrated quality improvement.

## Contracts and ownership

- Browser GET `/api/feedback?opportunityId=...` and POST `/api/feedback` use the existing private session. POST requires same origin, a strict schema and `confirmed: true`.
- Next.js selects the run identifier from the owner's saved snapshot rather than accepting a browser-supplied run identifier. The opportunity must be present in that snapshot. Only the configured authenticated private Python service is contacted; redirects, bytes and elapsed time are bounded.
- Python accepts only declared assessment values, bounds identifiers/reasons, enforces workspace expiry and checks opportunity ownership. Before packet approval, it resolves the owned durable discovery checkpoint and confirms that the listing occurs in that run. Already persisted opportunities can be checked directly in the workspace's relational store.
- Writes use the existing shared database quota: 30 accepted submissions per workspace per hour. Rejected/foreign roles do not reserve a feedback write. Text is parameterized, returned as data, never interpreted as an instruction, SQL, HTML or code, and not logged.

## Memory, reproducibility and lifecycle

The existing `feedback` relation stores each assessment with its opportunity ID and workspace. The latest assessment per opportunity supplies one weighting signal; repeated identical submissions cannot multiply that role's influence. Content-versioned weight provenance starts `ranker_v2-feedback-v2-`, with a canonical content hash. A correction changes that provenance even when the number of assessed roles is unchanged. Default weights remain unchanged when the student has not opted in.

Feedback follows the existing 30-day workspace expiry and is included in backend export, workspace deletion and the retention cascade. Reasons may contain personal data; the UI asks users to avoid it. No provider call uses the reason. Provider-managed backups and previously downloaded exports retain the documented external deletion limits.

## Verification

Python checks cover strict input, confirmation, direct ownership, preapproval checkpoint ownership, cross-workspace isolation, shared quota, export/deletion and latest-opportunity influence/versioning. Next.js handler tests cover same-origin rejection, malformed/unconfirmed input, snapshot ownership, private scope forwarding, bounded response validation and a mismatched backend role. Live acceptance and browser receipts must be recorded separately after deployment; unit tests alone do not establish a successful hosted interaction.
