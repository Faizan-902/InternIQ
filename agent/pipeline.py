"""Complete discovery, verification, drafting, and resumable human approval workflow."""

from datetime import date
from typing import Any, Literal
from uuid import NAMESPACE_URL, uuid5

from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import interrupt
from pydantic import Field

from agent.checkpointer import HybridSqliteCheckpointer
from agent.graph import (
    InternIQAgentState, act_node, observe_node, perceive_node, plan_node,
    route_after_observe,
)
from agent.memory import AgentMemoryManager
from agent.verifier import ClaimVerifier
from tools.docgen import generate_configured_application_draft as generate_application_draft
from tools.eligibility import check_eligibility
from tools.packet import build_application_packet
from tools.packet_identity import packet_fingerprint
from tools.ranker import DEFAULT_WEIGHTS, RANKER_VERSION, rank_opportunities
from tools.scam_check import check_scam_signals
from tools.schemas import Approval, EligibilityVerdict, TrackerEvent, TrackerEventType, UserDecision
from tools.tracker import ApplicationTracker
from tools.runtime import production_mode
from tools.listing_requirements import normalize_listing_requirements
from tools.source_freshness import SourceFreshness, check_source_freshness


class ApplicationState(InternIQAgentState):
    operation: Literal["discover", "prepare_packet"] = "discover"
    workspace_id: str = "default"
    reference_date: date | None = None
    max_packets: int = Field(5, ge=1, le=10)
    packets: dict[str, dict[str, Any]] = Field(default_factory=dict)
    recorded_event_id: str | None = None
    applied_listing_ids: list[str] = Field(default_factory=list)
    custom_weights: dict[str, float] | None = None
    use_feedback_weights: bool = False
    ranking_weights_version: str = "v1.0-default"
    ranking_weights_used: dict[str, float] = Field(default_factory=dict)
    review_ranked_listing_ids: list[str] = Field(default_factory=list)
    faiss_matches: list[dict[str, Any]] = Field(default_factory=list)
    source_verification: dict[str, dict[str, Any]] = Field(default_factory=dict)


def validate_run(state: ApplicationState) -> dict[str, Any]:
    if state.operation == "prepare_packet" and (len(state.listings) != 1 or state.csv_content or state.source_config):
        return {"completion_status": "failed_validation", "errors": [*state.errors, "Packet preparation requires exactly one selected listing and no discovery inputs."]}
    if state.profile is None or state.preference is None:
        return {"completion_status": "failed_validation", "errors": [*state.errors, "Profile and preferences are required."]}
    if state.profile.profile_id != state.preference.profile_id:
        return {"completion_status": "failed_validation", "errors": [*state.errors, "Profile and preferences must belong to the same student."]}
    if not state.profile.confirmed_by_user:
        return {"completion_status": "failed_validation", "errors": [*state.errors, "Review and confirm the extracted profile before running the application workflow."]}
    return {
        **perceive_node(state), "approval": None, "recorded_event_id": None,
        "listings": [normalize_listing_requirements(item) for item in state.listings],
        "eligibility_map": {}, "risk_map": {}, "scores_map": {},
        "ranked_listing_ids": [], "drafts_map": {}, "packets": {}, "source_verification": {},
    }


def vet_node(state: ApplicationState) -> dict[str, Any]:
    new_budget = state.budget.model_copy(deep=True)
    new_budget.start_timer()
    errors = list(state.errors or [])
    if new_budget.is_timed_out():
        errors.append("Budget timeout exceeded before vetting stage.")
        return {
            "budget": new_budget,
            "eligibility_map": dict(state.eligibility_map or {}),
            "risk_map": dict(state.risk_map or {}),
            "completion_status": "partial_budget_exhausted",
            "errors": errors,
        }

    eligibility = dict(state.eligibility_map or {})
    risks = dict(state.risk_map or {})
    max_batch = max(1, getattr(new_budget, "max_candidate_batch", 50))
    listings_to_vet = state.listings[:max_batch]
    timed_out = False

    if len(state.listings) > max_batch:
        errors.append(f"Candidate batch capped at {max_batch} of {len(state.listings)} listings.")

    for listing in listings_to_vet:
        if new_budget.is_timed_out():
            timed_out = True
            errors.append(f"Budget timeout reached during vetting at listing {listing.listing_id}.")
            break
        eligibility[listing.listing_id] = check_eligibility(
            listing, state.profile, state.preference, current_date=state.reference_date,
        )
        risks[listing.listing_id] = check_scam_signals(listing).flags

    status = "partial_budget_exhausted" if timed_out else "vetted"
    return {
        "budget": new_budget,
        "eligibility_map": eligibility,
        "risk_map": risks,
        "completion_status": status,
        "errors": errors,
    }


