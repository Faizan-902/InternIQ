"""
LangGraph Agent Workflow and State Machine
Owner: Samriddhi Raj (Team HumanBot)
Status: Milestone 3 Work Item 1 (Search-Observe-Replan Loop)

This module coordinates the InternIQ agent workflow.
Milestone 3 Work Item 1 implements the Search-Observe-Replan discovery loop:
START -> Perceive -> Plan -> Act -> Observe -> Conditional Route -> (Replan -> Plan | Sufficient -> END | Exhausted -> END)

The complete verification and approval workflow is exposed by agent.pipeline.
This module retains the search-only entry point for existing callers.
"""

import time
from datetime import datetime
from typing import Any

from langgraph.graph import END, START, StateGraph
from pydantic import BaseModel, Field

from agent.limits import ExecutionBudget
from agent.planner import ObservationEvaluation, SearchPlan, SearchPlanner
from tools.eligibility import check_eligibility
from tools.fetchers import (
    ConnectorError,
    fetch_opportunities,
    fetch_opportunities_result,
    normalize_dedupe,
)
from tools.fetchers.sources import get_source_register
from tools.llm import configured_planner_model
from tools.listing_requirements import is_internship, normalize_listing_requirements
from tools.ranker import rank_opportunities
from tools.runtime import production_mode

_DEFAULT_FETCH_OPPORTUNITIES = fetch_opportunities
from tools.scam_check import check_scam_signals
from tools.schemas import (
    ApplicationDraft,
    Approval,
    EligibilityResult,
    EligibilityVerdict,
    Listing,
    Preference,
    Profile,
    RiskFlag,
    RiskSeverity,
    ScoreBreakdown,
)

# Guarded import to avoid circular dependency when tools.docgen imports agent.verifier
try:
    from tools.docgen import (
        generate_configured_application_draft as generate_application_draft,
    )
except ImportError:
    generate_application_draft = None


def _get_plan_field(plan: Any, field_name: str, default: Any = None) -> Any:
    """
    Safely extracts a field from a SearchPlan model instance, raw dict, or duck-typed object.
    """
    if plan is None:
        return default
    if isinstance(plan, dict):
        return plan.get(field_name, default)
    return getattr(plan, field_name, default)


class InternIQAgentState(BaseModel):
    run_id: str
    created_at: datetime = Field(default_factory=datetime.utcnow)
    profile: Profile | None = None
    preference: Preference | None = None
    budget: ExecutionBudget = Field(default_factory=ExecutionBudget)

    # Discovery & Listings
    listings: list[Listing] = Field(default_factory=list)
    source_status: dict[str, str] = Field(default_factory=dict)
    tool_events: list[dict[str, Any]] = Field(default_factory=list)

    # Work Item 1: Search Plan & Observation Evaluation tracking
    current_plan: SearchPlan | dict[str, Any] | None = None
    evaluation: ObservationEvaluation | None = None
    iteration: int = 1
    csv_content: str | None = None
    source_config: dict[str, Any] = Field(default_factory=dict)

    # Vetting & Ranking (Mohd Faizan Khan's components)
    eligibility_map: dict[str, EligibilityResult] = Field(default_factory=dict)
    risk_map: dict[str, list[RiskFlag]] = Field(default_factory=dict)
    scores_map: dict[str, ScoreBreakdown] = Field(default_factory=dict)
    ranked_listing_ids: list[str] = Field(default_factory=list)

    # Generation & Approval
    drafts_map: dict[str, ApplicationDraft] = Field(default_factory=dict)
    approval: Approval | None = None
    errors: list[str] = Field(default_factory=list)
    completion_status: str = "in_progress"


# =====================================================================
# Milestone 3, Work Item 1: Node Definitions
# =====================================================================

def perceive_node(state: InternIQAgentState) -> dict[str, Any]:
    """
    Validates and prepares candidate preference and profile.
    Starts the execution budget timer and returns state updates without mutating input state.
    """
    errors = list(state.errors or [])
    new_budget = state.budget.model_copy(deep=True)
    new_budget.start_timer()
    if state.preference is None:
        errors.append("Validation error: Candidate preference is missing.")
        return {
            "budget": new_budget,
            "iteration": state.iteration,
            "completion_status": "failed_validation",
            "errors": errors,
        }

    return {
        "budget": new_budget,
        "iteration": state.iteration,
        "completion_status": "perceived",
        "errors": errors,
    }


