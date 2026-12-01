"""
Deterministic Eligibility Verification Engine
Owner: Mohd Faizan Khan (Team HumanBot)
Domain: Evaluation and Verification

Implements FR-05 and Table 5 / Section 7.3 specifications:
- Hard rule evaluation: deadline, graduation year, degree/branch, minimum CGPA, work mode.
- Strict three-state verdict: ELIGIBLE, INELIGIBLE, UNKNOWN.
- Never guesses missing or ambiguous values; treats absent profile/listing info as UNKNOWN.
- Expired deadlines are hard disqualifiers evaluated before ranking.
- Produces auditable EligibilityResult with explicit reasons, evidence, and disqualifiers.
"""

import re
from datetime import date, datetime

from tools.schemas import (
    Education,
    EligibilityResult,
    EligibilityVerdict,
    Listing,
    Preference,
    Profile,
    WorkMode,
)


def _parse_iso_date(date_str: str | None) -> date | None:
    """Safely parse YYYY-MM-DD or ISO format string to date."""
    if not date_str:
        return None
    try:
        clean_str = date_str.strip().split("T")[0]
        return datetime.strptime(clean_str, "%Y-%m-%d").date()
    except (ValueError, TypeError):
        return None


GENERIC_ACADEMIC_TERMS = {
    "engineering", "engineer", "technology", "tech", "btech", "mtech", "bsc", "msc",
    "bachelor", "bachelors", "master", "masters", "degree", "bs", "ms", "be", "me",
    "department", "dept", "studies", "of", "in", "and",
}
OPEN_BRANCHES = {"any", "all", "open", "any branch", "any discipline", "all branches", "all disciplines"}
BRANCH_ALIASES = {
    "cs": "computer science", "cse": "computer science", "it": "information technology",
    "ai": "artificial intelligence", "ece": "electronics communication",
}


def _branch_terms(text: str) -> set[str]:
    text = text.casefold()
    text = re.sub(r"\b([bm])\.\s*(tech|sc|e)\b", r"\1\2", text)
    tokens = re.findall(r"[^\W_]+", text)
    if not tokens or all(token in GENERIC_ACADEMIC_TERMS for token in tokens):
        return set()
    terms = {
        term
        for token in tokens
        for term in BRANCH_ALIASES.get(token, token).split()
        if term not in GENERIC_ACADEMIC_TERMS
    }
    return set() if terms <= {"science", "sciences", "arts"} else terms


def _education_constraints(
    listing: Listing, education: Education | None,
) -> tuple[list[str], list[str], list[str]]:
    passed, failed, unknown = [], [], []
    if listing.eligible_years:
        year = education.graduation_year if education else None
        if not year:
            unknown.append("Candidate graduation year is unspecified in profile")
        elif year not in listing.eligible_years:
            failed.append(f"Graduation year mismatch: {year} is outside {listing.eligible_years}")
        else:
            passed.append(f"Graduation year satisfied: {year} matches {listing.eligible_years}")

    if listing.eligible_branches:
        accepted = [branch.strip().casefold() for branch in listing.eligible_branches]
        if not OPEN_BRANCHES.intersection(accepted):
            branch = (education.branch or education.degree) if education else ""
            if education and not _branch_terms(branch):
                branch = education.degree
            candidate_terms = _branch_terms(branch)
            requirements = [_branch_terms(required) for required in accepted]
            if any(required and required <= candidate_terms for required in requirements):
                passed.append(f"Degree/branch matches required criteria ({listing.eligible_branches})")
            elif not candidate_terms or any(not required for required in requirements):
                unknown.append("Candidate or listing branch is unspecified or ambiguous")
            else:
                failed.append(f"Eligible branch requirement not met: '{branch}' vs {listing.eligible_branches}")

    if listing.min_gpa is not None:
        score = education.cgpa if education else None
        if score is None:
            unknown.append("Candidate CGPA/GPA is unspecified in profile")
        elif education.max_cgpa != 10 or listing.min_gpa_scale != 10 or not 0 <= listing.min_gpa <= 10:
            unknown.append("CGPA/GPA scales cannot be compared from the recorded information")
        elif score < listing.min_gpa:
            failed.append(f"Minimum CGPA not met: {score:.2f} < {listing.min_gpa:.2f}")
        else:
            passed.append(f"CGPA requirement met: {score:.2f} >= {listing.min_gpa:.2f}")
    return passed, failed, unknown


