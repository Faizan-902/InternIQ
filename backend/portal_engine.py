"""Stateless portal adapter for the canonical Python verification modules.

No fetch tools, database access or application submission is exposed by this API.
"""

from __future__ import annotations

import hmac
import json
import os
import platform
from datetime import date
from importlib.metadata import distributions
from pathlib import Path
from typing import Annotated, Literal
from urllib.parse import urlparse

from fastapi import FastAPI, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from agent.verifier import ClaimVerifier
from tools.docgen import generate_configured_application_draft
from tools.eligibility import check_eligibility
from tools.ranker import (
    DEFAULT_WEIGHTS,
    EMBEDDING_MODEL_REVISION,
    RANKER_VERSION,
    assess_skill_evidence,
    score_opportunity,
)
from tools.scam_check import check_scam_signals
from tools.schemas import (
    ApplicationDraft,
    Education,
    EvidenceFact,
    Listing,
    Preference,
    Profile,
    Project,
    ScoreBreakdown,
    WorkMode,
)

Word = Annotated[str, Field(max_length=160)]
Text = Annotated[str, Field(max_length=4000)]
Words = Annotated[list[Word], Field(max_length=100)]


class PortalProfile(BaseModel):
    name: Word = ""
    email: Word = ""
    degree: Word = ""
    institution: Word = ""
    branch: Word = ""
    graduationYear: int | None = None
    gpa: float | None = Field(None, ge=0, le=10)
    gpaScale: float | None = Field(None, ge=1, le=10)
    skills: Words = Field(default_factory=list)
    absentSkills: Words = Field(default_factory=list)
    projects: list[Text] = Field(default_factory=list, max_length=10)
    rolesPreference: Words = Field(default_factory=list)
    locationsPreference: Words = Field(default_factory=list)
    skillsPreference: Words = Field(default_factory=list)
    customPreferences: Words = Field(default_factory=list)
    factsConfirmed: bool = False
    profileConfirmed: bool | None = None
    workModesPreference: list[Literal["remote", "hybrid", "onsite"]] = Field(
        default_factory=list, max_length=3
    )
    minStipend: float | None = Field(None, ge=0, le=1000000)
    allowUnpaid: bool = False
    maxPackets: int = Field(5, ge=1, le=10)
    useFeedbackWeights: bool = False
    hardWorkMode: bool = False
    hardMinStipend: bool = False
    resumeParsed: bool = False
    rawFilename: Word = ""


class PortalListing(BaseModel):
    id: Word
    company: Word
    role: Word
    location: Word = ""
    description: Text = ""
    requiredSkills: Words = Field(default_factory=list)
    requiredSkillWeights: dict[Word, float] = Field(
        default_factory=dict, max_length=100
    )
    eligibleYears: list[int] = Field(default_factory=list, max_length=20)
    branches: Words = Field(default_factory=list)
    deadlineDate: str | None = Field(None, max_length=40)
    minGpa: float | None = Field(None, ge=0, le=10)
    gpaScale: float | None = Field(None, ge=1, le=10)
    url: Text = ""
    source: str = Field("csv", max_length=20)
    sourceRecordId: Word | None = None
    canonicalUrl: Text | None = None
    retrievedAt: Word | None = None
    sourceEvidence: list[Text] = Field(default_factory=list, max_length=20)
    stipend: float | None = Field(None, ge=0)
    workMode: Literal["remote", "hybrid", "on_site", "unknown"] | None = None


class RankRequest(BaseModel):
    profile: PortalProfile
    listings: list[PortalListing] = Field(max_length=134)


class Edits(BaseModel):
    model_config = ConfigDict(extra="forbid")
    tailoredBullets: list[Text] = Field(max_length=12)
    coverLetter: str = Field(max_length=16000)


class DraftRequest(BaseModel):
    profile: PortalProfile
    listing: PortalListing
    edits: Edits | None = None


