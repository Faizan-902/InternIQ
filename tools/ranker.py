"""
Hybrid Matching and Transparent Ranking Engine
Owner: Mohd Faizan Khan (Team HumanBot)
Domain: Evaluation and Verification

Implements FR-06 and Table 7 / Section 7.3 specifications:
- Hybrid 4-factor scoring:
    1. Skills Match (Weight: 0.35)
    2. Semantic Fit (Weight: 0.35, sentence-transformers/all-MiniLM-L6-v2)
    3. Preference Fit (Weight: 0.20)
    4. Deadline Urgency (Weight: 0.10)
- Invariant: Excluded or missing factors are removed from the denominator and
  weights are renormalized.
- Invariant: If no usable factors exist, score is None (review-only), not zero.
- Complete skill-gap analysis: matched skills, missing required skills, evidence coverage.
"""

import json
import re
from datetime import UTC, date, datetime
from hashlib import sha256

import numpy as np

from tools.runtime import production_mode
from tools.schemas import (
    Listing,
    Preference,
    Profile,
    ScoreBreakdown,
    WorkMode,
)

# Ranking formula version and default starting weights
RANKER_VERSION = "ranker_v2"
DEFAULT_WEIGHTS: dict[str, float] = {
    "skills": 0.35,
    "semantic_fit": 0.35,
    "preference_fit": 0.20,
    "deadline": 0.10,
}

_EMBEDDING_MODEL = None
_EMBEDDING_FAILED = False
EMBEDDING_MODEL_NAME = "sentence-transformers/all-MiniLM-L6-v2"
# Frozen cached Hugging Face commit; SentenceTransformer revision parameter:
# https://sbert.net/docs/package_reference/sentence_transformer/model.html
EMBEDDING_MODEL_REVISION = "1110a243fdf4706b3f48f1d95db1a4f5529b4d41"
PREPROCESSING_VERSION = "profile-role-skill-project-v2"
SEMANTIC_NORMALIZATION = "clip((cosine + 1) / 2, 0, 1)"


def _get_embedding_model():
    """Lazy loader for SentenceTransformer with graceful fallback."""
    global _EMBEDDING_MODEL, _EMBEDDING_FAILED
    if _EMBEDDING_MODEL is not None:
        return _EMBEDDING_MODEL
    if _EMBEDDING_FAILED:
        return None

    try:
        import torch
        from sentence_transformers import SentenceTransformer
        from tools.numerics import native_thread_limit

        torch.set_num_threads(native_thread_limit())

        _EMBEDDING_MODEL = SentenceTransformer(
            EMBEDDING_MODEL_NAME,
            revision=EMBEDDING_MODEL_REVISION,
            local_files_only=True,
            trust_remote_code=False,
            device="cpu",
        )
        return _EMBEDDING_MODEL
    except Exception:  # noqa: BLE001 - optional model loading must fail to the declared fallback
        _EMBEDDING_FAILED = True
        return None


def semantic_backend() -> str:
    return (
        EMBEDDING_MODEL_NAME
        if _get_embedding_model() is not None
        else "TF-IDF fallback"
    )


def _cosine_similarity(vec_a: np.ndarray, vec_b: np.ndarray) -> float:
    """Calculates cosine similarity between two 1D vectors."""
    if not np.all(np.isfinite(vec_a)) or not np.all(np.isfinite(vec_b)):
        raise ValueError("Non-finite semantic vectors are unavailable")
    norm_a = np.linalg.norm(vec_a)
    norm_b = np.linalg.norm(vec_b)
    if not np.isfinite(norm_a) or not np.isfinite(norm_b):
        raise ValueError("Overflowed semantic vector norms are unavailable")
    if norm_a == 0 or norm_b == 0:
        return 0.0
    return float(np.dot(vec_a, vec_b) / (norm_a * norm_b))


def _tf_idf_semantic_fallback(text_a: str, text_b: str) -> float:
    """Deterministic TF-IDF cosine similarity fallback if deep model weights not cached."""
    from sklearn.feature_extraction.text import TfidfVectorizer

    vectorizer = TfidfVectorizer(ngram_range=(1, 2), stop_words="english")
    try:
        tfidf = vectorizer.fit_transform([text_a, text_b]).toarray()
        return _cosine_similarity(tfidf[0], tfidf[1])
    except ValueError:
        return 0.0


def _normalize_token(s: str) -> str:
    return " ".join(s.casefold().split())


