"""Complete discovery, verification, drafting, and resumable human approval workflow."""

from datetime import date
from typing import Any
from uuid import NAMESPACE_URL, uuid5

from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import interrupt
from pydantic import Field

from agent.graph import (
    InternIQAgentState, act_node, observe_node, perceive_node, plan_node,
    route_after_observe,
)
from agent.memory import AgentMemoryManager
from agent.verifier import ClaimVerifier
from tools.docgen import generate_configured_application_draft as generate_application_draft
from tools.eligibility import check_eligibility
from tools.packet import build_application_packet
from tools.ranker import rank_opportunities
from tools.scam_check import check_scam_signals
from tools.schemas import Approval, EligibilityVerdict, TrackerEvent, TrackerEventType, UserDecision
from tools.tracker import ApplicationTracker


class ApplicationState(InternIQAgentState):
    reference_date: date | None = None
    max_packets: int = Field(5, ge=1, le=10)
    packets: dict[str, dict[str, Any]] = Field(default_factory=dict)
    recorded_event_id: str | None = None
    applied_listing_ids: list[str] = Field(default_factory=list)


def validate_run(state: ApplicationState) -> dict[str, Any]:
    if state.profile is None or state.preference is None:
        return {"completion_status": "failed_validation", "errors": [*state.errors, "Profile and preferences are required."]}
    if state.profile.profile_id != state.preference.profile_id:
        return {"completion_status": "failed_validation", "errors": [*state.errors, "Profile and preferences must belong to the same student."]}
    return {
        **perceive_node(state), "approval": None, "recorded_event_id": None,
        "eligibility_map": {}, "risk_map": {}, "scores_map": {},
        "ranked_listing_ids": [], "drafts_map": {}, "packets": {},
    }


def vet_node(state: ApplicationState) -> dict[str, Any]:
    eligibility = {}
    risks = {}
    for listing in state.listings:
        eligibility[listing.listing_id] = check_eligibility(
            listing, state.profile, state.preference, current_date=state.reference_date,
        )
        risks[listing.listing_id] = check_scam_signals(listing).flags
    return {"eligibility_map": eligibility, "risk_map": risks, "completion_status": "vetted"}


def rank_node(state: ApplicationState) -> dict[str, Any]:
    applied_ids = set(state.applied_listing_ids or [])
    candidates = [
        listing for listing in state.listings
        if listing.listing_id not in applied_ids
        and state.eligibility_map[listing.listing_id].verdict == EligibilityVerdict.ELIGIBLE
        and not state.risk_map[listing.listing_id]
    ]
    ranked = rank_opportunities(candidates, state.profile, state.preference, current_date=state.reference_date)
    return {
        "scores_map": {listing.listing_id: score for listing, score in ranked},
        "ranked_listing_ids": [listing.listing_id for listing, score in ranked if score.total_score is not None],
        "completion_status": "ranked",
    }


def generate_node(state: ApplicationState, draft_generator=None) -> dict[str, Any]:
    listings = {listing.listing_id: listing for listing in state.listings}
    drafts, packets = {}, {}
    for listing_id in state.ranked_listing_ids[:state.max_packets]:
        listing = listings[listing_id]
        draft = (draft_generator or generate_application_draft)(
            listing, state.profile, max_regeneration_attempts=state.budget.max_generation_attempts,
        )
        if draft.is_fully_grounded:
            drafts[listing_id] = draft
            packets[listing_id] = build_application_packet(listing, state.profile, draft, state.scores_map[listing_id])
    return {
        "drafts_map": drafts, "packets": packets,
        "completion_status": "awaiting_approval" if packets else "no_reviewable_matches",
    }


def approve_node(state: ApplicationState) -> dict[str, Any]:
    # The graph pauses here. Merely creating a packet never writes a tracker event.
    response = interrupt({
        "run_id": state.run_id,
        "message": "Review a packet and confirm save_draft or update_tracker after manual submission.",
        "packets": state.packets,
    })
    approval = Approval.model_validate(response)
    if approval.run_id != state.run_id or approval.opportunity_id not in state.drafts_map:
        return {"approval": None, "completion_status": "invalid_approval"}
    if approval.action not in {"save_draft", "update_tracker"}:
        return {"approval": None, "completion_status": "invalid_approval"}
    status = "approved" if approval.user_decision == UserDecision.APPROVE else "review_closed"
    if approval.edited_fields:
        return {"approval": None, "completion_status": "revision_required"}
    return {"approval": approval, "completion_status": status}