def route_after_perceive(state: InternIQAgentState) -> str:
    """
    Conditional routing function evaluated after perceive_node:
    - Returns 'plan' if candidate preference is present and valid.
    - Returns 'invalid' (routing to END) if candidate preference is missing.
    """
    if state.preference is None:
        return "invalid"
    return "plan"


def plan_node(state: InternIQAgentState, llm_callable: Any = None) -> dict[str, Any]:
    """
    Formulates the initial search plan (Attempt 1) or generates a progressively
    broadened search plan (Attempts 2, 3, 4) using SearchPlanner.
    Uses configured LLM planner when available, validates proposed sources,
    preserves hard constraints, tracks token usage, and falls back deterministically
    when unavailable or malformed.
    """
    available_sources = None
    if production_mode():
        available_sources = [key for key, policy in get_source_register().items()
                             if key in {"job_search", "greenhouse", "lever"}
                             and policy.permitted and policy.status == "configured"]
        for key in ("greenhouse", "lever"):
            if state.source_config.get(key) and key not in available_sources:
                available_sources.append(key)
        if state.csv_content or state.listings:
            available_sources.append("manual_csv")
    planner = SearchPlanner(default_sources=available_sources, enforce_allowed_sources=production_mode())
    preference = state.preference
    profile = state.profile
    new_budget = state.budget.model_copy(deep=True)
    new_budget.start_timer()
    errors = list(state.errors or [])

    if new_budget.is_timed_out() or not new_budget.can_consume_tokens(1):
        errors.append("Execution or token budget exhausted before planning stage.")
        return {
            "budget": new_budget,
            "errors": errors,
            "completion_status": "partial_budget_exhausted",
        }

    # Resolve configured LLM planner if not explicitly injected
    model_fn = llm_callable
    config_fallback_reason: str | None = None
    if model_fn is None:
        try:
            model_fn = configured_planner_model()
        except Exception:
            model_fn = None
            config_fallback_reason = "invalid_model_configuration"

    if production_mode() and not available_sources and callable(model_fn):
        return {"budget": new_budget, "errors": [*errors, "Configure an authorized source or import real opportunity records before discovery."],
                "completion_status": "failed_source_configuration"}

    def _consume_planner_tokens(fn: Any) -> bool:
        meta = getattr(fn, "metadata", None) or {}
        toks = int(meta.get("input_tokens", 0) or 0) + int(meta.get("output_tokens", 0) or 0)
        if toks > 0:
            return new_budget.try_consume_tokens(toks)
        return True

    if state.current_plan is None:
        # Initial search plan generation (0 replans used)
        plan = planner.create_plan_llm(
            preference,
            attempt=1,
            profile=profile,
            llm_callable=model_fn,
        )
        if production_mode() and plan.get("planner_type") != "llm":
            return {"budget": new_budget, "errors": [*errors, "Production AI planner unavailable or invalid; no tools executed."], "completion_status": "failed_model_configuration"}
        if config_fallback_reason and plan.get("planner_type") == "deterministic_fallback":
            plan["fallback_reason"] = config_fallback_reason
        if not _consume_planner_tokens(model_fn):
            errors.append("Token budget exceeded during initial planning.")
            return {
                "current_plan": plan,
                "budget": new_budget,
                "errors": errors,
                "completion_status": "partial_budget_exhausted",
            }
        return {
            "current_plan": plan,
            "iteration": 1,
            "budget": new_budget,
            "errors": errors,
            "completion_status": "planned",
        }
    else:
        # Re-planning round (Attempts 2, 3, 4)
        if not new_budget.can_replan():
            return {
                "budget": new_budget,
                "completion_status": "budget_exhausted",
            }

        evaluation = state.evaluation
        if evaluation is None:
            # Cannot replan without prior evaluation
            return {
                "budget": new_budget,
                "completion_status": "missing_evaluation",
            }

        new_plan = planner.replan_llm(
            current_plan=state.current_plan,
            evaluation=evaluation,
            preference=preference,
            profile=profile,
            llm_callable=model_fn,
        )

        if new_plan is not None:
            if config_fallback_reason and new_plan.get("planner_type") == "deterministic_fallback":
                new_plan["fallback_reason"] = config_fallback_reason
            new_budget.record_replan()  # Exactly once per successful replan
            if not _consume_planner_tokens(model_fn):
                errors.append("Token budget exceeded during replanning.")
                return {
                    "current_plan": new_plan,
                    "budget": new_budget,
                    "errors": errors,
                    "completion_status": "partial_budget_exhausted",
                }
            if production_mode() and _get_plan_field(new_plan, "planner_type") != "llm":
                return {"budget": new_budget, "errors": [*errors, "Production AI re-planner unavailable; no deterministic plan executed."], "completion_status": "failed_model_configuration"}
            attempt_num = _get_plan_field(new_plan, "attempt", state.iteration + 1)
            return {
                "current_plan": new_plan,
                "iteration": attempt_num,
                "budget": new_budget,
                "errors": errors,
                "completion_status": "replanned",
            }
        else:
            return {
                "budget": new_budget,
                "completion_status": "replan_exhausted",
            }