def rank_node(
    state: ApplicationState,
    memory_manager: AgentMemoryManager | None = None,
) -> dict[str, Any]:
    new_budget = state.budget.model_copy(deep=True)
    new_budget.start_timer()
    errors = list(state.errors or [])
    if new_budget.is_timed_out():
        errors.append("Budget timeout exceeded before ranking stage.")
        return {
            "budget": new_budget,
            "scores_map": dict(state.scores_map or {}),
            "ranked_listing_ids": list(state.ranked_listing_ids or []),
            "completion_status": "partial_budget_exhausted",
            "errors": errors,
        }

    applied_ids = set(state.applied_listing_ids or [])
    candidates = [
        listing for listing in state.listings
        if listing.listing_id not in applied_ids
        and listing.listing_id in state.eligibility_map
        and state.eligibility_map[listing.listing_id].verdict in {EligibilityVerdict.ELIGIBLE, EligibilityVerdict.UNKNOWN}
        and not state.risk_map.get(listing.listing_id, [])
    ]
    max_batch = max(1, getattr(new_budget, "max_candidate_batch", 50))
    candidates = candidates[:max_batch]

    # Relevance is separate from eligibility: safe UNKNOWN roles can be scored
    # for review, but only ELIGIBLE IDs may enter draft generation below.
    faiss_matches: list[dict[str, Any]] = []
    scope = state.workspace_id
    if memory_manager is not None and candidates:
        memory_manager.index_listings(candidates, user_scope=scope)
        faiss_matches = memory_manager.retrieve_similar_listings(
            state.profile, state.preference, top_k=len(candidates), user_scope=scope
        )

    # Determine ranking weights: explicit custom_weights -> opted-in feedback weights -> default
    constraints = (state.preference.constraints if state.preference and state.preference.constraints else {}) or {}
    custom_weights = state.custom_weights or constraints.get("custom_weights")
    weights_version = f"{RANKER_VERSION}-custom" if custom_weights else RANKER_VERSION

    opted_in_feedback = bool(state.use_feedback_weights or constraints.get("use_feedback_weights"))
    if not custom_weights and opted_in_feedback and memory_manager is not None:
        ws_id = getattr(state, "workspace_id", None) or "default"
        try:
            fb_weights, fb_version = memory_manager.compute_feedback_weights(workspace_id=ws_id)
        except TypeError:
            fb_weights, fb_version = memory_manager.compute_feedback_weights()
        if fb_version != "v1.0-default":
            custom_weights = fb_weights
            weights_version = fb_version

    ranked = rank_opportunities(
        candidates, state.profile, state.preference, current_date=state.reference_date, custom_weights=custom_weights,
    )
    recorded_weights = dict(
        custom_weights or {"skills": 0.35, "semantic_fit": 0.35, "preference_fit": 0.20, "deadline": 0.10}
    )
    return {
        "budget": new_budget,
        "scores_map": {listing.listing_id: score for listing, score in ranked},
        "ranked_listing_ids": [listing.listing_id for listing, score in ranked
                               if score.total_score is not None
                               and state.eligibility_map[listing.listing_id].verdict == EligibilityVerdict.ELIGIBLE],
        "review_ranked_listing_ids": [listing.listing_id for listing, score in ranked
                                      if score.total_score is not None
                                      and state.eligibility_map[listing.listing_id].verdict == EligibilityVerdict.UNKNOWN],
        "ranking_weights_version": weights_version,
        "ranking_weights_used": recorded_weights,
        "faiss_matches": faiss_matches,
        "completion_status": "ranked",
        "errors": errors,
    }


