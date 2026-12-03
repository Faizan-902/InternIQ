"""
InternIQ Core Pydantic Schemas and Domain Models
Specification based on InternIQ Technical Report (Appendix B, Section 6.3, Table 5, Table 6).

All tool boundaries and inter-agent messages are strongly typed, serializable,
and validated using Pydantic V2.
"""

from __future__ import annotations

import math
from datetime import datetime
from enum import Enum
from typing import Any

from pydantic import BaseModel, Field, model_validator


class WorkMode(str, Enum):
    REMOTE = "remote"
    HYBRID = "hybrid"
    ON_SITE = "on_site"
    FLEXIBLE = "flexible"
    UNKNOWN = "unknown"


class EligibilityVerdict(str, Enum):
    ELIGIBLE = "eligible"
    INELIGIBLE = "ineligible"
    UNKNOWN = "unknown"


class RiskSeverity(str, Enum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"


class ClaimStatus(str, Enum):
    SUPPORTED = "supported"
    UNSUPPORTED = "unsupported"
    AMBIGUOUS = "ambiguous"


class UserDecision(str, Enum):
    APPROVE = "approve"
    EDIT = "edit"
    REJECT = "reject"
    CANCEL = "cancel"


class TrackerEventType(str, Enum):
    SAVED = "saved"
    SHORTLISTED = "shortlisted"
    APPLIED = "applied"
    INTERVIEW = "interview"
    OFFER = "offer"
    REJECTED = "rejected"


# =====================================================================
# Profile & Candidate Models
# =====================================================================


class Education(BaseModel):
    degree: str = Field("", description="Degree name, e.g. B.Tech Computer Science")
    institution: str = Field("", description="College / University name")
    branch: str | None = Field(None, description="Department or Branch of study")
    graduation_year: int | None = Field(
        None, description="Expected or completed graduation year"
    )
    cgpa: float | None = Field(
        None, ge=0.0, le=100.0, description="GPA or percentage; interpretation requires explicit scale"
    )
    max_cgpa: float | None = Field(10.0, gt=0, le=100, description="Explicit maximum scale, or None when unknown")
    is_verified: bool = Field(True, description="Whether confirmed by student")


class Skill(BaseModel):
    name: str = Field(..., description="Normalized skill name")
    category: str | None = Field(
        None, description="e.g. Programming Language, Framework, Tool"
    )
    years_experience: float | None = Field(
        None, description="Estimated years of experience"
    )
    evidence_source: str | None = Field(
        None, description="Provenance in profile/resume"
    )


class Project(BaseModel):
    title: str = Field(..., description="Project title")
    description: str = Field(..., description="Summary of project work and impact")
    skills_used: list[str] = Field(
        default_factory=list, description="Technologies / skills applied"
    )
    live_url: str | None = Field(None, description="Demo or project link")
    repo_url: str | None = Field(None, description="Repository link")
    role: str | None = Field(None, description="Candidate role in project")


class Experience(BaseModel):
    organization: str = Field(default="", max_length=1200)
    role: str = Field(default="", max_length=1200)
    description: str = Field(default="", max_length=1200)
    period: str | None = Field(default=None, max_length=1200)


class EvidenceFact(BaseModel):
    """
    Atomic verified fact from candidate profile used for zero-hallucination claim audit.
    """

    fact_id: str = Field(
        ..., description="Unique fact identifier, e.g. fact_python_exp"
    )
    fact_type: str = Field(
        ..., description="e.g. skill, project_achievement, education_metric"
    )
    text: str = Field(..., description="Exact factual assertion confirmed by student")
    source_doc: str = Field(
        "user_profile", description="Source document or confirmation reference"
    )
    confidence: float = Field(1.0, ge=0.0, le=1.0)
    confirmed_by_user: bool = Field(True, description="Explicit student confirmation")


class Profile(BaseModel):
    confirmed_by_user: bool = Field(True, description="Student explicitly reviewed this profile; extractors always set False")
    profile_id: str = Field(..., description="Unique student profile ID")
    full_name: str = Field(..., description="Student full name")
    email: str = Field(..., description="Contact email")
    phone: str | None = Field(None, description="Contact phone")
    education: list[Education] = Field(default_factory=list)
    skills: list[str] = Field(
        default_factory=list, description="List of recognized skill strings"
    )
    absent_skills: list[str] = Field(
        default_factory=list,
        description="Skills explicitly confirmed absent by the student; absence from a resume is not absence of skill",
    )
    projects: list[Project] = Field(default_factory=list)
    experience: list[Experience] = Field(default_factory=list)
    extraction_metadata: dict[str, Any] = Field(default_factory=dict)
    confirmed_facts: list[EvidenceFact] = Field(default_factory=list)
    updated_at: datetime = Field(default_factory=datetime.utcnow)

    @model_validator(mode="after")
    def consistent_skill_evidence(self):
        normalize = lambda value: " ".join(value.casefold().split())
        present = {normalize(skill) for skill in self.skills}
        present.update(
            normalize(skill)
            for project in self.projects
            for skill in project.skills_used
        )
        absent = {normalize(skill) for skill in self.absent_skills if skill.strip()}
        if present & absent:
            raise ValueError("A skill cannot be both present and explicitly absent")
        return self


class Preference(BaseModel):
    profile_id: str = Field(..., description="Associated profile ID")
    target_roles: list[str] = Field(
        default_factory=list, description="Target titles, e.g. Machine Learning Intern"
    )
    domains: list[str] = Field(
        default_factory=list, description="Preferred domains, e.g. AI, Backend, FinTech"
    )
    locations: list[str] = Field(
        default_factory=list, description="Preferred cities or 'Remote'"
    )
    work_modes: list[WorkMode] = Field(
        default_factory=lambda: [WorkMode.REMOTE, WorkMode.HYBRID]
    )
    min_stipend: float | None = Field(
        None, description="Minimum expected stipend in INR/month"
    )
    constraints: dict[str, Any] = Field(
        default_factory=dict, description="Custom soft or hard constraints"
    )


# =====================================================================
# Opportunity & Listing Models
# =====================================================================


class Listing(BaseModel):
    """
    Normalized opportunity listing snapshot with full provenance.
    """

    listing_id: str = Field(
        ..., description="Deterministic or unique listing identifier"
    )
    source_id: str = Field(
        ..., description="Source name, e.g. greenhouse, lever, unstop, manual_csv"
    )
    source_record_id: str = Field(..., description="Identifier in original source")
    source_target: str | None = Field(None, max_length=80, pattern=r"^[a-zA-Z0-9_-]+$", description="Source-returned/configured ATS board or site, never inferred from a custom domain")
    canonical_url: str = Field(..., description="Canonical source URL")
    title: str = Field(..., description="Role title")
    organization: str = Field(..., description="Hiring organization / company")
    description: str = Field(
        ..., description="Plain-text job description (scripts stripped)"
    )
    locations: list[str] = Field(default_factory=list)
    work_mode: WorkMode = Field(WorkMode.UNKNOWN)
    start_date: str | None = Field(
        None, description="Expected start date string or ISO date"
    )
    deadline: str | None = Field(
        None, description="Application deadline ISO date (YYYY-MM-DD)"
    )
    eligibility_text: str | None = Field(
        None, description="Raw eligibility clause from posting"
    )
    requirements_review_required: bool = Field(False, description="Unparsed or conflicting source requirements require explicit review")
    min_gpa: float | None = Field(None, description="Minimum CGPA/GPA if specified")
    min_gpa_scale: float | None = Field(10.0, gt=0, description="Recorded requirement scale; None when unavailable")
    eligible_branches: list[str] = Field(
        default_factory=list, description="Permitted degrees/branches"
    )
    eligible_years: list[int] = Field(
        default_factory=list, description="Eligible graduation years (e.g. 2026, 2027)"
    )
    required_skills: list[str] = Field(default_factory=list)
    required_skill_weights: dict[str, float] = Field(
        default_factory=dict,
        description="Positive relative importance of named required skills; unspecified weights default to 1",
    )
    preferred_skills: list[str] = Field(default_factory=list)
    stipend: float | None = Field(None, description="Monthly stipend amount")
    currency: str = Field("INR", description="ISO-4217 currency code")
    posting_date: str | None = Field(None, max_length=40, description="Source-reported posting timestamp; not a freshness guarantee")
    source_evidence: list[str] = Field(default_factory=list, max_length=20)
    retrieved_at: datetime = Field(default_factory=datetime.utcnow)
    content_hash: str = Field(
        "", description="SHA-256 hash of title+org+description for deduplication"
    )

    @model_validator(mode="after")
    def valid_skill_weights(self):
        required = {
            " ".join(skill.casefold().split())
            for skill in self.required_skills
            if skill.strip()
        }
        seen = set()
        for name, weight in self.required_skill_weights.items():
            key = " ".join(name.casefold().split())
            if (
                key not in required
                or key in seen
                or not math.isfinite(weight)
                or weight <= 0
            ):
                raise ValueError(
                    "Skill weights must uniquely name required skills and be finite and positive"
                )
            seen.add(key)
        return self


# =====================================================================
# Eligibility & Vetting Models
# =====================================================================


class EligibilityResult(BaseModel):
    verdict: EligibilityVerdict
    reasons: list[str] = Field(
        default_factory=list, description="Explanations for verdict"
    )
    evidence: list[str] = Field(
        default_factory=list, description="Direct quotes or data points evaluated"
    )
    disqualifiers: list[str] = Field(
        default_factory=list, description="Failed hard constraints"
    )
    unknown_factors: list[str] = Field(
        default_factory=list, description="Factors that could not be evaluated"
    )
    evaluated_at: datetime = Field(default_factory=datetime.utcnow)


# =====================================================================
# Scam-Signal Detection Models
# =====================================================================


class RiskFlag(BaseModel):
    code: str = Field(
        ..., description="Risk rule code, e.g. FEE_REQUEST, UNVERIFIED_EMAIL_DOMAIN"
    )
    severity: RiskSeverity = Field(..., description="low, medium, high")
    explanation: str = Field(
        ..., description="Heuristic explanation with supporting context"
    )
    evidence_snippet: str = Field(
        ..., description="Quoted snippet from listing triggering flag"
    )
    checked_at: datetime = Field(default_factory=datetime.utcnow)


class ScamCheckResult(BaseModel):
    is_suspicious: bool = Field(
        False, description="True if any high/medium risk signals detected"
    )
    flags: list[RiskFlag] = Field(default_factory=list)
    highest_severity: RiskSeverity | None = None
    verdict_summary: str = Field(
        "No risk signals detected.", description="Non-accusatory risk summary"
    )


# =====================================================================
# Transparent Ranking & Scoring Models
# =====================================================================


class ScoreBreakdown(BaseModel):
    factor_scores: dict[str, float | None] = Field(
        ...,
        description="Factor scores: skills, semantic_fit, preference_fit, deadline. None if unavailable.",
    )
    weights_version: str = Field(
        "ranker_v2", description="Ranking formula and weights version"
    )
    weights_used: dict[str, float] = Field(
        ..., description="Effective weights after renormalizing missing factors"
    )
    total_score: float | None = Field(
        None,
        ge=0.0,
        le=1.0,
        description="Composite score in [0.0, 1.0], or None if no usable factors.",
    )
    missing_skills: list[str] = Field(
        default_factory=list,
        description="Required skills explicitly confirmed absent by the student",
    )
    matched_skills: list[str] = Field(
        default_factory=list,
        description="Required skills confirmed in candidate profile",
    )
    unknown_skills: list[str] = Field(
        default_factory=list,
        description="Required skills without positive or explicit negative evidence",
    )
    evidence_coverage: float = Field(
        ...,
        ge=0.0,
        le=1.0,
        description="Weighted fraction of required skills with either confirmed presence or explicit absence",
    )
    semantic_backend: str | None = None
    embedding_revision: str | None = None
    explanations: list[str] = Field(
        default_factory=list, description="Step-by-step transparent score calculations"
    )


# =====================================================================
# Document Generation & Claim Audit Models
# =====================================================================


class ClaimAudit(BaseModel):
    claim_id: str = Field(..., description="Unique claim ID within draft")
    claim_text: str = Field(
        ..., description="Sentence or clause asserting a factual claim"
    )
    claim_type: str = Field(
        ..., description="skill, metric, achievement, credential, experience"
    )
    supporting_fact_ids: list[str] = Field(
        default_factory=list,
        description="IDs of confirmed profile facts supporting this claim",
    )
    status: ClaimStatus = Field(..., description="supported, unsupported, ambiguous")
    audit_note: str = Field(
        "", description="Verifier audit commentary or evidence trail"
    )


class ApplicationDraft(BaseModel):
    draft_id: str = Field(..., description="Unique draft identifier")
    opportunity_id: str = Field(..., description="Target listing ID")
    profile_id: str = Field(..., description="Candidate profile ID")
    version: int = Field(1, description="Draft iteration / attempt number")
    tailored_resume_bullets: list[str] = Field(default_factory=list)
    cover_letter: str = Field("", description="Tailored cover letter text")
    claims: list[ClaimAudit] = Field(
        default_factory=list, description="Audited claims list"
    )
    is_fully_grounded: bool = Field(
        False, description="True only if unsupported claim count is zero"
    )
    unsupported_claim_count: int = Field(0, description="Count of unsupported claims")
    created_at: datetime = Field(default_factory=datetime.utcnow)
    approved_at: datetime | None = Field(
        None, description="Timestamp of student approval"
    )
    generation_metadata: dict[str, Any] = Field(
        default_factory=dict,
        description="Provider, model revision, prompt version, actual backend and bounded fallback trace; no credentials",
    )


# =====================================================================
# Human Approval & Tracker Models
# =====================================================================


class Approval(BaseModel):
    packet_fingerprint: str | None = Field(None, pattern=r"^[a-f0-9]{64}$", description="Server-bound identity of the reviewed packet")
    run_id: str
    opportunity_id: str
    action: str = Field(..., description="e.g. save_draft, update_tracker")
    user_decision: UserDecision = Field(
        ..., description="approve, edit, reject, cancel"
    )
    decided_at: datetime = Field(default_factory=datetime.utcnow)
    edited_fields: dict[str, str] = Field(default_factory=dict)
    approval_token: str | None = Field(
        None, description="Cryptographic or idempotent approval token"
    )


class TrackerEvent(BaseModel):
    event_id: str = Field(..., description="Unique event identifier")
    opportunity_id: str = Field(..., description="Listing ID")
    event_type: TrackerEventType = Field(..., description="Current status")
    event_time: datetime = Field(default_factory=datetime.utcnow)
    user_confirmed: bool = Field(True, description="Must be confirmed by student")
    idempotency_key: str = Field(
        ..., description="Idempotent key preventing duplicate events"
    )
    notes: str | None = Field(None, description="User notes or interview updates")