def act_node(state: InternIQAgentState) -> dict[str, Any]:
    """
    Executes search queries against authorized connectors.
    Safely handles unconfigured or unavailable sources.
    Performs cumulative deduplication of existing and newly fetched listings.
    Counts attempted tool calls consistently, including when fetch raises an exception.
    """
    current_plan = state.current_plan
    target_sources = _get_plan_field(current_plan, "target_sources", ["manual_csv"])
    source_status = dict(state.source_status or {})
    errors = list(state.errors or [])
    new_budget = state.budget.model_copy(deep=True)

    newly_fetched: list[Listing] = []
    tool_events = list(state.tool_events)
    checked_boards = {
        (event.get("provider"), event.get("target_identifier"))
        for event in tool_events if event.get("status") in {"ok", "empty"}
    }
    budget_exhausted = False

    def fetch_target(source_id, target_identifier):
        """Trace each attempted employer feed without storing response bodies."""
        started = time.monotonic()
        event = {"tool": "fetch_opportunities", "provider": source_id,
                 "status": "error", "count": 0, "internship_count": 0}
        try:
            from tools.fetchers.sources import validate_source_slug

            event["target_identifier"] = validate_source_slug(target_identifier)
            if fetch_opportunities is _DEFAULT_FETCH_OPPORTUNITIES:
                result = fetch_opportunities_result(
                    source_id=source_id, target_identifier=target_identifier
                )
                items = result.listings
                event["status"] = result.status
                if result.error_kind:
                    event["error_kind"] = result.error_kind.value
            else:
                result = fetch_opportunities(
                    source_id=source_id, target_identifier=target_identifier
                )
                items = result
                event["status"] = "ok" if items else "empty"
            event["count"] = len(items)
            event["internship_count"] = sum(is_internship(item) for item in items)
            return result
        except ConnectorError as exc:
            event["error_kind"] = exc.kind.value
            raise
        finally:
            event["duration_ms"] = round((time.monotonic() - started) * 1000)
            tool_events.append(event)

    # Check for manual CSV content in state or preference constraints
    csv_content = state.csv_content
    if not csv_content and state.preference and state.preference.constraints:
        csv_content = state.preference.constraints.get("csv_content")

    for source in target_sources:
        if not new_budget.can_call_tool():
            budget_exhausted = True
            source_status[source] = f"skipped: {new_budget.exhaustion_reason() or 'budget_exhausted'}"
            continue

        s_lower = str(source).lower().strip()
        try:
            if s_lower == "job_search":
                import os

                from tools.fetchers.job_search import SearchQuery, search_opportunities
                queries = _get_plan_field(current_plan, "search_queries", [])
                provider = os.getenv("JOB_SEARCH_PROVIDER", "adzuna")
                for query_index, query in enumerate(queries[:3]):
                    if provider == "himalayas" and query_index:
                        time.sleep(2.1)
                    if not new_budget.can_call_tool():
                        budget_exhausted = True
                        break
                    new_budget.record_tool_call()
                    started = time.monotonic()
                    outcome = search_opportunities(SearchQuery(query=query, provider=provider,
                        country=os.getenv("JOB_SEARCH_COUNTRY", "in"),
                        location=(state.preference.locations[0] if state.preference and state.preference.locations else "")))
                    newly_fetched.extend(outcome.listings)
                    tool_events.append({"tool": "search_opportunities", "provider": provider,
                        "query": query, "status": outcome.status, "count": len(outcome.listings),
                        "cached": outcome.cached, "duration_ms": round((time.monotonic()-started)*1000),
                        "attribution": outcome.attribution, "freshness_notice": outcome.freshness_notice})
                    source_status[source] = outcome.status + (": " + outcome.reason if outcome.reason else "")
            elif s_lower in ("manual_csv", "csv"):
                if csv_content:
                    new_budget.record_tool_call()
                    fetched = fetch_opportunities(source_id="manual_csv", csv_content=csv_content)
                    newly_fetched.extend(fetched)
                    source_status[source] = f"ok: {len(fetched)} listings"
                elif state.listings:
                    source_status[source] = f"using_imported: {len(state.listings)} existing listings; no network fetch"
                else:
                    source_status[source] = "unconfigured: no csv content supplied"

            elif s_lower == "greenhouse":
                token = state.source_config.get("greenhouse") or list(get_source_register()["greenhouse"].configured_targets)
                if not token and state.preference and state.preference.constraints:
                    token = state.preference.constraints.get("greenhouse_tokens")
                if token:
                    tokens = [token] if isinstance(token, str) else list(token)
                    tokens = [tok for tok in tokens if ("greenhouse", tok) not in checked_boards]
                    if not tokens:
                        continue
                    count_for_source = 0
                    typed_statuses: list[str] = []
                    for tok in tokens:
                        if not new_budget.can_call_tool():
                            budget_exhausted = True
                            break
                        new_budget.record_tool_call()
                        if fetch_opportunities is _DEFAULT_FETCH_OPPORTUNITIES:
                            res = fetch_target("greenhouse", tok)
                            if res.status == "error":
                                kind = res.error_kind.value if res.error_kind else "error"
                                typed_statuses.append(f"{kind}: {res.error_message}")
                                errors.append(f"Source 'greenhouse' ({tok}) [{kind}]: {res.error_message}")
                            elif res.status == "empty":
                                typed_statuses.append("empty_feed")
                            else:
                                newly_fetched.extend(res.listings)
                                count_for_source += len(res.listings)
                        else:
                            fetched = fetch_target("greenhouse", tok)
                            newly_fetched.extend(fetched)
                            count_for_source += len(fetched)
                    if budget_exhausted:
                        source_status[source] = f"partial: {count_for_source} listings (budget exhausted)"
                    elif count_for_source > 0:
                        source_status[source] = f"ok: {count_for_source} listings"
                    elif typed_statuses:
                        source_status[source] = "; ".join(typed_statuses)
                    else:
                        source_status[source] = "empty: 0 listings"
                else:
                    source_status[source] = "unconfigured: missing board token"

            elif s_lower == "lever":
                site = state.source_config.get("lever") or list(get_source_register()["lever"].configured_targets)
                if not site and state.preference and state.preference.constraints:
                    site = state.preference.constraints.get("lever_sites")
                if site:
                    sites = [site] if isinstance(site, str) else list(site)
                    sites = [site for site in sites if ("lever", site) not in checked_boards]
                    if not sites:
                        continue
                    count_for_source = 0
                    typed_statuses = []
                    for s in sites:
                        if not new_budget.can_call_tool():
                            budget_exhausted = True
                            break
                        new_budget.record_tool_call()
                        if fetch_opportunities is _DEFAULT_FETCH_OPPORTUNITIES:
                            res = fetch_target("lever", s)
                            if res.status == "error":
                                kind = res.error_kind.value if res.error_kind else "error"
                                typed_statuses.append(f"{kind}: {res.error_message}")
                                errors.append(f"Source 'lever' ({s}) [{kind}]: {res.error_message}")
                            elif res.status == "empty":
                                typed_statuses.append("empty_feed")
                            else:
                                newly_fetched.extend(res.listings)
                                count_for_source += len(res.listings)
                        else:
                            fetched = fetch_target("lever", s)
                            newly_fetched.extend(fetched)
                            count_for_source += len(fetched)
                    if budget_exhausted:
                        source_status[source] = f"partial: {count_for_source} listings (budget exhausted)"
                    elif count_for_source > 0:
                        source_status[source] = f"ok: {count_for_source} listings"
                    elif typed_statuses:
                        source_status[source] = "; ".join(typed_statuses)
                    else:
                        source_status[source] = "empty: 0 listings"
                else:
                    source_status[source] = "unconfigured: missing site identifier"

            else:
                source_status[source] = f"unsupported: source '{source}' not recognized"

        except ConnectorError as exc:
            source_status[source] = f"failed [{exc.kind.value}]: {exc.message}"
            errors.append(f"Source '{source}' [{exc.kind.value}] error: {exc.message}")
        except Exception as exc:
            source_status[source] = f"failed: {exc!s}"
            errors.append(f"Source '{source}' error: {exc!s}")

    # Cumulative deduplication: combine previous listings with newly fetched listings
    newly_fetched = [normalize_listing_requirements(item)
                     for item in newly_fetched
                     if item.source_id not in {"greenhouse", "lever"} or is_internship(item)]
    combined = list(state.listings or []) + newly_fetched
    deduped_listings = normalize_dedupe(combined)

    if budget_exhausted:
        reason = new_budget.exhaustion_reason() or "budget_exhausted"
        errors.append(f"Execution budget reached during search ({reason}); returning partial results.")

    return {
        "listings": deduped_listings,
        "tool_events": tool_events,
        "source_status": source_status,
        "budget": new_budget,
        "errors": errors,
        "completion_status": "partial_budget_exhausted" if budget_exhausted else "searched",
    }