def generate_node(state: ApplicationState, draft_generator=None, source_verifier=None) -> dict[str, Any]:
    new_budget = state.budget.model_copy(deep=True)
    new_budget.start_timer()
    errors = list(state.errors or [])
    if new_budget.is_timed_out() or not new_budget.can_consume_tokens(1):
        errors.append("Budget exhausted before draft generation stage.")
        return {
            "budget": new_budget,
            "drafts_map": dict(state.drafts_map or {}),
            "packets": dict(state.packets or {}),
            "completion_status": "partial_budget_exhausted",
            "errors": errors,
        }

    listings = {listing.listing_id: listing for listing in state.listings}
    drafts, packets, source_checks = {}, {}, {}
    eligibility = dict(state.eligibility_map)
    budget_exhausted = False

    # Total packets are bounded by state.max_packets; max_generation_attempts bounds
    # claim-verifier repair retries per individual draft rather than total packets.
    for listing_id in state.ranked_listing_ids[:state.max_packets]:
        if new_budget.is_timed_out() or not new_budget.can_consume_tokens(1):
            budget_exhausted = True
            reason = new_budget.exhaustion_reason() or "budget_exhausted"
            errors.append(f"Budget limit ({reason}) reached during draft generation at listing {listing_id}.")
            break
        listing = listings[listing_id]
        if production_mode() or source_verifier is not None:
            if not new_budget.can_call_tool():
                budget_exhausted = True
                errors.append("Source verification tool budget exhausted before packet generation.")
                break
            new_budget.record_tool_call()
        source_check = SourceFreshness.model_validate((source_verifier or check_source_freshness)(listing)) if production_mode() or source_verifier is not None else SourceFreshness(status="manual_unverified", reason="Development run: live source verification was not executed.")
        source_checks[listing_id] = source_check.model_dump(mode="json")
        if source_check.status not in {"matched", "manual_unverified"}:
            errors.append(f"Source verification blocks packet {listing_id}: {source_check.reason}")
            eligibility[listing_id] = eligibility[listing_id].model_copy(update={
                "verdict": EligibilityVerdict.UNKNOWN,
                "reasons": [*eligibility[listing_id].reasons, source_check.reason],
                "unknown_factors": [*eligibility[listing_id].unknown_factors, "source_freshness"],
            })
            continue
        if new_budget.is_timed_out():
            budget_exhausted = True
            errors.append("Budget exhausted during source verification; no draft generated.")
            break
        draft = (draft_generator or generate_application_draft)(
            listing, state.profile, max_regeneration_attempts=new_budget.max_generation_attempts,
        )
        gen_meta = getattr(draft, "generation_metadata", {}) or {}
        tokens_used = int(gen_meta.get("input_tokens", 0) or 0) + int(gen_meta.get("output_tokens", 0) or 0)
        if tokens_used > 0 and not new_budget.try_consume_tokens(tokens_used):
            budget_exhausted = True
            errors.append(f"Token budget exceeded during draft generation at listing {listing_id}.")
            break
        if draft.is_fully_grounded:
            drafts[listing_id] = draft
            packets[listing_id] = build_application_packet(listing, state.profile, draft, state.scores_map[listing_id])
            packets[listing_id]["source_verification"] = source_checks[listing_id]

    if packets:
        new_budget.pause_for_human_review()
        status = "awaiting_approval"
    elif budget_exhausted:
        status = "partial_budget_exhausted"
    else:
        status = "no_reviewable_matches"

    return {
        "budget": new_budget,
        "drafts_map": drafts,
        "packets": packets,
        "source_verification": source_checks,
        "eligibility_map": eligibility,
        "completion_status": status,
        "errors": errors,
    }