def check_eligibility(
    listing: Listing,
    profile: Profile,
    preference: Preference | None = None,
    current_date: date | None = None,
) -> EligibilityResult:
    """
    Evaluates hard constraints deterministically against student profile.
    
    Invariants:
    1. If any hard constraint fails -> INELIGIBLE (with exact disqualifier).
    2. Expired deadline -> INELIGIBLE.
    3. If required criteria are missing from profile or ambiguous -> UNKNOWN (needs review).
    4. If all evaluated criteria satisfy requirements and no unknowns -> ELIGIBLE.
    """
    if current_date is None:
        current_date = datetime.utcnow().date()

    reasons: list[str] = []
    evidence: list[str] = []
    disqualifiers: list[str] = []
    unknown_factors: list[str] = []

    # 1. Deadline Expiration Check
    deadline_date = _parse_iso_date(listing.deadline)
    if deadline_date:
        if deadline_date < current_date:
            disq = f"Application deadline expired on {deadline_date} (Current reference date: {current_date})"
            disqualifiers.append(disq)
            reasons.append(disq)
            evidence.append(f"Listing deadline: {listing.deadline}")
        else:
            days_left = (deadline_date - current_date).days
            reasons.append(f"Application deadline is valid ({days_left} days remaining until {deadline_date})")
            evidence.append(f"Listing deadline: {listing.deadline}")
    else:
        reason = "Listing deadline is invalid" if listing.deadline else "Deadline is unspecified in listing"
        unknown_factors.append(reason)
        reasons.append(reason)

    # All academic criteria must be met by the same verified education record.
    credentials = [record for record in profile.education if record.is_verified]
    evaluated = [_education_constraints(listing, record) for record in credentials or [None]]
    passing = next((result for result in evaluated if not result[1] and not result[2]), None)
    pending = [result for result in evaluated if not result[1]]
    if passing is not None:
        reasons.extend(passing[0])
        evidence.extend(passing[0])
    elif pending:
        unresolved = list(dict.fromkeys(issue for _, _, issues in pending for issue in issues))
        unknown_factors.extend(unresolved)
        reasons.extend(unresolved)
    else:
        failures = list(dict.fromkeys(issue for _, issues, _ in evaluated for issue in issues))
        disqualifiers.extend(failures)
        reasons.extend(failures)
        evidence.extend(failures)

    # 5. Work Mode / Location Hard Constraint Check
    if preference:
        # Check hard work mode preference if specified in preference.constraints
        hard_mode_required = preference.constraints.get("hard_work_mode", False)
        if hard_mode_required and preference.work_modes:
            if listing.work_mode == WorkMode.UNKNOWN:
                reason = "Listing work mode is unknown and a strict work mode is required"
                unknown_factors.append(reason)
                reasons.append(reason)
            elif listing.work_mode not in preference.work_modes:
                disq = f"Work mode conflict: Role is '{listing.work_mode.value}', but student strictly requires {[m.value for m in preference.work_modes]}"
                disqualifiers.append(disq)
                reasons.append(disq)
                evidence.append(f"Listing work mode: {listing.work_mode.value}")

    # An explicit hard minimum differs from a soft stipend preference.
    if preference and preference.constraints.get("hard_min_stipend") and preference.min_stipend is not None:
        if listing.stipend is None:
            reason = "Required minimum stipend cannot be verified from this listing"
            unknown_factors.append(reason)
            reasons.append(reason)
        elif listing.stipend < preference.min_stipend:
            reason = "Stated stipend is below the confirmed hard minimum"
            disqualifiers.append(reason)
            reasons.append(reason)
        else:
            reasons.append("Stated stipend satisfies the confirmed hard minimum")

    # 6. Synthesize Verdict
    if disqualifiers:
        verdict = EligibilityVerdict.INELIGIBLE
    elif unknown_factors:
        verdict = EligibilityVerdict.UNKNOWN
    else:
        verdict = EligibilityVerdict.ELIGIBLE

    return EligibilityResult(
        verdict=verdict,
        reasons=reasons,
        evidence=evidence,
        disqualifiers=disqualifiers,
        unknown_factors=unknown_factors,
        evaluated_at=datetime.utcnow(),
    )