def observe_node(state: InternIQAgentState) -> dict[str, Any]:
    """
    Evaluates retrieved listings against target candidate preferences.
    Preserves partial_budget_exhausted completion status when a budget limit tripped in act_node.
    """
    planner = SearchPlanner()
    attempt = state.iteration
    evaluation = planner.evaluate_observations(
        observations=state.listings,
        preference=state.preference,
        profile=state.profile,
        attempt=attempt,
    )
    status = (
        "partial_budget_exhausted"
        if state.completion_status == "partial_budget_exhausted"
        or state.budget.is_timed_out()
        or not state.budget.can_call_tool()
        else "observed"
    )
    return {
        "evaluation": evaluation,
        "completion_status": status,
    }


def route_after_observe(state: InternIQAgentState) -> str:
    """
    Conditional routing function evaluated after observe_node:
    - Returns 'sufficient' if listings satisfy sufficiency thresholds -> END.
    - Returns 'exhausted' if tool/timeout/replan budget is exhausted -> END.
    - Returns 'replan' if results are insufficient, replan recommended, and budget allows -> plan_node.
    """
    evaluation = state.evaluation
    if evaluation is None:
        return "exhausted"

    if state.completion_status == "partial_budget_exhausted" or state.budget.is_timed_out():
        return "exhausted"

    if evaluation.is_sufficient:
        return "sufficient"

    # Repeating a fully read employer feed cannot produce a different query
    # result. Preserve the remaining budget for eligibility and risk checks.
    if production_mode() and not get_source_register()["job_search"].permitted:
        register = get_source_register()
        configured = {(source, target) for source in ("greenhouse", "lever")
                      for target in register[source].configured_targets}
        checked = {(event.get("provider"), event.get("target_identifier"))
                   for event in state.tool_events if event.get("status") in {"ok", "empty"}}
        if configured and configured <= checked:
            return "exhausted"

    budget = state.budget
    iteration = state.iteration

    # Re-planning is permitted only if evaluation recommends it,
    # budget has rounds + tool calls + time remaining, and attempt < 4
    if evaluation.recommend_replan and budget.can_replan() and budget.can_call_tool() and iteration < 4:
        return "replan"

    return "exhausted"