def canonical_profile(value: PortalProfile) -> tuple[Profile, Preference]:
    confirmed = (
        value.profileConfirmed
        if value.profileConfirmed is not None
        else value.factsConfirmed
    )
    education = []
    if confirmed and (value.degree or value.graduationYear or value.gpa is not None):
        education = [
            Education(
                degree=value.degree,
                institution=value.institution,
                branch=value.branch or None,
                graduation_year=value.graduationYear or 0,
                cgpa=value.gpa,
                max_cgpa=value.gpaScale or 10,
                is_verified=True,
            )
        ]
    projects = (
        [
            Project(title=f"Resume project {i + 1}", description=text.strip())
            for i, text in enumerate(value.projects)
            if text.strip()
        ]
        if confirmed
        else []
    )
    confirmed_facts = (
        [
            EvidenceFact(
                fact_id=f"skill_{i}",
                fact_type="skill",
                text=skill.strip(),
                source_doc=value.rawFilename or "portal-profile",
                confirmed_by_user=True,
            )
            for i, skill in enumerate(value.skills)
            if skill.strip()
        ]
        + [
            EvidenceFact(
                fact_id=f"proj_{i}",
                fact_type="project_achievement",
                text=f"{project.title}: {project.description}",
                source_doc=value.rawFilename or "portal-profile",
                confirmed_by_user=True,
            )
            for i, project in enumerate(projects)
        ]
        if confirmed
        else []
    )
    profile = Profile(
        profile_id="portal-request",
        full_name=value.name,
        email=value.email,
        education=education,
        skills=value.skills if confirmed else [],
        absent_skills=value.absentSkills if confirmed else [],
        projects=projects,
        confirmed_facts=confirmed_facts,
    )
    preference = Preference(
        profile_id=profile.profile_id,
        target_roles=value.rolesPreference,
        domains=value.customPreferences,
        locations=value.locationsPreference,
        work_modes=[
            WorkMode("on_site" if mode == "onsite" else mode)
            for mode in value.workModesPreference
        ],
        min_stipend=value.minStipend,
        constraints={
            "hard_work_mode": value.hardWorkMode,
            "flexible_stipend": value.allowUnpaid,
        },
    )
    return profile, preference


def canonical_listing(value: PortalListing) -> Listing:
    mode = (
        WorkMode.REMOTE
        if "remote" in value.location.lower()
        else WorkMode.HYBRID
        if "hybrid" in value.location.lower()
        else WorkMode.UNKNOWN
    )
    # The canonical eligibility engine currently supports a 10-point comparison.
    # Unknown/mismatched scales remain unknown; no inferred conversion is made.
    minimum = value.minGpa if value.gpaScale == 10 else None
    if value.workMode is not None:
        mode = WorkMode(value.workMode)
    return Listing(
        stipend=value.stipend,
        listing_id=value.id,
        source_id=value.source,
        source_record_id=value.sourceRecordId or value.id,
        canonical_url=value.canonicalUrl or value.url,
        title=value.role,
        organization=value.company,
        description=value.description,
        locations=[value.location] if value.location else [],
        work_mode=mode,
        deadline=value.deadlineDate,
        min_gpa=minimum,
        eligible_years=value.eligibleYears,
        eligible_branches=value.branches,
        required_skills=value.requiredSkills,
        required_skill_weights=value.requiredSkillWeights,
    )


def assessment(value: PortalListing, candidate: PortalProfile):
    from tools.schemas import EligibilityVerdict

    profile, preference = canonical_profile(candidate)
    listing = canonical_listing(value)
    eligibility = check_eligibility(listing, profile, preference)
    if value.minGpa is not None and (value.gpaScale != 10 or candidate.gpaScale != 10):
        # Keep explicit scale uncertainty rather than silently ignoring a hard rule.
        if eligibility.verdict != EligibilityVerdict.INELIGIBLE:
            eligibility.verdict = EligibilityVerdict.UNKNOWN
        eligibility.reasons.append(
            "GPA requirement needs review: comparable 10-point scales are unavailable."
        )
    if candidate.hardMinStipend and candidate.minStipend is not None:
        if listing.stipend is None:
            if eligibility.verdict != EligibilityVerdict.INELIGIBLE:
                eligibility.verdict = EligibilityVerdict.UNKNOWN
            eligibility.reasons.append(
                "Required minimum stipend cannot be verified from this listing."
            )
        elif listing.stipend < candidate.minStipend:
            eligibility.verdict = EligibilityVerdict.INELIGIBLE
            eligibility.reasons.append(
                "Stated stipend is below the confirmed hard minimum."
            )
    if (
        value.source in ("greenhouse", "lever", "url")
        and listing.deadline is None
        and not eligibility.disqualifiers
        and eligibility.unknown_factors == ["Deadline is unspecified in listing"]
        and eligibility.verdict == EligibilityVerdict.UNKNOWN
    ):
        eligibility.verdict = EligibilityVerdict.ELIGIBLE
        eligibility.unknown_factors = []
        eligibility.reasons = [
            "Open rolling posting on official ATS (no closing date specified — verify on employer portal)"
            if r == "Deadline is unspecified in listing"
            else r
            for r in eligibility.reasons
        ]
    title_lower = value.role.lower()
    deg_lower = (candidate.degree or "").lower()
    if "phd" in title_lower and not any(tok in deg_lower for tok in ("phd", "doctor")):
        eligibility.verdict = EligibilityVerdict.INELIGIBLE
        eligibility.reasons.append(
            f"Role requires a PhD degree; candidate degree is '{candidate.degree or 'unspecified'}'."
        )
    if "high school" in title_lower and any(
        tok in deg_lower for tok in ("b.tech", "btech", "b.e", "bachelor", "bca", "b.sc", "m.tech", "mca", "master")
    ):
        eligibility.verdict = EligibilityVerdict.INELIGIBLE
        eligibility.reasons.append(
            f"Role is restricted to high school students; candidate degree is '{candidate.degree}'."
        )
    risk = check_scam_signals(listing)
    return profile, preference, listing, eligibility, risk


