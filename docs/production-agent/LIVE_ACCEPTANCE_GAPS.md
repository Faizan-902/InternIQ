# Live acceptance completion plan — 3 December 2026

The goal remains a complete production-quality internship assistant, not a component-only demo. Keep every row of OBJECTIVE_AND_ACCEPTANCE.md in scope.

Current direct evidence: Gemini plans two distinct goals and performs quoted extraction, grounded drafting and preparation; all four component checks passed in six authenticated requests. This does not establish a full browser or hosted release. Greenhouse Figma returned real postings; unbounded Lever Palantir exceeded 5 MB. Its documented commitment filter returns 46 internship postings under 1 MB without increasing the limit.

## Source and eligibility completion slice

Trust boundaries: public source JSON/HTML/requirements, model outputs and user-supplied CSV URLs. Never synthesize application URLs, treat Internal as Intern, discard Lever requirements lists, infer GPA scales or guess deadlines. Keep human approval and three-state eligibility. Unparsed academic or work-authorization constraints require review rather than false eligibility. Exact explicit requirements may be normalized with quoted source evidence; this is conservative extraction, not comprehensive legal/semantic eligibility certification.

Implementation sequence:
1. Provider-specific Gemini wire-schema simplification; original Pydantic validation remains mandatory (done, live checked).
2. Bounded Lever commitment filtering, complete descriptions and matching freshness canonicalization; CSV requires an actual safe source/user URL.
3. Conservative source requirement normalization and review flags; propagate through website and persisted snapshots. Include explicit deadline/GPA/year tests, ambiguous clauses and matching GPA scales.
4. Internship-only live discovery and real per-source trace, without misrepresenting employer-feed filtering as broad search. Adzuna account credentials remain required for broad query acceptance.
5. Run actual Gemini-backed local website flow, production graph failure/recovery checks, fresh complete regressions, reproducibility and presentation artifacts.
6. Review concrete release configuration and remaining authorization before any commit, push, hosted migration or deployment, preserving the user's prior publication restriction.

Verification: pytest unit and graph/source tests; Node unit/typecheck/lint/build; actual live bounded source receipts; synthetic-only consented provider/browser checks; no real participant findings invented. Retain failed attempts alongside successful repeated evidence. The full goal stays active until release and requirement-specific proof exist.