def build_search_loop_graph() -> Any:
    """
    Compiles the Milestone 3 Work Item 1 StateGraph workflow:
    START -> perceive -> (valid: plan | invalid: END) -> act -> observe -> route_after_observe -> (replan -> plan | sufficient -> END | exhausted -> END)
    """
    workflow = StateGraph(InternIQAgentState)

    workflow.add_node("perceive", perceive_node)
    workflow.add_node("plan", plan_node)
    workflow.add_node("act", act_node)
    workflow.add_node("observe", observe_node)

    workflow.add_edge(START, "perceive")
    workflow.add_conditional_edges(
        "perceive",
        route_after_perceive,
        {
            "plan": "plan",
            "invalid": END,
        },
    )
    workflow.add_conditional_edges("plan", lambda s: "act" if s.completion_status in {"planned", "replanned"} else "stop", {"act": "act", "stop": END})
    workflow.add_edge("act", "observe")

    workflow.add_conditional_edges(
        "observe",
        route_after_observe,
        {
            "replan": "plan",
            "sufficient": END,
            "exhausted": END,
        },
    )

    return workflow.compile()


# =====================================================================
# Milestone 3, Work Item 2: Vetting, Ranking & Generation Nodes
# =====================================================================

def vet_node(state: InternIQAgentState) -> dict[str, Any]:
    """
    Evaluates discovered listings for deterministic eligibility and security/scam signals.
    Populates state.eligibility_map and state.risk_map keyed by listing_id.
    """
    errors = list(state.errors or [])

    if state.profile is None:
        errors.append("Validation error: Candidate profile is missing for vetting.")
        return {
            "completion_status": "failed_vetting",
            "errors": errors,
        }

    if not state.listings:
        return {
            "eligibility_map": {},
            "risk_map": {},
            "errors": errors,
            "completion_status": "vetted",
        }

    eligibility_map = dict(state.eligibility_map or {})
    risk_map = dict(state.risk_map or {})

    for listing in state.listings:
        try:
            elig_result = check_eligibility(
                listing=listing,
                profile=state.profile,
                preference=state.preference,
            )
            eligibility_map[listing.listing_id] = elig_result

            scam_result = check_scam_signals(listing=listing)
            risk_map[listing.listing_id] = scam_result.flags
        except Exception as exc:
            errors.append(f"Vetting error for listing '{listing.listing_id}': {exc!s}")

    return {
        "eligibility_map": eligibility_map,
        "risk_map": risk_map,
        "errors": errors,
        "completion_status": "vetted",
    }