def rank(payload: RankRequest):
    results = []
    for value in payload.listings:
        profile, preference, listing, eligibility, risk = assessment(
            value, payload.profile
        )
        eligible = eligibility.verdict.value.upper()
        can_rank = eligible == "ELIGIBLE" and not risk.flags
        if can_rank:
            score = score_opportunity(listing, profile, preference)
        else:
            evidence = assess_skill_evidence(listing, profile)
            score = ScoreBreakdown(
                factor_scores={name: None for name in DEFAULT_WEIGHTS},
                weights_used={},
                total_score=None,
                matched_skills=evidence["matched"],
                missing_skills=evidence["missing"],
                unknown_skills=evidence["unknown"],
                evidence_coverage=evidence["coverage"],
                semantic_backend="not_ranked",
                explanations=[
                    "Excluded from ranking until eligibility and safety checks pass."
                ],
            )
        due = None
        try:
            due = (
                (date.fromisoformat(value.deadlineDate) - date.today()).days
                if value.deadlineDate
                else None
            )
        except ValueError:
            pass
        # Review-only/unsafe items remain visible separately, without a ranked score.
        safe_url = urlparse(value.url)
        link_allowed = (
            safe_url.scheme == "https"
            and bool(safe_url.hostname)
            and not safe_url.username
            and not safe_url.password
            and not risk.flags
        )
        factors = score.factor_scores
        percent = lambda name, factors=factors: (
            round(100 * factors[name]) if factors.get(name) is not None else None
        )
        results.append(
            {
                "id": value.id,
                "company": value.company,
                "role": value.role,
                "location": value.location or "Unspecified",
                "eligible": eligible,
                "eligibilityReasons": eligibility.reasons,
                "scamSignal": bool(risk.flags),
                "scamReason": " · ".join(flag.explanation for flag in risk.flags),
                "riskEvidence": [flag.model_dump(mode="json") for flag in risk.flags],
                "matchScore": round(100 * score.total_score)
                if can_rank and score.total_score is not None
                else 0,
                "scoreAvailable": can_rank and score.total_score is not None,
                "breakdown": {
                    "technical": percent("skills"),
                    "experience": percent("semantic_fit"),
                    "location": percent("preference_fit"),
                },
                "factorScores": factors,
                "weightsUsed": score.weights_used,
                "weightsVersion": score.weights_version,
                "semanticBackend": score.semantic_backend,
                "embeddingRevision": score.embedding_revision,
                "matchedSkills": score.matched_skills,
                "missingSkills": score.missing_skills,
                "unknownSkills": score.unknown_skills,
                "evidenceCoverage": score.evidence_coverage,
                "evidence": [
                    *score.explanations,
                    *value.sourceEvidence,
                    *(
                        [
                            "Source checked; employer legitimacy is not guaranteed — verify on the official portal."
                        ]
                        if link_allowed and value.source != "catalog"
                        else []
                    ),
                ],
                "deadline": "Deadline unverified"
                if due is None
                else "Closed"
                if due < 0
                else "Closes today"
                if due == 0
                else f"{due} days left",
                "deadlineDate": value.deadlineDate,
                "applyUrl": (value.canonicalUrl or value.url) if link_allowed else "",
                "portalVerified": link_allowed and value.source == "catalog",
                "sourceChecked": link_allowed,
                "employerLegitimacyGuaranteed": False,
                "description": value.description,
                "source": value.source,
                "sourceRecordId": value.sourceRecordId or value.id,
                "canonicalUrl": value.canonicalUrl or value.url,
                **(
                    {"retrievedAt": value.retrievedAt}
                    if value.retrievedAt is not None
                    else {}
                ),
            }
        )
    order = {"ELIGIBLE": 0, "UNKNOWN": 1, "INELIGIBLE": 2}
    results.sort(
        key=lambda item: (
            item["scamSignal"],
            order[item["eligible"]],
            -item["matchScore"],
            item["id"],
        )
    )
    return {
        "opportunities": results,
        "engine": RANKER_VERSION,
        "defaultWeights": DEFAULT_WEIGHTS,
        "configuredEmbeddingRevision": EMBEDDING_MODEL_REVISION,
    }