def build_application_graph(
    tracker: ApplicationTracker,
    checkpointer=None,
    memory_manager: AgentMemoryManager | None = None,
    draft_generator=None,
):
    """Compile a graph that pauses for a Command(resume=Approval payload).

    Pass a durable LangGraph checkpointer when runs must survive process restarts.
    Each run needs its own configurable.thread_id. The default is process-local.
    """
    memory = memory_manager if memory_manager is not None else AgentMemoryManager(tracker=tracker)

    def perceive_with_memory(state: ApplicationState) -> dict[str, Any]:
        update = validate_run(state)
        if update.get("completion_status") == "failed_validation":
            return update
        applied_ids = memory.prepare_run(state.profile, state.preference, state.run_id)
        update["applied_listing_ids"] = sorted(applied_ids)
        return update

    def record_node(state: ApplicationState) -> dict[str, Any]:
        approval = state.approval
        if approval is None or approval.user_decision != UserDecision.APPROVE:
            return {"completion_status": "invalid_approval"}
        listing = next(item for item in state.listings if item.listing_id == approval.opportunity_id)
        # Recheck after the human pause. Deadlines or profile evidence may have changed.
        eligibility = check_eligibility(listing, state.profile, state.preference)
        draft = ClaimVerifier(state.profile, listing).audit_draft(state.drafts_map[listing.listing_id].model_copy(deep=True))
        if eligibility.verdict != EligibilityVerdict.ELIGIBLE or check_scam_signals(listing).flags or not draft.is_fully_grounded:
            return {"completion_status": "approval_expired", "approval": None}
        event_type = TrackerEventType.SAVED if approval.action == "save_draft" else TrackerEventType.APPLIED
        event_key = str(uuid5(NAMESPACE_URL, f"interniq/{state.run_id}/{listing.listing_id}/{event_type.value}"))
        event = TrackerEvent(
            event_id=event_key, opportunity_id=listing.listing_id,
            event_type=event_type, event_time=approval.decided_at,
            user_confirmed=True, idempotency_key=event_key,
            notes=f"Student confirmed {approval.action} for run {state.run_id}.",
        )
        draft.approved_at = approval.decided_at
        for success in (
            tracker.save_profile(state.profile), tracker.save_opportunity(listing),
            tracker.save_draft(draft), tracker.record_event(event),
        ):
            if not success:
                raise RuntimeError("Application record could not be persisted")
        memory.complete_run(
            state.run_id,
            "recorded",
            {"opportunity_id": listing.listing_id, "action": approval.action, "event_id": event_key},
        )
        return {"completion_status": "recorded", "recorded_event_id": event_key}

    graph = StateGraph(ApplicationState)
    for name, node in (
        ("perceive", perceive_with_memory), ("plan", plan_node), ("act", act_node),
        ("observe", observe_node), ("vet", vet_node), ("rank", rank_node),
        ("generate", lambda state: generate_node(state, draft_generator)), ("approve", approve_node), ("record", record_node),
    ):
        graph.add_node(name, node)
    graph.add_edge(START, "perceive")
    graph.add_conditional_edges("perceive", lambda s: "stop" if s.completion_status == "failed_validation" else "plan", {"stop": END, "plan": "plan"})
    graph.add_conditional_edges("plan", lambda s: "act" if s.completion_status in {"planned", "replanned"} else "vet", {"act": "act", "vet": "vet"})
    graph.add_edge("act", "observe")
    graph.add_conditional_edges("observe", route_after_observe, {"replan": "plan", "sufficient": "vet", "exhausted": "vet"})
    graph.add_edge("vet", "rank")
    graph.add_edge("rank", "generate")
    graph.add_conditional_edges("generate", lambda s: "review" if s.packets else "stop", {"review": "approve", "stop": END})
    graph.add_conditional_edges("approve", lambda s: "record" if s.completion_status == "approved" else "stop", {"record": "record", "stop": END})
    graph.add_edge("record", END)
    return graph.compile(checkpointer=checkpointer if checkpointer is not None else InMemorySaver())
