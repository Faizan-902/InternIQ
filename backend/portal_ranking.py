"""Optional, stateless ranking endpoint used by the Next.js student portal."""

from pydantic import BaseModel, Field
from fastapi import APIRouter

from tools.ranker import calculate_semantic_factor
from tools.schemas import Listing, Preference, Profile, Project

router = APIRouter(prefix="/api/portal")


class PortalProfile(BaseModel):
    degree: str = ""
    skills: list[str] = Field(default_factory=list, max_length=100)
    rolesPreference: list[str] = Field(default_factory=list, max_length=100)
    projects: list[str] | None = Field(default_factory=list, max_length=10)


class PortalListing(BaseModel):
    id: str
    role: str
    company: str
    description: str
    requiredSkills: list[str] = Field(default_factory=list, max_length=100)


class RankRequest(BaseModel):
    profile: PortalProfile
    listings: list[PortalListing] = Field(max_length=134)


@router.post("/semantic")
def score_semantic_fit(payload: RankRequest):
    """Return semantic factors only. Next.js owns eligibility and applies user weights."""
    profile = Profile(
        profile_id="portal-request",
        full_name="",
        email="",
        skills=payload.profile.skills,
        projects=[Project(title="Résumé project", description=text) for text in payload.profile.projects or []],
    )
    preference = Preference(
        profile_id=profile.profile_id,
        target_roles=payload.profile.rolesPreference,
        domains=[payload.profile.degree] if payload.profile.degree else [],
    )
    scores = {}
    for item in payload.listings:
        listing = Listing(
            listing_id=item.id, source_id="portal", source_record_id=item.id,
            canonical_url="", title=item.role, organization=item.company,
            description=" ".join([item.description, *item.requiredSkills]),
        )
        scores[item.id] = calculate_semantic_factor(listing, profile, preference)
    return {"scores": scores}