def draft(payload: DraftRequest):
    if not (
        payload.profile.profileConfirmed
        if payload.profile.profileConfirmed is not None
        else payload.profile.factsConfirmed
    ):
        raise HTTPException(
            409, "Review and confirm your profile facts before preparing a packet."
        )
    profile, _, listing, eligibility, risk = assessment(
        payload.listing, payload.profile
    )
    if eligibility.verdict.value != "eligible" or risk.flags:
        raise HTTPException(
            409,
            "This opportunity requires review or is ineligible/flagged. Approval and drafting are blocked.",
        )
    if payload.edits is None:
        result = generate_configured_application_draft(listing, profile)
    else:
        # Never repair/rewrite user edits and silently approve a different document.
        result = ClaimVerifier(profile, listing).audit_draft(
            ApplicationDraft(
                draft_id="portal-edited",
                opportunity_id=listing.listing_id,
                profile_id=profile.profile_id,
                tailored_resume_bullets=payload.edits.tailoredBullets,
                cover_letter=payload.edits.coverLetter,
            )
        )
        result.generation_metadata = {"backend": "user_edit", "fallback": False}
    return {
        "opportunityId": listing.listing_id,
        "tailoredBullets": result.tailored_resume_bullets,
        "coverLetter": result.cover_letter,
        "profileFactsVerified": result.is_fully_grounded,
        "approved": False,
        "audit": [c.claim_text for c in result.claims if c.status.value != "supported"],
        "claims": [c.model_dump(mode="json") for c in result.claims],
        "generationMetadata": result.generation_metadata,
    }


app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)


@app.get("/health")
def health():
    return {
        "status": "healthy",
        "engine": RANKER_VERSION,
        "source": os.getenv("VERCEL_GIT_COMMIT_SHA", "local"),
        "generationProvider": os.getenv("LLM_PROVIDER", "deterministic"),
        "semanticPolicy": "pinned MiniLM when installed; explicit TF-IDF fallback otherwise",
    }


@app.post("/{operation}")
async def dispatch(operation: str, request: Request):
    expected = os.getenv("INTERNIQ_ENGINE_SECRET", "")
    supplied = request.headers.get("authorization", "")
    if not expected or not hmac.compare_digest(supplied, f"Bearer {expected}"):
        raise HTTPException(401, "Service authentication required.")
    if operation == "runtime":
        manifest = Path(__file__).resolve().parents[1] / "source_manifest.json"
        return {
            "python": platform.python_version(),
            "platform": platform.platform(),
            "packages": {
                item.metadata["Name"]: item.version for item in distributions()
            },
            "sourceManifest": json.loads(manifest.read_text())
            if manifest.exists()
            else None,
            "generationProvider": os.getenv("LLM_PROVIDER", "deterministic"),
            "rankerVersion": RANKER_VERSION,
            "defaultWeights": DEFAULT_WEIGHTS,
            "configuredEmbeddingRevision": EMBEDDING_MODEL_REVISION,
        }
    if operation not in {"rank", "draft"}:
        raise HTTPException(404)
    raw = bytearray()
    async for chunk in request.stream():
        raw.extend(chunk)
        if len(raw) > 1_000_000:
            raise HTTPException(413, "Request too large.")
    try:
        body = json.loads(raw)
        model = (
            RankRequest.model_validate(body)
            if operation == "rank"
            else DraftRequest.model_validate(body)
        )
    except (ValueError, ValidationError):
        raise HTTPException(422, "Invalid verification input.") from None
    # Run CPU work outside the event loop. No request/profile state is retained.
    from starlette.concurrency import run_in_threadpool

    try:
        return await run_in_threadpool(rank if operation == "rank" else draft, model)
    except HTTPException:
        raise
    except Exception:  # noqa: BLE001 - provider/core failures must not leak private input
        raise HTTPException(503, "Verification could not complete.") from None