def assess_skill_evidence(listing: Listing, profile: Profile) -> dict:
    """Three-state evidence; unknown required skills never count as negative evidence.

    S_skill = sum(weights of present) / sum(weights of present or explicitly absent).
    Coverage = assessed required weight / all required weight. Preferred skills do
    not silently become requirements. Confirmed structured profile/project skills
    are evidence; arbitrary free-text fact parsing is intentionally avoided.
    """
    required = {
        _normalize_token(skill): skill
        for skill in listing.required_skills
        if skill.strip()
    }
    positive = {_normalize_token(skill) for skill in profile.skills if skill.strip()}
    positive.update(
        _normalize_token(skill)
        for project in profile.projects
        for skill in project.skills_used
        if skill.strip()
    )
    negative = {
        _normalize_token(skill) for skill in profile.absent_skills if skill.strip()
    }
    if positive & negative:
        raise ValueError("Conflicting skill evidence")
    configured = {
        _normalize_token(name): value
        for name, value in listing.required_skill_weights.items()
    }
    weights = {key: configured.get(key, 1.0) for key in required}
    matched = [value for key, value in required.items() if key in positive]
    missing = [value for key, value in required.items() if key in negative]
    unknown = [
        value for key, value in required.items() if key not in positive | negative
    ]
    numerator = sum(value for key, value in weights.items() if key in positive)
    denominator = sum(
        value for key, value in weights.items() if key in positive | negative
    )
    total = sum(weights.values())
    return {
        "score": numerator / denominator if denominator else None,
        "matched": matched,
        "missing": missing,
        "unknown": unknown,
        "coverage": denominator / total if total else 1.0,
    }


def calculate_skills_factor(
    listing: Listing, profile: Profile
) -> tuple[float | None, list[str], list[str], float]:
    """Compatibility tuple: score, matched, explicitly absent, evidence coverage."""
    result = assess_skill_evidence(listing, profile)
    return result["score"], result["matched"], result["missing"], result["coverage"]


def semantic_factor_details(
    listing: Listing,
    profile: Profile,
    preference: Preference | None = None,
) -> tuple[float | None, str]:
    """
    Computes semantic similarity mapped linearly from [-1, 1] to [0, 1] and clipped.
    Uses candidate summary (goals + skills + projects) vs job description + title.
    """
    # Build candidate representation
    cand_parts = []
    if preference and any(role.strip() for role in preference.target_roles):
        cand_parts.append(
            "Target roles: "
            + ", ".join(
                role.strip() for role in preference.target_roles if role.strip()
            )
        )
    if preference and any(domain.strip() for domain in preference.domains):
        cand_parts.append(
            "Interests: "
            + ", ".join(
                domain.strip() for domain in preference.domains if domain.strip()
            )
        )
    if any(skill.strip() for skill in profile.skills):
        cand_parts.append(
            "Skills: "
            + ", ".join(skill.strip() for skill in profile.skills if skill.strip())
        )
    for proj in profile.projects:
        if proj.title.strip() or proj.description.strip():
            cand_parts.append(f"Project: {proj.title}. {proj.description}")
    cand_text = " ".join(cand_parts).strip()

    job_text = ". ".join(
        part.strip()
        for part in (listing.title, listing.organization, listing.description)
        if part.strip()
    )
    if not job_text or not cand_text:
        return None, "unavailable"

    backend = "TF-IDF fallback"
    model = _get_embedding_model()
    if model is not None:
        try:
            embeddings = model.encode([cand_text, job_text])
            raw_sim = _cosine_similarity(embeddings[0], embeddings[1])
            backend = EMBEDDING_MODEL_NAME
        except (RuntimeError, ValueError, TypeError):
            if production_mode():
                raise RuntimeError("Production semantic embedding inference failed") from None
            raw_sim = _tf_idf_semantic_fallback(cand_text, job_text)
    else:
        if production_mode():
            raise RuntimeError("Production semantic embedding model is unavailable")
        raw_sim = _tf_idf_semantic_fallback(cand_text, job_text)

    # Linear mapping from [-1, 1] to [0, 1], clipped
    norm_sim = float(np.clip((raw_sim + 1.0) / 2.0, 0.0, 1.0))
    return norm_sim, backend


def calculate_semantic_factor(
    listing: Listing, profile: Profile, preference: Preference | None = None
) -> float | None:
    """Compatibility score-only API; score breakdowns retain the actual backend."""
    return semantic_factor_details(listing, profile, preference)[0]


def _contains_term(haystack: str, term: str) -> bool:
    return bool(term and re.search(rf"(?<!\w){re.escape(term)}(?!\w)", haystack))


