"""Generate and audit application drafts using verified candidate evidence."""

import json
from collections.abc import Callable
from datetime import datetime

from agent.verifier import ClaimVerifier
from tools.schemas import ApplicationDraft, ClaimStatus, Listing, Profile


def _generate_raw_resume_bullets(listing: Listing, profile: Profile) -> list[str]:
    required = {skill.strip().casefold() for skill in listing.required_skills}
    projects = sorted(
        profile.projects,
        key=lambda project: len(required & {skill.strip().casefold() for skill in project.skills_used}),
        reverse=True,
    )
    bullets = [
        f"{project.title.strip()}: {project.description.strip()}"
        for project in projects
        if project.title.strip() and project.description.strip()
    ]
    bullets.extend(
        fact.text.strip() for fact in profile.confirmed_facts
        if fact.confirmed_by_user and fact.text.strip() and fact.fact_type in ("skill", "project_achievement")
    )
    skills = [skill.strip() for skill in profile.skills if skill.strip()]
    if not bullets and skills:
        bullets.append(f"My skills include {', '.join(skills)}.")
    return list(dict.fromkeys(bullets))[:5]


def _generate_raw_cover_letter(listing: Listing, profile: Profile) -> str:
    lines = [
        f"Dear Hiring Team at {' '.join(listing.organization.split())},",
        "",
        f"I am writing to express my strong interest in the {' '.join(listing.title.split())} role.",
    ]
    education = next((
        entry for entry in profile.education
        if entry.is_verified and entry.degree.strip() and entry.institution.strip()
    ), None)
    if education:
        lines.append(f"My education includes {' '.join(education.degree.split())} at {' '.join(education.institution.split())}.")
    skills = [skill.strip() for skill in profile.skills if skill.strip()]
    if skills:
        lines.append(f"My skills include {', '.join(skills[:4])}.")
    lines.extend(["", "Thank you for your consideration.", "", "Sincerely,", " ".join(profile.full_name.split())])
    return "\n".join(lines)


def _audit_draft(
    listing: Listing,
    profile: Profile,
    bullets: list[str],
    cover_letter: str,
    draft_id_prefix: str,
    max_regeneration_attempts: int,
) -> ApplicationDraft:
    verifier = ClaimVerifier(profile, listing)
    draft = verifier.audit_draft(ApplicationDraft(
        draft_id=f"{draft_id_prefix}_{listing.listing_id}_{profile.profile_id[:8]}",
        opportunity_id=listing.listing_id,
        profile_id=profile.profile_id,
        version=1,
        tailored_resume_bullets=bullets,
        cover_letter=cover_letter,
        claims=[],
        is_fully_grounded=False,
        unsupported_claim_count=0,
        created_at=datetime.utcnow(),
    ))
    if not draft.is_fully_grounded and max_regeneration_attempts > 0:
        supported_bullets = [
            bullet for bullet, claim in zip(bullets, draft.claims)
            if claim.status == ClaimStatus.SUPPORTED
        ]
        draft.tailored_resume_bullets = supported_bullets or _generate_raw_resume_bullets(listing, profile)
        if any(
            claim.status != ClaimStatus.SUPPORTED
            for claim in draft.claims[len(bullets):]
        ):
            draft.cover_letter = _generate_raw_cover_letter(listing, profile)
        draft.version += 1
        verifier.audit_draft(draft)
    return draft


def generate_application_draft(
    listing: Listing,
    profile: Profile,
    max_regeneration_attempts: int = 2,
    adversarial_unsupported_text: str | None = None,
) -> ApplicationDraft:
    """Build a draft from structured profile evidence and audit the result."""
    bullets = _generate_raw_resume_bullets(listing, profile)
    if adversarial_unsupported_text:
        bullets.append(adversarial_unsupported_text)
    return _audit_draft(
        listing, profile, bullets, _generate_raw_cover_letter(listing, profile),
        "draft", max_regeneration_attempts,
    )


def generate_application_draft_llm(
    listing: Listing,
    profile: Profile,
    llm_callable: Callable[[str], object] | None = None,
    max_regeneration_attempts: int = 2,
) -> ApplicationDraft:
    """Use verified model output or fall back to an audited deterministic draft."""
    if callable(llm_callable):
        # Supply the same evidence and phrasing that the verifier can substantiate.
        evidence = "\n".join(_generate_raw_resume_bullets(listing, profile))
        letter = _generate_raw_cover_letter(listing, profile)
        prompt = (
            "Return JSON with a 'bullets' array of strings and a 'cover_letter' string. "
            "Select only verbatim assertions from the supplied candidate evidence.\n"
            f"Candidate evidence:\n{evidence}\nCover letter template:\n{letter}"
        )
        try:
            output = llm_callable(prompt)
            if isinstance(output, str):
                output = json.loads(output)
        except Exception:
            output = None

        if isinstance(output, dict):
            bullets = output.get("bullets")
            cover_letter = output.get("cover_letter")
            if (
                isinstance(bullets, list) and bullets
                and all(isinstance(bullet, str) and bullet.strip() for bullet in bullets)
                and isinstance(cover_letter, str) and cover_letter.strip()
            ):
                draft = _audit_draft(
                    listing, profile, bullets, cover_letter, "draft_llm", max_regeneration_attempts,
                )
                if draft.is_fully_grounded:
                    return draft
    return generate_application_draft(listing, profile, max_regeneration_attempts)
