# Task 4: transparent ranking, version 2

Implemented locally for Mohd Faizan Khan's evaluation and verification scope. Current evidence is in `eval/results/` and `docs/faizan_completion/`; earlier version-1 fixture scores are historical.

The four default weights remain skills 0.35, semantic relevance 0.35, preference fit 0.20 and deadline urgency 0.10. Available factors are renormalized; a lack of usable factors returns `None`. Weights remain uncalibrated starting values. Custom weights receive a distinct version hash.

## Skill evidence

`Profile.skills` and project skills are confirmed positive structured profile evidence. `Profile.absent_skills` records explicit student-confirmed absence. A required skill with neither is unknown. Positive and explicit negative evidence cannot conflict at the schema boundary.

`assess_skill_evidence` computes:

- skill score = positive required-skill weight / assessed required-skill weight;
- coverage = assessed required-skill weight / total required-skill weight;
- matched, explicitly missing and unknown skill lists separately.

Unspecified relative skill weights default to one. `Listing.required_skill_weights` accepts only positive finite weights for unique named required skills. Unknown skills are excluded from the skill-score denominator, and displayed with coverage so sparse evidence is visible. An unknown skill is never described as a confirmed lack of competence.

The compatibility function `calculate_skills_factor` retains its four-value tuple, but its missing list now contains explicit absences only. This semantic correction is versioned as `ranker_v2`. Packet exports and the Streamlit profile/review UI carry the new evidence fields. SQLite migrations preserve them across reloads.

## Semantic relevance and reproducibility

MiniLM is pinned to `sentence-transformers/all-MiniLM-L6-v2`, revision `1110a243fdf4706b3f48f1d95db1a4f5529b4d41`, on CPU, with `local_files_only=True` and remote code disabled. The API is documented at https://sbert.net/docs/package_reference/sentence_transformer/model.html . No model is downloaded automatically.

Preprocessing is versioned as `profile-role-skill-project-v2`; cosine similarity is mapped using `clip((cosine+1)/2,0,1)`. The deterministic TF-IDF fallback is explicit. Non-finite or overflowed embedding vectors are rejected before scoring and route to that fallback. Score breakdowns record the backend actually used, including inference-time fallback, and the model revision where applicable. The manifest records installed package versions, source/dataset hashes and weights.

Missing deadlines exclude the deadline factor. Expired listings are rejected by hard eligibility in the graph before ranking. A standalone match score never overrides an eligibility verdict. Feedback storage does not imply automatic learning; `rank_opportunities(..., custom_weights=...)` exposes the versioned scoring interface for the memory owner's integration.

## Evidence

Run `.venv/bin/python -m pytest tests/unit/test_ranker.py tests/unit/test_skill_evidence.py tests/unit/test_evidence_persistence.py -q`. Full commands and executed results are in `docs/FAIZAN_WORK_COMPLETION_SUMMARY.md`.