def calculate_preference_factor(
    listing: Listing,
    preference: Preference | None,
) -> tuple[float | None, list[str]]:
    """
    Computes preference fit = satisfied soft preferences / assessable configured preferences.
    Missing listing values are unavailable, not failures.
    """
    if not preference:
        return None, ["No preferences configured; factor unavailable"]

    explanations: list[str] = []
    satisfied = 0
    assessable = 0

    # 1. Target Role match
    if preference.target_roles:
        assessable += 1
        listing_title_norm = _normalize_token(listing.title)
        role_matched = any(
            _contains_term(listing_title_norm, _normalize_token(role))
            for role in preference.target_roles
        )
        if role_matched:
            satisfied += 1
            explanations.append(f"Role match: '{listing.title}' matches target roles")
        else:
            explanations.append(
                f"Role non-match: '{listing.title}' not in target roles"
            )

    # 2. Domain / Industry match
    if preference.domains:
        assessable += 1
        desc_norm = _normalize_token(f"{listing.title} {listing.description}")
        domain_matched = any(
            _contains_term(desc_norm, _normalize_token(domain))
            for domain in preference.domains
        )
        if domain_matched:
            satisfied += 1
            explanations.append("Domain match: Job aligns with target domain")
        else:
            explanations.append(
                "Domain non-match: Job does not contain target domain keywords"
            )

    # 3. Location match
    if preference.locations and (
        listing.locations or listing.work_mode == WorkMode.REMOTE
    ):
        assessable += 1
        loc_pref_norm = {_normalize_token(l) for l in preference.locations}
        listing_loc_norm = {_normalize_token(l) for l in listing.locations}
        if listing.work_mode == WorkMode.REMOTE or any(
            _contains_term(location, preferred)
            for location in listing_loc_norm
            for preferred in loc_pref_norm
        ):
            satisfied += 1
            explanations.append(
                f"Location match: Role location {listing.locations} aligns with preferences"
            )
        else:
            explanations.append(
                f"Location non-match: {listing.locations} not in preferred locations"
            )

    # 4. Work mode match
    if preference.work_modes and listing.work_mode != WorkMode.UNKNOWN:
        assessable += 1
        if listing.work_mode in preference.work_modes:
            satisfied += 1
            explanations.append(
                f"Work mode match: {listing.work_mode.value} is accepted"
            )
        else:
            explanations.append(
                f"Work mode non-match: {listing.work_mode.value} not preferred"
            )

    # 5. Stipend preference
    if (
        preference.min_stipend is not None
        and listing.stipend is not None
        and listing.currency.upper() == "INR"
    ):
        assessable += 1
        if listing.stipend >= preference.min_stipend:
            satisfied += 1
            explanations.append(
                f"Stipend match: {listing.stipend} >= min {preference.min_stipend}"
            )
        else:
            explanations.append(
                f"Stipend lower than desired: {listing.stipend} < min {preference.min_stipend}"
            )

    if assessable == 0:
        return None, ["No assessable preferences against listing attributes"]

    score = satisfied / assessable
    return score, explanations


def calculate_deadline_factor(
    listing: Listing,
    current_date: date | None = None,
) -> tuple[float | None, str | None]:
    """
    For unexpired listings with deadline: D = 1 - min(days_remaining / 30, 1).
    Missing deadline is unavailable and excluded from weighted denominator.
    """
    if not listing.deadline:
        return None, "Deadline unspecified in listing (factor unavailable)"

    if current_date is None:
        current_date = datetime.now(UTC).date()

    try:
        clean_deadline = listing.deadline.strip().split("T")[0]
        deadline_date = datetime.strptime(clean_deadline, "%Y-%m-%d").date()
    except (ValueError, TypeError, AttributeError):
        return None, f"Could not parse deadline '{listing.deadline}'"

    days_remaining = (deadline_date - current_date).days
    if days_remaining < 0:
        # Expired roles are eliminated by eligibility before ranking; this factor is unavailable.
        return None, f"Deadline expired {abs(days_remaining)} days ago"

    # Formula per Table 7: D = 1 - min(days_remaining / 30, 1)
    urgency = 1.0 - min(days_remaining / 30.0, 1.0)
    return urgency, f"{days_remaining} days remaining (Urgency score: {urgency:.2f})"


