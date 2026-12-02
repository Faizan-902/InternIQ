"""Audit candidate claims against confirmed profile evidence."""

import re

from tools.schemas import ApplicationDraft, ClaimAudit, ClaimStatus, Listing, Profile


def _normalize(text: str) -> str:
    return " ".join(text.casefold().split()).rstrip(".")


class ClaimVerifier:
    """Require evidence for the entire assertion, including any metrics."""

    def __init__(self, profile: Profile, listing: Listing | None = None):
        self.supported = {}
        self.intent = {
            _normalize(text)
            for text in (
                "Dear Hiring Team,",
                "Dear Hiring Manager,",
                "Dear Recruiter,",
                "Sincerely,",
                "Thank you for your consideration.",
                "I look forward to discussing my application.",
                "I am applying for the advertised internship.",
                profile.full_name,
            )
            if text.strip()
        }
        if listing:
            self.intent.update(
                _normalize(text)
                for text in (
                    f"Dear Hiring Team at {' '.join(listing.organization.split())},",
                    f"I am writing to express my strong interest in the {listing.title} role.",
                )
            )
        self.skills = {
            _normalize(skill): f"verified_skill_{skill}"
            for skill in (
                *profile.skills,
                *(
                    skill
                    for project in profile.projects
                    for skill in project.skills_used
                ),
            )
            if profile.confirmed_by_user and _normalize(skill)
        }

        for fact in profile.confirmed_facts:
            if fact.confirmed_by_user and _normalize(fact.text):
                self.supported[_normalize(fact.text)] = fact.fact_id

        for index, project in enumerate(profile.projects if profile.confirmed_by_user else []):
            if project.title.strip() and project.description.strip():
                self.supported[
                    _normalize(
                        f"{project.title.strip()}: {project.description.strip()}"
                    )
                ] = f"proj_{index}"
                self.supported[_normalize(project.description)] = (
                    f"proj_{index}_description"
                )

        for index, education in enumerate(profile.education):
            if (
                profile.confirmed_by_user and education.is_verified
                and education.degree.strip()
                and education.institution.strip()
            ):
                text = f"My education includes {education.degree} at {education.institution}."
                self.supported[_normalize(text)] = f"education_{index}"

        if profile.confirmed_by_user:
            for index, experience in enumerate(profile.experience):
                if experience.description.strip():
                    self.supported[_normalize(experience.description)] = f"experience_{index}"

    def verify_sentence(self, sentence: str, claim_id: str) -> ClaimAudit:
        clean = sentence.strip()
        normalized = _normalize(clean)
        fact_id = self.supported.get(normalized)
        skill_list = re.fullmatch(r"my skills include (.+)", normalized)
        skills = (
            [skill.strip() for skill in skill_list[1].split(",")] if skill_list else []
        )

        if normalized in self.intent:
            claim_type, fact_ids = "intent", []
        elif fact_id:
            claim_type, fact_ids = "evidence", [fact_id]
        elif skills and all(skill in self.skills for skill in skills):
            claim_type, fact_ids = (
                "technical_skill",
                [self.skills[skill] for skill in skills],
            )
        else:
            return ClaimAudit(
                claim_id=claim_id,
                claim_text=clean,
                claim_type="unverified",
                supporting_fact_ids=[],
                status=ClaimStatus.UNSUPPORTED,
                audit_note="The full assertion could not be verified against confirmed candidate evidence.",
            )

        return ClaimAudit(
            claim_id=claim_id,
            claim_text=clean,
            claim_type=claim_type,
            supporting_fact_ids=fact_ids,
            status=ClaimStatus.SUPPORTED,
            audit_note="Verified candidate evidence."
            if fact_ids
            else "Application intent or signature.",
        )

    def audit_draft(self, draft: ApplicationDraft) -> ApplicationDraft:
        claims = [
            self.verify_sentence(bullet, f"claim_res_{index}")
            for index, bullet in enumerate(draft.tailored_resume_bullets, 1)
        ]
        # Preserve whole evidence lines so abbreviations such as B. Tech do not split a claim.
        sentences = []
        for line in draft.cover_letter.splitlines():
            if not line.strip():
                continue
            if _normalize(line) in self.intent or _normalize(line) in self.supported:
                sentences.append(line)
            else:
                sentences.extend(re.split(r"(?<=[.!?])\s+", line.strip()))
        claims.extend(
            self.verify_sentence(sentence, f"claim_cl_{index}")
            for index, sentence in enumerate(sentences, 1)
        )
        draft.claims = claims
        draft.unsupported_claim_count = sum(
            claim.status != ClaimStatus.SUPPORTED for claim in claims
        )
        draft.is_fully_grounded = bool(sentences) and draft.unsupported_claim_count == 0
        return draft