def rank_node(state: InternIQAgentState) -> dict[str, Any]:
    """
    Ranks vetted listings using transparent hybrid matching (skills, semantic, preference, deadline).
    - Only listings with EligibilityVerdict.ELIGIBLE are ranked.
    - Listings with any RiskSeverity.HIGH flag are excluded.
    - Populates state.ranked_listing_ids (descending order) and state.scores_map.
    """
    errors = list(state.errors or [])

    if state.profile is None:
        errors.append("Ranking skipped: Candidate profile is missing.")
        return {
            "ranked_listing_ids": [],
            "scores_map": {},
            "errors": errors,
            "completion_status": "ranked",
        }

    if not state.listings:
        return {
            "ranked_listing_ids": [],
            "scores_map": {},
            "errors": errors,
            "completion_status": "ranked",
        }

    eligibility_map = state.eligibility_map or {}
    risk_map = state.risk_map or {}

    eligible_for_ranking: list[Listing] = []
    for listing in state.listings:
        elig = eligibility_map.get(listing.listing_id)
        if elig is None or elig.verdict != EligibilityVerdict.ELIGIBLE:
            continue

        flags = risk_map.get(listing.listing_id, [])
        if any(f.severity == RiskSeverity.HIGH for f in flags):
            continue

        eligible_for_ranking.append(listing)

    if not eligible_for_ranking:
        return {
            "ranked_listing_ids": [],
            "scores_map": {},
            "errors": errors,
            "completion_status": "ranked",
        }

    try:
        ranked_results = rank_opportunities(
            listings=eligible_for_ranking,
            profile=state.profile,
            preference=state.preference,
        )
        ranked_listing_ids = [item.listing_id for item, _ in ranked_results]
        scores_map = {item.listing_id: sb for item, sb in ranked_results}
    except Exception as exc:
        errors.append(f"Ranking error: {exc!s}")
        ranked_listing_ids = []
        scores_map = {}

    return {
        "ranked_listing_ids": ranked_listing_ids,
        "scores_map": scores_map,
        "errors": errors,
        "completion_status": "ranked",
    }


def _parse_max_drafts(preference: Preference | None) -> int:
    """
    Extracts max_drafts from preference.constraints.
    Accepts only positive integers (rejects booleans, floats, strings, zero, negatives).
    Enforces an upper bound of 10 and defaults to 3.
    """
    default_max_drafts = 3
    if not preference or not preference.constraints:
        return default_max_drafts

    val = preference.constraints.get("max_drafts")
    if val is None or isinstance(val, bool) or not isinstance(val, int) or val <= 0:
        return default_max_drafts

    return min(val, 10)