def score_opportunity(
    listing: Listing,
    profile: Profile,
    preference: Preference | None = None,
    current_date: date | None = None,
    custom_weights: dict[str, float] | None = None,
) -> ScoreBreakdown:
    """
    Computes transparent hybrid match score with step-by-step audit explanations.
    """
    weights = DEFAULT_WEIGHTS | (custom_weights or {})
    if weights.keys() != DEFAULT_WEIGHTS.keys() or any(
        not np.isfinite(w) or w < 0 for w in weights.values()
    ):
        raise ValueError(
            "Ranking weights must use known factors and finite non-negative values"
        )
    explanations: list[str] = []

    # 1. Skills factor
    skill_evidence = assess_skill_evidence(listing, profile)
    skills_score, matched_skills, missing_skills, coverage = calculate_skills_factor(
        listing, profile
    )
    if skills_score is not None:
        explanations.append(
            f"Skills factor: {skills_score:.2f} ({len(matched_skills)} matched, {len(missing_skills)} explicitly absent, {len(skill_evidence['unknown'])} unknown, coverage={coverage:.2f})"
        )
    else:
        explanations.append(
            "Skills factor: Unavailable (no assessed required-skill evidence)"
        )

    # 2. Semantic fit factor
    semantic_score, actual_semantic_backend = semantic_factor_details(
        listing, profile, preference
    )
    if semantic_score is not None:
        explanations.append(
            f"Semantic fit factor: {semantic_score:.2f} (semantic similarity)"
        )
    else:
        explanations.append("Semantic fit factor: Unavailable")

    # 3. Preference fit factor
    pref_score, pref_expl = calculate_preference_factor(listing, preference)
    if pref_score is not None:
        explanations.append(
            f"Preference fit factor: {pref_score:.2f} ({', '.join(pref_expl)})"
        )
    else:
        explanations.append("Preference fit factor: Unavailable")

    # 4. Deadline factor
    deadline_score, deadline_expl = calculate_deadline_factor(listing, current_date)
    if deadline_score is not None:
        explanations.append(
            f"Deadline urgency factor: {deadline_score:.2f} ({deadline_expl})"
        )
    else:
        explanations.append(f"Deadline urgency factor: {deadline_expl}")

    factor_scores: dict[str, float | None] = {
        "skills": skills_score,
        "semantic_fit": semantic_score,
        "preference_fit": pref_score,
        "deadline": deadline_score,
    }

    # Weight renormalization over available factors
    available_factors = {k: v for k, v in factor_scores.items() if v is not None}
    sum_available_weights = sum(weights[k] for k in available_factors)

    if sum_available_weights > 0:
        normalized_weights = {
            k: weights[k] / sum_available_weights for k in available_factors
        }
        composite_score = sum(
            normalized_weights[k] * available_factors[k] for k in available_factors
        )
        composite_score = float(np.clip(composite_score, 0.0, 1.0))
        explanations.append(
            f"Composite Score: {composite_score:.4f} (renormalized across {list(available_factors.keys())})"
        )
    else:
        normalized_weights = {}
        composite_score = None
        explanations.append(
            "Composite Score: None (No usable factors available for ranking)"
        )

    return ScoreBreakdown(
        factor_scores=factor_scores,
        weights_version=RANKER_VERSION
        if not custom_weights
        else RANKER_VERSION
        + "/"
        + sha256(json.dumps(weights, sort_keys=True).encode()).hexdigest()[:12],
        semantic_backend=actual_semantic_backend,
        embedding_revision=EMBEDDING_MODEL_REVISION
        if actual_semantic_backend == EMBEDDING_MODEL_NAME
        else None,
        weights_used=normalized_weights,
        total_score=composite_score,
        missing_skills=missing_skills,
        matched_skills=matched_skills,
        unknown_skills=skill_evidence["unknown"],
        evidence_coverage=coverage,
        explanations=explanations,
    )


def rank_opportunities(
    listings: list[Listing],
    profile: Profile,
    preference: Preference | None = None,
    current_date: date | None = None,
    custom_weights: dict[str, float] | None = None,
) -> list[tuple[Listing, ScoreBreakdown]]:
    """
    Ranks multiple listings by composite score in descending order.
    Unranked (None score) items are placed at the end.
    Supports versioned custom_weights for feedback-adjusted ranking.
    """
    scored = []
    for l in listings:
        sb = score_opportunity(
            l,
            profile,
            preference,
            current_date=current_date,
            custom_weights=custom_weights,
        )
        scored.append((l, sb))

    # Sort descending by total_score (handling None)
    scored.sort(
        key=lambda item: (item[1].total_score is not None, item[1].total_score or -1.0),
        reverse=True,
    )
    return scored
