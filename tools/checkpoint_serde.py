"""Explicit reconstruction boundary for private LangGraph checkpoints.

Checkpoint bytes remain trusted application storage, never a client import format.
Only these domain types and LangGraph's built-in safe types may be reconstructed.
No pickle fallback or module-wide wildcard is enabled.
"""

from langgraph.checkpoint.serde.jsonplus import JsonPlusSerializer

DOMAIN_CHECKPOINT_TYPES = tuple(
    ("tools.schemas", name)
    for name in (
        "WorkMode", "EligibilityVerdict", "RiskSeverity", "ClaimStatus", "UserDecision",
        "TrackerEventType", "Education", "Skill", "Project", "Experience", "EvidenceFact",
        "Profile", "Preference", "Listing", "EligibilityResult", "RiskFlag", "ScamCheckResult",
        "ScoreBreakdown", "ClaimAudit", "ApplicationDraft", "Approval", "TrackerEvent",
    )
) + (
    ("agent.limits", "ExecutionBudget"),
    ("agent.planner", "SearchPlan"),
    ("agent.planner", "ObservationEvaluation"),
)


def checkpoint_serializer() -> JsonPlusSerializer:
    return JsonPlusSerializer(
        pickle_fallback=False,
        allowed_json_modules=DOMAIN_CHECKPOINT_TYPES,
        allowed_msgpack_modules=DOMAIN_CHECKPOINT_TYPES,
    )