def generate_node(state: InternIQAgentState) -> dict[str, Any]:
    """
    Generates role-specific application materials (tailored resume bullets and cover letter)
    for top-ranked eligible opportunities with automated claim verification.
    Separates max_drafts (total drafts in run) from per-draft repair attempts and
    tracks wall-clock timeout and token budget consumption.
    """
    errors = list(state.errors or [])
    new_budget = state.budget.model_copy(deep=True)
    new_budget.start_timer()

    if state.profile is None:
        errors.append("Draft generation skipped: Candidate profile is missing.")
        return {
            "budget": new_budget,
            "drafts_map": {},
            "errors": errors,
            "completion_status": "generated",
        }

    if new_budget.is_timed_out() or not new_budget.can_consume_tokens(1):
        errors.append("Draft generation skipped: Execution or token budget exhausted.")
        return {
            "budget": new_budget,
            "drafts_map": dict(state.drafts_map or {}),
            "errors": errors,
            "completion_status": "partial_budget_exhausted",
        }

    if not state.ranked_listing_ids or not state.listings:
        return {
            "budget": new_budget,
            "drafts_map": {},
            "errors": errors,
            "completion_status": "generated",
        }

    global generate_application_draft
    if generate_application_draft is None:
        from tools.docgen import generate_configured_application_draft as _gen_func
        generate_application_draft = _gen_func

    max_drafts = _parse_max_drafts(state.preference)
    listings_by_id = {item.listing_id: item for item in state.listings}
    eligibility_map = state.eligibility_map or {}
    risk_map = state.risk_map or {}

    drafts_map = dict(state.drafts_map or {})
    count = 0
    budget_exhausted = False

    for lid in state.ranked_listing_ids:
        if count >= max_drafts:
            break
        if new_budget.is_timed_out() or not new_budget.can_consume_tokens(1):
            budget_exhausted = True
            errors.append(f"Execution budget reached before generating draft for '{lid}'.")
            break

        listing = listings_by_id.get(lid)
        if listing is None:
            continue

        elig = eligibility_map.get(lid)
        if elig is None or elig.verdict != EligibilityVerdict.ELIGIBLE:
            continue

        flags = risk_map.get(lid, [])
        if any(f.severity == RiskSeverity.HIGH for f in flags):
            continue

        try:
            if new_budget.max_generation_attempts == 2:
                draft = generate_application_draft(listing=listing, profile=state.profile)
            else:
                draft = generate_application_draft(
                    listing=listing,
                    profile=state.profile,
                    max_regeneration_attempts=new_budget.max_generation_attempts,
                )
            gen_meta = getattr(draft, "generation_metadata", {}) or {}
            tokens_used = int(gen_meta.get("input_tokens", 0) or 0) + int(gen_meta.get("output_tokens", 0) or 0)
            if tokens_used > 0 and not new_budget.try_consume_tokens(tokens_used):
                budget_exhausted = True
                errors.append(f"Token budget exceeded during draft generation for '{lid}'.")
                break
            drafts_map[lid] = draft
            count += 1
        except Exception as exc:
            errors.append(f"Draft generation failed for listing '{lid}': {exc!s}")

    return {
        "budget": new_budget,
        "drafts_map": drafts_map,
        "errors": errors,
        "completion_status": "partial_budget_exhausted" if budget_exhausted else "generated",
    }


def build_graph() -> Any:
    """
    Compiles the full InternIQ StateGraph workflow through Milestone 3 Work Item 2:
    START -> perceive -> (valid: plan | invalid: END)
          -> act -> observe -> (replan: plan | sufficient: vet | exhausted: vet)
          -> vet -> rank -> generate -> END
    """
    workflow = StateGraph(InternIQAgentState)

    workflow.add_node("perceive", perceive_node)
    workflow.add_node("plan", plan_node)
    workflow.add_node("act", act_node)
    workflow.add_node("observe", observe_node)
    workflow.add_node("vet", vet_node)
    workflow.add_node("rank", rank_node)
    workflow.add_node("generate", generate_node)

    workflow.add_edge(START, "perceive")
    workflow.add_conditional_edges(
        "perceive",
        route_after_perceive,
        {
            "plan": "plan",
            "invalid": END,
        },
    )
    workflow.add_conditional_edges(
        "plan",
        lambda s: "stop" if s.completion_status.startswith("failed_") else ("act" if s.completion_status in {"planned", "replanned"} else "vet"),
        {
            "act": "act",
            "vet": "vet",
            "stop": END,
        },
    )
    workflow.add_edge("act", "observe")

    workflow.add_conditional_edges(
        "observe",
        route_after_observe,
        {
            "replan": "plan",
            "sufficient": "vet",
            "exhausted": "vet",
        },
    )

    workflow.add_edge("vet", "rank")
    workflow.add_edge("rank", "generate")
    workflow.add_edge("generate", END)

    return workflow.compile()


build_pipeline_graph = build_graph