def approve_node(state: ApplicationState) -> dict[str, Any]:
    # The graph pauses here. Merely creating a packet never writes a tracker event.
    response = interrupt({
        "run_id": state.run_id,
        "message": "Review a packet and confirm save_draft or update_tracker after manual submission.",
        "packets": state.packets,
    })
    new_budget = state.budget.model_copy(deep=True)
    new_budget.resume_from_human_review()
    approval = Approval.model_validate(response)
    if approval.run_id != state.run_id or approval.opportunity_id not in state.drafts_map:
        return {"budget": new_budget, "approval": None, "completion_status": "invalid_approval"}
    if approval.packet_fingerprint and approval.packet_fingerprint != packet_fingerprint(state.drafts_map[approval.opportunity_id]):
        return {"budget": new_budget, "approval": None, "completion_status": "revision_required"}
    if approval.action not in {"save_draft", "update_tracker"}:
        return {"budget": new_budget, "approval": None, "completion_status": "invalid_approval"}
    status = "approved" if approval.user_decision == UserDecision.APPROVE else "review_closed"
    if approval.edited_fields:
        return {"budget": new_budget, "approval": None, "completion_status": "revision_required"}
    return {"budget": new_budget, "approval": approval, "completion_status": status}


def build_application_graph(
    tracker: ApplicationTracker,
    checkpointer=None,
    memory_manager: AgentMemoryManager | None = None,
    draft_generator=None,
    checkpoint_db_path: str | None = None,
    source_verifier=None,
):
    """Compile a graph that pauses for a Command(resume=Approval payload).

    Defaults to HybridSqliteCheckpointer backed by SQLite alongside tracker.db_path
    when persistent disk storage is available, surviving process restarts and supporting
    verified thread/workspace checkpoint deletion.
    """
    memory = memory_manager if memory_manager is not None else AgentMemoryManager(tracker=tracker)
    if checkpointer is None:
        if checkpoint_db_path:
            checkpointer = HybridSqliteCheckpointer(checkpoint_db_path)
        elif tracker.db_path and tracker.db_path != ":memory:":
            checkpointer = HybridSqliteCheckpointer(f"{tracker.db_path}.checkpoints.db")
        else:
            from tools.checkpoint_serde import checkpoint_serializer

            checkpointer = InMemorySaver(serde=checkpoint_serializer())

    def perceive_with_memory(state: ApplicationState) -> dict[str, Any]:
        update = validate_run(state)
        if update.get("completion_status") == "failed_validation":
            return update
        ws_id = getattr(state, "workspace_id", None) or "default"
        try:
            applied_ids = memory.prepare_run(
                state.profile, state.preference, state.run_id, workspace_id=ws_id
            )
        except TypeError:
            applied_ids = memory.prepare_run(state.profile, state.preference, state.run_id)
        update["applied_listing_ids"] = sorted(applied_ids)
        return update

    def record_node(state: ApplicationState) -> dict[str, Any]:
        budget = state.budget.model_copy(deep=True)
        approval = state.approval
        if approval is None or approval.user_decision != UserDecision.APPROVE:
            return {"budget": budget, "completion_status": "invalid_approval"}
        if budget.is_timed_out():
            return {"budget": budget, "completion_status": "partial_budget_exhausted", "approval": None}
        listing = next(item for item in state.listings if item.listing_id == approval.opportunity_id)
        if approval.packet_fingerprint and approval.packet_fingerprint != packet_fingerprint(state.drafts_map[approval.opportunity_id]):
            return {"budget": budget, "completion_status": "approval_expired", "approval": None}
        source_checks = dict(state.source_verification)
        if production_mode() or source_verifier is not None:
            baseline = state.source_verification.get(listing.listing_id, {})
            if not baseline or baseline.get("status") == "matched" and not baseline.get("digest"):
                return {"budget": budget, "completion_status": "source_refresh_required", "approval": None,
                    "errors": [*state.errors, "Source verification baseline is missing. Generate and review a new packet."]}
            if not budget.can_call_tool():
                return {"budget": budget, "completion_status": "partial_budget_exhausted", "approval": None}
            budget.record_tool_call()
            current = SourceFreshness.model_validate((source_verifier or check_source_freshness)(listing, expected_digest=baseline.get("digest")))
            source_checks[listing.listing_id] = current.model_dump(mode="json")
            if budget.is_timed_out():
                return {"budget": budget, "completion_status": "partial_budget_exhausted", "approval": None,
                    "source_verification": source_checks}
            if current.status not in {"matched", "manual_unverified"} or current.status != baseline.get("status"):
                return {"budget": budget, "completion_status": "source_refresh_required", "approval": None,
                    "source_verification": {**state.source_verification, listing.listing_id: current.model_dump(mode="json")},
                    "errors": [*state.errors, current.reason]}
        # Recheck after the human pause. Deadlines or profile evidence may have changed.
        eligibility = check_eligibility(listing, state.profile, state.preference)
        draft = ClaimVerifier(state.profile, listing).audit_draft(state.drafts_map[listing.listing_id].model_copy(deep=True))
        if eligibility.verdict != EligibilityVerdict.ELIGIBLE or check_scam_signals(listing).flags or not draft.is_fully_grounded:
            return {"budget": budget, "completion_status": "approval_expired", "approval": None}
        event_type = TrackerEventType.SAVED if approval.action == "save_draft" else TrackerEventType.APPLIED
        event_key = str(uuid5(NAMESPACE_URL, f"interniq/{state.run_id}/{listing.listing_id}/{event_type.value}"))
        event = TrackerEvent(
            event_id=event_key, opportunity_id=listing.listing_id,
            event_type=event_type, event_time=approval.decided_at,
            user_confirmed=True, idempotency_key=event_key,
            notes=f"Student confirmed {approval.action} for run {state.run_id}.",
        )
        ws_id = state.workspace_id or "default"
        draft.approved_at = approval.decided_at
        tracker.save_approval(approval, workspace_id=ws_id)
        for success in (
            tracker.save_profile(state.profile, workspace_id=ws_id),
            tracker.save_opportunity(listing, workspace_id=ws_id),
            tracker.save_draft(draft, workspace_id=ws_id),
            tracker.record_event(event, workspace_id=ws_id),
        ):
            if not success:
                raise RuntimeError("Application record could not be persisted")
        memory.complete_run(
            state.run_id,
            "recorded",
            {"opportunity_id": listing.listing_id, "action": approval.action, "event_id": event_key},
        )
        return {"budget": budget, "completion_status": "recorded", "recorded_event_id": event_key, "source_verification": source_checks}

    graph = StateGraph(ApplicationState)
    for name, node in (
        ("perceive", perceive_with_memory), ("plan", plan_node), ("act", act_node),
        ("observe", observe_node), ("vet", vet_node), ("rank", lambda state: rank_node(state, memory_manager=memory)),
        ("generate", lambda state: generate_node(state, draft_generator, source_verifier)), ("approve", approve_node), ("record", record_node),
    ):
        graph.add_node(name, node)
    graph.add_edge(START, "perceive")
    # A selected listing needs re-vetting, ranking and generation, not another search.
    # Both operations share the durable checkpoint, review and record nodes.
    graph.add_conditional_edges("perceive", lambda s: "stop" if s.completion_status == "failed_validation" else "vet" if s.operation == "prepare_packet" else "plan", {"stop": END, "plan": "plan", "vet": "vet"})
    graph.add_conditional_edges("plan", lambda s: "stop" if s.completion_status.startswith("failed_") else "act" if s.completion_status in {"planned", "replanned"} else "vet", {"stop": END, "act": "act", "vet": "vet"})
    graph.add_edge("act", "observe")
    graph.add_conditional_edges("observe", route_after_observe, {"replan": "plan", "sufficient": "vet", "exhausted": "vet"})
    graph.add_conditional_edges(
        "vet",
        lambda s: "stop" if s.completion_status == "partial_budget_exhausted" else "rank",
        {"stop": END, "rank": "rank"},
    )
    graph.add_conditional_edges(
        "rank",
        lambda s: "stop" if s.completion_status == "partial_budget_exhausted" else "generate",
        {"stop": END, "generate": "generate"},
    )
    graph.add_conditional_edges("generate", lambda s: "review" if s.packets else "stop", {"review": "approve", "stop": END})
    graph.add_conditional_edges("approve", lambda s: "record" if s.completion_status == "approved" else "stop", {"record": "record", "stop": END})
    graph.add_edge("record", END)
    return graph.compile(checkpointer=checkpointer)
