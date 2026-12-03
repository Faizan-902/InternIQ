"""
Unit Tests for LangGraph Search-Observe-Replan Orchestration
Owner: Samriddhi Raj (Team HumanBot)
Domain: Agent Core & Interface

Covers Milestone 3 Work Item 1:
- Typed InternIQAgentState initialization and validation.
- perceive_node input validation, safe fallback, and validation routing.
- plan_node initial generation and progressive replanning (SearchPlan models & dicts).
- act_node search execution, connector safety, tool call accounting, and cumulative deduplication.
- observe_node evaluation integration.
- Conditional routing: sufficient results (no replan) vs insufficient results (replan).
- ExecutionBudget circuit breaker: exactly 3 replan rounds (4 total search attempts), Attempt 5 impossible.
- Safe handling of unconfigured or failed search sources.
"""

from unittest.mock import patch

import pytest

from agent.graph import (
    InternIQAgentState,
    _parse_max_drafts,
    act_node,
    build_graph,
    build_pipeline_graph,
    build_search_loop_graph,
    generate_node,
    observe_node,
    perceive_node,
    plan_node,
    rank_node,
    route_after_observe,
    route_after_perceive,
    vet_node,
)
from agent.limits import ExecutionBudget
from agent.planner import ObservationEvaluation, SearchPlan, SearchPlanner
from tools.schemas import (
    ApplicationDraft,
    Education,
    EligibilityResult,
    EligibilityVerdict,
    EvidenceFact,
    Listing,
    Preference,
    Profile,
    Project,
    RiskFlag,
    RiskSeverity,
    WorkMode,
)


@pytest.fixture
def sample_profile():
    return Profile(
        profile_id="prof_graph_test",
        full_name="Samriddhi Raj",
        email="samriddhi@example.edu",
        education=[
            Education(
                degree="B.Tech Computer Science & Engineering",
                institution="S-VYASA University",
                graduation_year=2026,
                cgpa=9.1,
            )
        ],
        skills=["Python", "Machine Learning", "PyTorch", "Docker"],
        projects=[],
        confirmed_facts=[],
    )


@pytest.fixture
def grounded_profile():
    return Profile(
        profile_id="prof_graph_grounded",
        full_name="Samriddhi Raj",
        email="samriddhi@example.edu",
        education=[
            Education(
                degree="B.Tech Computer Science & Engineering",
                branch="Computer Science",
                institution="S-VYASA University",
                graduation_year=2026,
                cgpa=9.1,
            )
        ],
        skills=["Python", "Machine Learning", "PyTorch", "Docker", "Git"],
        projects=[
            Project(
                title="Agentic Workflow Orchestrator",
                description="Built an autonomous multi-agent pipeline in Python with verifiable deterministic checks",
                skills_used=["Python", "Machine Learning", "Git"],
            )
        ],
        confirmed_facts=[
            EvidenceFact(
                fact_id="fact_py_01",
                fact_type="skill",
                text="Proficient in Python and machine learning pipelines",
                source_doc="resume.pdf",
                confidence=1.0,
                confirmed_by_user=True,
            ),
            EvidenceFact(
                fact_id="fact_proj_01",
                fact_type="project_achievement",
                text="Engineered an agentic workflow in Python with verifiable deterministic checks",
                source_doc="resume.pdf",
                confidence=1.0,
                confirmed_by_user=True,
            ),
        ],
    )


@pytest.fixture
def sample_preference():
    return Preference(
        profile_id="prof_graph_test",
        target_roles=["Machine Learning Intern"],
        domains=["FinTech", "Healthcare"],
        locations=["Bangalore"],
        work_modes=[WorkMode.REMOTE, WorkMode.HYBRID],
        min_stipend=30000.0,
        constraints={"flexible_stipend": True},
    )


@pytest.fixture
def sample_csv_content():
    return (
        "title,organization,description,locations,work_mode,stipend,canonical_url\n"
        "Machine Learning Intern,FinTech Corp,Build predictive models in FinTech,Bangalore,remote,35000,https://example.com/fintech\n"
        "Machine Learning Intern,HealthAI Labs,Clinical NLP and ML models in Healthcare,Bangalore,hybrid,40000,https://example.com/healthai\n"
        "Machine Learning Intern,DataCorp,Deep learning and NLP systems in FinTech,Bangalore,remote,32000,https://example.com/datacorp\n"
    )


# =====================================================================
# State Model Tests
# =====================================================================

def test_graph_state_model_defaults(sample_preference, sample_profile):
    """Verifies that InternIQAgentState initializes with proper defaults and custom fields."""
    state = InternIQAgentState(
        run_id="run_001",
        preference=sample_preference,
        profile=sample_profile,
    )
    assert state.run_id == "run_001"
    assert state.preference == sample_preference
    assert state.profile == sample_profile
    assert state.budget.max_replan_rounds == 3
    assert state.budget.current_replan_count == 0
    assert state.listings == []
    assert state.current_plan is None
    assert state.evaluation is None
    assert state.iteration == 1
    assert state.completion_status == "in_progress"


# =====================================================================
# Perceive Node & Validation Routing Tests
# =====================================================================

def test_perceive_node_valid(sample_preference, sample_profile):
    """Verifies perceive_node marks status as perceived when preference is valid."""
    state = InternIQAgentState(
        run_id="run_perceive_valid",
        preference=sample_preference,
        profile=sample_profile,
    )
    update = perceive_node(state)
    assert update["completion_status"] == "perceived"
    assert len(update["errors"]) == 0


def test_perceive_node_missing_preference(sample_profile):
    """Verifies perceive_node records an error when candidate preference is missing."""
    state = InternIQAgentState(
        run_id="run_perceive_invalid",
        preference=None,
        profile=sample_profile,
    )
    update = perceive_node(state)
    assert update["completion_status"] == "failed_validation"
    assert any("Candidate preference is missing" in err for err in update["errors"])


def test_route_after_perceive(sample_preference):
    """Verifies route_after_perceive directs valid preferences to 'plan' and missing to 'invalid'."""
    valid_state = InternIQAgentState(run_id="r_val", preference=sample_preference)
    assert route_after_perceive(valid_state) == "plan"

    invalid_state = InternIQAgentState(run_id="r_inval", preference=None)
    assert route_after_perceive(invalid_state) == "invalid"


def test_compiled_graph_missing_preference_terminates_immediately(sample_profile):
    """
    Verifies that when preference is missing, the compiled StateGraph immediately
    routes to END without executing plan or act nodes.
    """
    app = build_search_loop_graph()
    result = app.invoke({"run_id": "run_no_pref", "preference": None, "profile": sample_profile})

    assert result["completion_status"] == "failed_validation"
    assert result.get("current_plan") is None
    assert result.get("listings", []) == []
    budget = result.get("budget")
    if budget:
        assert budget.current_replan_count == 0
        assert budget.current_tool_calls == 0


# =====================================================================
# Plan Node Tests
# =====================================================================

def test_plan_node_initial_attempt_1(sample_preference, sample_profile):
    """Verifies that initial planning creates attempt 1 plan and does not increment replan count."""
    state = InternIQAgentState(
        run_id="run_plan_initial",
        preference=sample_preference,
        profile=sample_profile,
    )
    update = plan_node(state)
    assert update["completion_status"] == "planned"
    assert update["iteration"] == 1
    assert update["current_plan"]["attempt"] == 1
    assert update["current_plan"]["relaxed_mode"] is False
    # Budget was not modified
    assert state.budget.current_replan_count == 0


def test_plan_node_replan_increments_budget_once(sample_preference, sample_profile):
    """Verifies that replanning increments the budget counter exactly once per successful replan."""
    planner = SearchPlanner()
    plan_1 = planner.create_plan(sample_preference, attempt=1, profile=sample_profile)
    eval_insufficient = ObservationEvaluation(
        is_sufficient=False,
        total_observations=0,
        relevant_observations=0,
        reasons=["No search results were retrieved."],
        diagnosis="No results retrieved. Re-planning recommended.",
        recommend_replan=True,
    )

    state = InternIQAgentState(
        run_id="run_plan_replan",
        preference=sample_preference,
        profile=sample_profile,
        current_plan=plan_1,
        evaluation=eval_insufficient,
        iteration=1,
    )

    update = plan_node(state)
    assert update["completion_status"] == "replanned"
    assert update["iteration"] == 2
    assert update["current_plan"]["attempt"] == 2
    assert update["current_plan"]["relaxed_mode"] is True
    # Verify budget incremented exactly once in update
    assert update["budget"].current_replan_count == 1
    # Verify input state was not mutated in place
    assert state.budget.current_replan_count == 0


def test_plan_node_with_search_plan_model_instance(sample_preference, sample_profile):
    """
    Verifies plan_node correctly handles SearchPlan model instances (not just dicts),
    extracting the attempt number and producing a valid replan.
    """
    plan_model = SearchPlan(
        plan_id="plan_model_test",
        attempt=1,
        target_sources=["manual_csv"],
        query_keywords=["ml", "python"],
        search_queries=["Machine Learning Intern"],
        filters={"locations": ["Bangalore"], "work_modes": ["remote"], "min_stipend": 30000.0},
        relaxed_mode=False,
        relaxation_notes=[],
    )
    eval_insufficient = ObservationEvaluation(
        is_sufficient=False,
        total_observations=0,
        relevant_observations=0,
        reasons=["No search results."],
        diagnosis="Re-planning recommended.",
        recommend_replan=True,
    )

    state = InternIQAgentState(
        run_id="run_plan_instance",
        preference=sample_preference,
        profile=sample_profile,
        current_plan=plan_model,
        evaluation=eval_insufficient,
        iteration=1,
    )

    update = plan_node(state)
    assert update["completion_status"] == "replanned"
    assert update["iteration"] == 2
    assert update["budget"].current_replan_count == 1


def test_plan_node_budget_exhausted_blocks_replan(sample_preference, sample_profile):
    """Verifies that plan_node does not generate a replan when budget is already exhausted."""
    planner = SearchPlanner()
    plan_4 = planner.create_plan(sample_preference, attempt=4, profile=sample_profile)
    eval_insufficient = ObservationEvaluation(
        is_sufficient=False,
        total_observations=0,
        relevant_observations=0,
        reasons=["No search results."],
        diagnosis="No results.",
        recommend_replan=False,
    )

    budget = ExecutionBudget()
    budget.current_replan_count = 3  # Maximum 3 replans already used

    state = InternIQAgentState(
        run_id="run_plan_capped",
        preference=sample_preference,
        profile=sample_profile,
        budget=budget,
        current_plan=plan_4,
        evaluation=eval_insufficient,
        iteration=4,
    )

    update = plan_node(state)
    assert update["completion_status"] == "budget_exhausted"
    assert "current_plan" not in update


# =====================================================================
# Act Node Tests (Search Execution & Deduplication)
# =====================================================================

def test_act_node_with_manual_csv(sample_preference, sample_profile, sample_csv_content):
    """Verifies act_node parses manual CSV content and records tool execution."""
    planner = SearchPlanner()
    plan_1 = planner.create_plan(sample_preference, attempt=1, profile=sample_profile)

    state = InternIQAgentState(
        run_id="run_act_csv",
        preference=sample_preference,
        profile=sample_profile,
        current_plan=plan_1,
        csv_content=sample_csv_content,
    )

    update = act_node(state)
    assert update["completion_status"] == "searched"
    assert len(update["listings"]) == 3
    assert "manual_csv" in update["source_status"]
    assert "ok: 3 listings" in update["source_status"]["manual_csv"]
    # Tool call counter incremented
    assert update["budget"].current_tool_calls == 1


def test_act_node_with_search_plan_model_instance(sample_preference, sample_profile, sample_csv_content):
    """
    Verifies act_node correctly reads target_sources from a SearchPlan model instance,
    without raising an AttributeError.
    """
    plan_model = SearchPlan(
        plan_id="plan_model_act",
        attempt=1,
        target_sources=["manual_csv"],
        query_keywords=["ml"],
        search_queries=["Machine Learning Intern"],
        filters={},
        relaxed_mode=False,
        relaxation_notes=[],
    )

    state = InternIQAgentState(
        run_id="run_act_instance",
        preference=sample_preference,
        profile=sample_profile,
        current_plan=plan_model,
        csv_content=sample_csv_content,
    )

    update = act_node(state)
    assert update["completion_status"] == "searched"
    assert len(update["listings"]) == 3
    assert "ok: 3 listings" in update["source_status"]["manual_csv"]


def test_act_node_unconfigured_source_safety(sample_preference, sample_profile):
    """Verifies act_node safely flags unconfigured sources without crashing or incrementing tool budget."""
    plan_dict = {
        "target_sources": ["manual_csv", "greenhouse", "lever"],
        "search_queries": ["Machine Learning Intern"],
    }
    state = InternIQAgentState(
        run_id="run_act_unconfigured",
        preference=sample_preference,
        profile=sample_profile,
        current_plan=plan_dict,
        csv_content=None,
        source_config={},  # Missing greenhouse board token and lever site
    )

    update = act_node(state)
    assert update["completion_status"] == "searched"
    assert update["source_status"]["manual_csv"] == "unconfigured: no csv content supplied"
    assert update["source_status"]["greenhouse"] == "unconfigured: missing board token"
    assert update["source_status"]["lever"] == "unconfigured: missing site identifier"
    assert len(update["listings"]) == 0
    # No tool calls were executed for unconfigured sources
    assert update["budget"].current_tool_calls == 0


def test_act_node_cumulative_deduplication(sample_preference, sample_profile, sample_csv_content):
    """Verifies that act_node deduplicates combined previous and newly fetched listings."""
    planner = SearchPlanner()
    plan_1 = planner.create_plan(sample_preference, attempt=1, profile=sample_profile)

    # Initial state already has 3 listings from CSV
    state_1 = InternIQAgentState(
        run_id="run_act_dedupe",
        preference=sample_preference,
        profile=sample_profile,
        current_plan=plan_1,
        csv_content=sample_csv_content,
    )
    update_1 = act_node(state_1)
    assert len(update_1["listings"]) == 3

    # Subsequent round receives the exact same CSV content again
    state_2 = InternIQAgentState(
        run_id="run_act_dedupe",
        preference=sample_preference,
        profile=sample_profile,
        current_plan=plan_1,
        listings=update_1["listings"],
        csv_content=sample_csv_content,
    )
    update_2 = act_node(state_2)
    # Total count must remain 3 due to cumulative deduplication
    assert len(update_2["listings"]) == 3


def test_act_node_source_failure_handled_gracefully(sample_preference, sample_profile):
    """
    Verifies that when a configured fetcher call raises an exception, the tool call is counted,
    the failure is recorded in source_status, and execution does not crash.
    """
    plan_dict = {
        "target_sources": ["greenhouse"],
        "search_queries": ["Machine Learning Intern"],
    }
    state = InternIQAgentState(
        run_id="run_act_failure",
        preference=sample_preference,
        profile=sample_profile,
        current_plan=plan_dict,
        source_config={"greenhouse": "token_that_fails"},
    )

    with patch("agent.graph.fetch_opportunities", side_effect=RuntimeError("Connection timeout")):
        update = act_node(state)

    assert update["completion_status"] == "searched"
    assert "failed: Connection timeout" in update["source_status"]["greenhouse"]
    assert any("Connection timeout" in err for err in update["errors"])
    # Tool call accounting: attempted fetch is counted even when it raises an exception
    assert update["budget"].current_tool_calls == 1


# =====================================================================
# Observe Node Tests
# =====================================================================

def test_observe_node_evaluates_observations(sample_preference, sample_profile, sample_csv_content):
    """Verifies observe_node attaches structured ObservationEvaluation to state."""
    from tools.fetchers import import_csv
    listings = import_csv(sample_csv_content)

    state = InternIQAgentState(
        run_id="run_observe",
        preference=sample_preference,
        profile=sample_profile,
        listings=listings,
        iteration=1,
    )

    update = observe_node(state)
    assert update["completion_status"] == "observed"
    assert update["evaluation"] is not None
    assert update["evaluation"].total_observations == 3
    assert update["evaluation"].is_sufficient is True


# =====================================================================
# Conditional Routing Tests
# =====================================================================

def test_route_after_observe_sufficient():
    """Verifies route_after_observe routes to 'sufficient' when results satisfy criteria."""
    eval_sufficient = ObservationEvaluation(
        is_sufficient=True,
        total_observations=5,
        relevant_observations=4,
        reasons=[],
        diagnosis="Observations are sufficient.",
        recommend_replan=False,
    )
    state = InternIQAgentState(
        run_id="r1",
        evaluation=eval_sufficient,
        iteration=1,
    )
    assert route_after_observe(state) == "sufficient"


def test_route_after_observe_replan():
    """Verifies route_after_observe routes to 'replan' when results are insufficient and budget permits."""
    eval_insufficient = ObservationEvaluation(
        is_sufficient=False,
        total_observations=0,
        relevant_observations=0,
        reasons=["No search results."],
        diagnosis="Re-planning recommended.",
        recommend_replan=True,
    )
    state = InternIQAgentState(
        run_id="r2",
        evaluation=eval_insufficient,
        iteration=1,
    )
    assert route_after_observe(state) == "replan"


def test_route_after_observe_budget_exhausted():
    """Verifies route_after_observe routes to 'exhausted' after attempt 4 or when budget is capped."""
    eval_insufficient = ObservationEvaluation(
        is_sufficient=False,
        total_observations=0,
        relevant_observations=0,
        reasons=["No search results."],
        diagnosis="Budget limit reached.",
        recommend_replan=False,
    )
    # Attempt 4 reached
    state = InternIQAgentState(
        run_id="r3",
        evaluation=eval_insufficient,
        iteration=4,
    )
    assert route_after_observe(state) == "exhausted"


# =====================================================================
# Compiled StateGraph Workflow Tests
# =====================================================================

def test_compiled_graph_sufficient_results_no_replan(sample_preference, sample_profile, sample_csv_content):
    """
    Verifies that a compiled StateGraph run with sufficient matching listings
    terminates at END after attempt 1 with zero replanning rounds used.
    """
    app = build_search_loop_graph()

    initial_input = {
        "run_id": "run_e2e_sufficient",
        "preference": sample_preference,
        "profile": sample_profile,
        "csv_content": sample_csv_content,
    }

    result = app.invoke(initial_input)

    assert result["completion_status"] == "observed"
    assert result["iteration"] == 1
    assert result["budget"].current_replan_count == 0  # 0 replans used
    assert result["evaluation"].is_sufficient is True
    assert len(result["listings"]) == 3


def test_compiled_graph_insufficient_results_exact_three_replans_cap(sample_preference, sample_profile):
    """
    Verifies that a compiled StateGraph run with empty search results
    cycles through exactly 3 replanning rounds (4 total search attempts):
    Attempt 1 (initial) -> Attempt 2 (replan 1) -> Attempt 3 (replan 2) -> Attempt 4 (replan 3) -> END.
    """
    app = build_search_loop_graph()

    # Empty CSV content guarantees zero results on every attempt
    initial_input = {
        "run_id": "run_e2e_insufficient",
        "preference": sample_preference,
        "profile": sample_profile,
        "csv_content": "title,organization,description,locations,work_mode,stipend,canonical_url\n",
    }

    result = app.invoke(initial_input)

    # Must complete after exactly 4 attempts (1 initial + 3 replanning rounds)
    assert result["iteration"] == 4
    assert result["budget"].current_replan_count == 3
    assert result["budget"].can_replan() is False
    assert result["evaluation"].recommend_replan is False
    assert result["current_plan"]["attempt"] == 4
    assert len(result["current_plan"]["relaxation_notes"]) >= 3


def test_compiled_graph_attempt_5_impossible(sample_preference, sample_profile):
    """
    Verifies that Attempt 5 can never be scheduled by the compiled graph:
    Once attempt 4 finishes, route_after_observe strictly directs to END.
    """
    eval_insufficient_4 = ObservationEvaluation(
        is_sufficient=False,
        total_observations=0,
        relevant_observations=0,
        reasons=["Zero results."],
        diagnosis="Cap reached.",
        recommend_replan=False,
    )
    budget_capped = ExecutionBudget(current_replan_count=3)

    state = InternIQAgentState(
        run_id="run_att5_check",
        preference=sample_preference,
        profile=sample_profile,
        budget=budget_capped,
        evaluation=eval_insufficient_4,
        iteration=4,
    )

    next_route = route_after_observe(state)
    assert next_route == "exhausted"  # Directs to END, Attempt 5 is blocked


def test_empty_preferences_stop_when_planner_cannot_relax(sample_profile):
    result = build_search_loop_graph().invoke({
        "run_id": "empty-preferences",
        "profile": sample_profile,
        "preference": Preference(profile_id=sample_profile.profile_id, work_modes=[]),
    }, {"recursion_limit": 30})
    assert result["completion_status"] in {"replan_exhausted", "observed", "budget_exhausted"}
    assert result["iteration"] <= 4



# =====================================================================
# Milestone 3, Work Item 2: Vetting Node Tests
# =====================================================================

def test_vet_node_evaluates_listings_populates_maps(grounded_profile, sample_preference):
    """
    Verifies that vet_node evaluates each listing against deterministic eligibility
    and scam heuristics, populating eligibility_map and risk_map keyed by listing_id.
    """
    l_clean = Listing(
        listing_id="list_vet_clean",
        source_id="greenhouse",
        source_record_id="gh_1",
        canonical_url="https://boards.greenhouse.io/stripe/jobs/1",
        title="Machine Learning Intern",
        organization="Stripe",
        description="Machine learning and distributed systems in Python.",
        locations=["Bangalore"],
        work_mode=WorkMode.HYBRID,
        deadline="2026-12-31",
        min_gpa=8.0,
        eligible_branches=["Computer Science"],
        eligible_years=[2026],
        required_skills=["Python", "Machine Learning"],
    )
    l_expired = Listing(
        listing_id="list_vet_expired",
        source_id="lever",
        source_record_id="lev_2",
        canonical_url="https://jobs.lever.co/corp/2",
        title="ML Intern",
        organization="ExpiredCorp",
        description="Old role.",
        locations=["Bangalore"],
        work_mode=WorkMode.HYBRID,
        deadline="2020-01-01",  # Expired
    )
    l_scam = Listing(
        listing_id="list_vet_scam",
        source_id="manual_csv",
        source_record_id="csv_3",
        canonical_url="https://example.com/apply",
        title="ML Trainee",
        organization="ScamCorp",
        description="Students must pay Rs 3000 registration fee for orientation kit.",
        locations=["Bangalore"],
        work_mode=WorkMode.REMOTE,
        deadline="2026-12-31",
        eligible_years=[2026],
    )

    state = InternIQAgentState(
        run_id="run_vet_test",
        preference=sample_preference,
        profile=grounded_profile,
        listings=[l_clean, l_expired, l_scam],
    )

    update = vet_node(state)

    assert update["completion_status"] == "vetted"
    assert "list_vet_clean" in update["eligibility_map"]
    assert update["eligibility_map"]["list_vet_clean"].verdict == EligibilityVerdict.ELIGIBLE
    assert len(update["risk_map"]["list_vet_clean"]) == 0

    assert "list_vet_expired" in update["eligibility_map"]
    assert update["eligibility_map"]["list_vet_expired"].verdict == EligibilityVerdict.INELIGIBLE
    assert any("expired" in d.lower() for d in update["eligibility_map"]["list_vet_expired"].disqualifiers)

    assert "list_vet_scam" in update["eligibility_map"]
    assert any(f.severity == RiskSeverity.HIGH for f in update["risk_map"]["list_vet_scam"])


def test_vet_node_handles_empty_listings_without_calls(grounded_profile, sample_preference):
    """Verifies that empty listings collection safely returns empty maps without calls."""
    state = InternIQAgentState(
        run_id="run_vet_empty",
        preference=sample_preference,
        profile=grounded_profile,
        listings=[],
    )

    update = vet_node(state)
    assert update["completion_status"] == "vetted"
    assert update["eligibility_map"] == {}
    assert update["risk_map"] == {}


def test_vet_node_missing_profile_safe(sample_preference):
    """Verifies that missing profile sets failed_vetting and records an error without crashing."""
    state = InternIQAgentState(
        run_id="run_vet_no_profile",
        preference=sample_preference,
        profile=None,
        listings=[
            Listing(
                listing_id="l1",
                source_id="gh",
                source_record_id="1",
                canonical_url="https://example.com/1",
                title="ML Intern",
                organization="Corp",
                description="ML role",
            )
        ],
    )

    update = vet_node(state)
    assert update["completion_status"] == "failed_vetting"
    assert any("Candidate profile is missing" in err for err in update["errors"])


def test_vet_node_per_listing_error_isolation(grounded_profile, sample_preference):
    """
    Verifies that if one listing raises an unexpected exception during vetting,
    the error is captured in errors and remaining listings are still vetted.
    """
    l_ok = Listing(
        listing_id="l_ok",
        source_id="gh",
        source_record_id="1",
        canonical_url="https://example.com/1",
        title="ML Intern",
        organization="Corp",
        description="Role description",
        deadline="2026-12-31",
        eligible_years=[2026],
    )
    l_crash = Listing(
        listing_id="l_crash",
        source_id="gh",
        source_record_id="2",
        canonical_url="https://example.com/2",
        title="Crash Intern",
        organization="CrashCorp",
        description="Will crash vetting",
    )

    state = InternIQAgentState(
        run_id="run_vet_iso",
        preference=sample_preference,
        profile=grounded_profile,
        listings=[l_ok, l_crash],
    )

    with patch("agent.graph.check_eligibility") as mock_check:
        def side_effect(listing, profile, preference=None):
            if listing.listing_id == "l_crash":
                raise RuntimeError("Corrupted listing metadata")
            return EligibilityResult(verdict=EligibilityVerdict.ELIGIBLE)

        mock_check.side_effect = side_effect
        update = vet_node(state)

    assert update["completion_status"] == "vetted"
    assert "l_ok" in update["eligibility_map"]
    assert any("Corrupted listing metadata" in err for err in update["errors"])


# =====================================================================
# Milestone 3, Work Item 2: Ranking Node Tests
# =====================================================================

def test_rank_node_filters_eligible_and_non_high_risk(grounded_profile, sample_preference):
    """
    Verifies that rank_node:
    - Ranks strictly ELIGIBLE listings.
    - Excludes INELIGIBLE and UNKNOWN listings.
    - Excludes HIGH severity risk listings.
    - Permits MEDIUM, LOW, and clean listings into ranking.
    """
    l_clean = Listing(
        listing_id="l_clean",
        source_id="gh",
        source_record_id="1",
        canonical_url="https://example.com/clean",
        title="Machine Learning Intern",
        organization="CleanCorp",
        description="NLP and ML in Python.",
        required_skills=["Python", "Machine Learning"],
    )
    l_med_risk = Listing(
        listing_id="l_med_risk",
        source_id="gh",
        source_record_id="2",
        canonical_url="https://example.com/med",
        title="Machine Learning Intern",
        organization="MedCorp",
        description="Hiring via recruiter email hr_recruiting@gmail.com immediately.",
        required_skills=["Python"],
    )
    l_ineligible = Listing(
        listing_id="l_ineligible",
        source_id="gh",
        source_record_id="3",
        canonical_url="https://example.com/inelig",
        title="Civil Intern",
        organization="CivilCorp",
        description="Civil engineering role.",
    )
    l_unknown = Listing(
        listing_id="l_unknown",
        source_id="gh",
        source_record_id="4",
        canonical_url="https://example.com/unk",
        title="Unknown Intern",
        organization="UnkCorp",
        description="Unknown role.",
    )
    l_high_risk = Listing(
        listing_id="l_high_risk",
        source_id="gh",
        source_record_id="5",
        canonical_url="https://example.com/high",
        title="Scam Intern",
        organization="HighScam",
        description="Pay registration fee.",
    )

    elig_map = {
        "l_clean": EligibilityResult(verdict=EligibilityVerdict.ELIGIBLE),
        "l_med_risk": EligibilityResult(verdict=EligibilityVerdict.ELIGIBLE),
        "l_ineligible": EligibilityResult(verdict=EligibilityVerdict.INELIGIBLE),
        "l_unknown": EligibilityResult(verdict=EligibilityVerdict.UNKNOWN),
        "l_high_risk": EligibilityResult(verdict=EligibilityVerdict.ELIGIBLE),
    }

    risk_map = {
        "l_clean": [],
        "l_med_risk": [
            RiskFlag(
                code="UNVERIFIED_EMAIL_DOMAIN",
                severity=RiskSeverity.MEDIUM,
                explanation="Uses free email provider",
                evidence_snippet="@gmail.com",
            )
        ],
        "l_ineligible": [],
        "l_unknown": [],
        "l_high_risk": [
            RiskFlag(
                code="FEE_REQUEST",
                severity=RiskSeverity.HIGH,
                explanation="Requires registration fee",
                evidence_snippet="registration fee",
            )
        ],
    }

    state = InternIQAgentState(
        run_id="run_rank_filter",
        preference=sample_preference,
        profile=grounded_profile,
        listings=[l_clean, l_med_risk, l_ineligible, l_unknown, l_high_risk],
        eligibility_map=elig_map,
        risk_map=risk_map,
    )

    update = rank_node(state)

    assert update["completion_status"] == "ranked"
    ranked_ids = update["ranked_listing_ids"]
    assert "l_clean" in ranked_ids
    assert "l_med_risk" in ranked_ids  # MEDIUM risk is allowed in ranking
    assert "l_ineligible" not in ranked_ids  # INELIGIBLE excluded
    assert "l_unknown" not in ranked_ids  # UNKNOWN excluded from automated ranking
    assert "l_high_risk" not in ranked_ids  # HIGH risk excluded
    assert len(ranked_ids) == 2
    assert "l_clean" in update["scores_map"]
    assert "l_med_risk" in update["scores_map"]


def test_rank_node_sorts_descending_and_populates_scores_map(grounded_profile, sample_preference):
    """Verifies that rank_node orders ranked_listing_ids descending by composite score."""
    l_high_fit = Listing(
        listing_id="l_high_fit",
        source_id="gh",
        source_record_id="1",
        canonical_url="https://example.com/high_fit",
        title="Machine Learning Intern",
        organization="Nova Labs",
        description="Machine Learning, Python, and PyTorch in FinTech.",
        required_skills=["Python", "Machine Learning", "PyTorch"],
    )
    l_lower_fit = Listing(
        listing_id="l_lower_fit",
        source_id="gh",
        source_record_id="2",
        canonical_url="https://example.com/lower_fit",
        title="General Intern",
        organization="Old Corp",
        description="General exploratory role in Sales.",
        required_skills=["Salesforce", "Cold Calling"],
    )

    elig_map = {
        "l_high_fit": EligibilityResult(verdict=EligibilityVerdict.ELIGIBLE),
        "l_lower_fit": EligibilityResult(verdict=EligibilityVerdict.ELIGIBLE),
    }

    state = InternIQAgentState(
        run_id="run_rank_sort",
        preference=sample_preference,
        profile=grounded_profile,
        listings=[l_lower_fit, l_high_fit],
        eligibility_map=elig_map,
        risk_map={},
    )

    update = rank_node(state)
    assert update["ranked_listing_ids"][0] == "l_high_fit"
    assert update["ranked_listing_ids"][1] == "l_lower_fit"
    score_high = update["scores_map"]["l_high_fit"].total_score or 0.0
    score_low = update["scores_map"]["l_lower_fit"].total_score or 0.0
    assert score_high >= score_low


def test_rank_node_empty_or_no_eligible_listings_safe(grounded_profile, sample_preference):
    """Verifies that rank_node returns empty lists safely when no eligible listings exist."""
    state = InternIQAgentState(
        run_id="run_rank_empty",
        preference=sample_preference,
        profile=grounded_profile,
        listings=[],
    )
    update = rank_node(state)
    assert update["ranked_listing_ids"] == []
    assert update["scores_map"] == {}
    assert update["completion_status"] == "ranked"


def test_rank_node_missing_profile_safe(sample_preference):
    """Verifies that rank_node skips ranking and records error if profile is missing."""
    state = InternIQAgentState(
        run_id="run_rank_no_profile",
        preference=sample_preference,
        profile=None,
        listings=[],
    )
    update = rank_node(state)
    assert update["ranked_listing_ids"] == []
    assert update["scores_map"] == {}
    assert any("Candidate profile is missing" in err for err in update["errors"])


# =====================================================================
# Milestone 3, Work Item 2: Draft Generation & Limits Tests
# =====================================================================

def test_parse_max_drafts_bounds_and_type_validation():
    """
    Verifies that _parse_max_drafts accepts only positive ints up to 10,
    rejecting booleans, floats, strings, zero, and negative values.
    """
    # None preference -> default 3
    assert _parse_max_drafts(None) == 3

    # Empty constraints -> default 3
    p_empty = Preference(profile_id="p1", constraints={})
    assert _parse_max_drafts(p_empty) == 3

    # Booleans rejected (in Python isinstance(True, int) is True, so must be handled explicitly)
    p_bool_true = Preference(profile_id="p1", constraints={"max_drafts": True})
    assert _parse_max_drafts(p_bool_true) == 3

    p_bool_false = Preference(profile_id="p1", constraints={"max_drafts": False})
    assert _parse_max_drafts(p_bool_false) == 3

    # Floats rejected -> default 3
    p_float = Preference(profile_id="p1", constraints={"max_drafts": 4.5})
    assert _parse_max_drafts(p_float) == 3

    # Strings rejected -> default 3
    p_str = Preference(profile_id="p1", constraints={"max_drafts": "5"})
    assert _parse_max_drafts(p_str) == 3

    # Zero and negative rejected -> default 3
    p_zero = Preference(profile_id="p1", constraints={"max_drafts": 0})
    assert _parse_max_drafts(p_zero) == 3

    p_neg = Preference(profile_id="p1", constraints={"max_drafts": -4})
    assert _parse_max_drafts(p_neg) == 3

    # Valid positive integers
    p_valid_5 = Preference(profile_id="p1", constraints={"max_drafts": 5})
    assert _parse_max_drafts(p_valid_5) == 5

    p_valid_1 = Preference(profile_id="p1", constraints={"max_drafts": 1})
    assert _parse_max_drafts(p_valid_1) == 1

    p_valid_10 = Preference(profile_id="p1", constraints={"max_drafts": 10})
    assert _parse_max_drafts(p_valid_10) == 10

    # Values exceeding 10 clamped to 10
    p_over_10 = Preference(profile_id="p1", constraints={"max_drafts": 25})
    assert _parse_max_drafts(p_over_10) == 10


def test_generate_node_default_max_drafts_cap(grounded_profile):
    """Verifies that generate_node defaults to at most 3 drafts when more ranked roles exist."""
    listings = [
        Listing(
            listing_id=f"opp_{i}",
            source_id="gh",
            source_record_id=str(i),
            canonical_url=f"https://example.com/{i}",
            title="ML Intern",
            organization=f"Org {i}",
            description="ML role",
        )
        for i in range(1, 6)
    ]
    elig_map = {f"opp_{i}": EligibilityResult(verdict=EligibilityVerdict.ELIGIBLE) for i in range(1, 6)}
    ranked_ids = [f"opp_{i}" for i in range(1, 6)]

    pref = Preference(profile_id="p1", constraints={})  # Default max_drafts = 3
    state = InternIQAgentState(
        run_id="run_gen_default",
        preference=pref,
        profile=grounded_profile,
        listings=listings,
        eligibility_map=elig_map,
        risk_map={},
        ranked_listing_ids=ranked_ids,
    )

    update = generate_node(state)
    assert update["completion_status"] == "generated"
    assert len(update["drafts_map"]) == 3
    assert set(update["drafts_map"].keys()) == {"opp_1", "opp_2", "opp_3"}


def test_generate_node_custom_max_drafts_constraint(grounded_profile):
    """Verifies that generate_node respects valid custom max_drafts constraint."""
    listings = [
        Listing(
            listing_id=f"opp_c_{i}",
            source_id="gh",
            source_record_id=str(i),
            canonical_url=f"https://example.com/{i}",
            title="ML Intern",
            organization=f"Org {i}",
            description="ML role",
        )
        for i in range(1, 5)
    ]
    elig_map = {f"opp_c_{i}": EligibilityResult(verdict=EligibilityVerdict.ELIGIBLE) for i in range(1, 5)}
    ranked_ids = [f"opp_c_{i}" for i in range(1, 5)]

    pref = Preference(profile_id="p1", constraints={"max_drafts": 2})
    state = InternIQAgentState(
        run_id="run_gen_custom",
        preference=pref,
        profile=grounded_profile,
        listings=listings,
        eligibility_map=elig_map,
        risk_map={},
        ranked_listing_ids=ranked_ids,
    )

    update = generate_node(state)
    assert len(update["drafts_map"]) == 2
    assert set(update["drafts_map"].keys()) == {"opp_c_1", "opp_c_2"}


def test_generate_node_produces_fully_grounded_drafts(grounded_profile):
    """Verifies that generated drafts are grounded and populated with atomic claims."""
    listing = Listing(
        listing_id="opp_grounded_01",
        source_id="gh",
        source_record_id="1",
        canonical_url="https://example.com/grounded",
        title="Machine Learning Intern",
        organization="Nova AI Labs",
        description="Develop ML pipelines in Python.",
        required_skills=["Python", "Machine Learning"],
    )
    state = InternIQAgentState(
        run_id="run_gen_grounded",
        preference=Preference(profile_id="p1"),
        profile=grounded_profile,
        listings=[listing],
        eligibility_map={"opp_grounded_01": EligibilityResult(verdict=EligibilityVerdict.ELIGIBLE)},
        risk_map={},
        ranked_listing_ids=["opp_grounded_01"],
    )

    update = generate_node(state)
    draft = update["drafts_map"]["opp_grounded_01"]
    assert draft.is_fully_grounded is True
    assert draft.unsupported_claim_count == 0
    assert draft.opportunity_id == "opp_grounded_01"
    assert "Nova AI Labs" in draft.cover_letter
    assert len(draft.tailored_resume_bullets) > 0


def test_generate_node_error_isolation(grounded_profile):
    """
    Verifies that if draft generation for one listing raises an exception,
    the error is captured in errors and remaining drafts are generated cleanly.
    """
    l1 = Listing(
        listing_id="opp_err_1",
        source_id="gh",
        source_record_id="1",
        canonical_url="https://example.com/1",
        title="ML Intern",
        organization="Corp 1",
        description="Role 1",
    )
    l2 = Listing(
        listing_id="opp_ok_2",
        source_id="gh",
        source_record_id="2",
        canonical_url="https://example.com/2",
        title="ML Intern",
        organization="Corp 2",
        description="Role 2",
    )

    state = InternIQAgentState(
        run_id="run_gen_iso",
        preference=Preference(profile_id="p1"),
        profile=grounded_profile,
        listings=[l1, l2],
        eligibility_map={
            "opp_err_1": EligibilityResult(verdict=EligibilityVerdict.ELIGIBLE),
            "opp_ok_2": EligibilityResult(verdict=EligibilityVerdict.ELIGIBLE),
        },
        risk_map={},
        ranked_listing_ids=["opp_err_1", "opp_ok_2"],
    )

    with patch("agent.graph.generate_application_draft") as mock_gen:
        def side_effect(listing, profile):
            if listing.listing_id == "opp_err_1":
                raise RuntimeError("LLM synthesis timeout")
            return ApplicationDraft(
                draft_id="d2",
                opportunity_id="opp_ok_2",
                profile_id="p1",
                tailored_resume_bullets=["Worked on ML"],
                cover_letter="Cover letter text",
                is_fully_grounded=True,
            )

        mock_gen.side_effect = side_effect
        update = generate_node(state)

    assert update["completion_status"] == "generated"
    assert "opp_ok_2" in update["drafts_map"]
    assert "opp_err_1" not in update["drafts_map"]
    assert any("LLM synthesis timeout" in err for err in update["errors"])


def test_generate_node_empty_ranked_safe(grounded_profile):
    """Verifies that generate_node safely returns empty map when no roles are ranked."""
    state = InternIQAgentState(
        run_id="run_gen_empty",
        profile=grounded_profile,
        ranked_listing_ids=[],
    )
    update = generate_node(state)
    assert update["drafts_map"] == {}
    assert update["completion_status"] == "generated"


def test_generate_node_missing_profile_safe():
    """Verifies that generate_node skips generation and records error if profile is missing."""
    state = InternIQAgentState(
        run_id="run_gen_no_profile",
        profile=None,
        ranked_listing_ids=["opp_1"],
    )
    update = generate_node(state)
    assert update["drafts_map"] == {}
    assert any("Candidate profile is missing" in err for err in update["errors"])


def test_generate_node_skips_listing_with_missing_eligibility_record(grounded_profile):
    """
    Verifies that a ranked listing with no corresponding entry in eligibility_map
    is strictly rejected (fail-closed) and never reaches generate_application_draft.
    """
    l_no_elig = Listing(
        listing_id="opp_no_elig",
        source_id="gh",
        source_record_id="1",
        canonical_url="https://example.com/no_elig",
        title="ML Intern",
        organization="Corp",
        description="Role description",
    )
    l_valid = Listing(
        listing_id="opp_valid",
        source_id="gh",
        source_record_id="2",
        canonical_url="https://example.com/valid",
        title="ML Intern",
        organization="Corp Valid",
        description="Role description",
    )

    state = InternIQAgentState(
        run_id="run_gen_missing_elig",
        preference=Preference(profile_id="p1"),
        profile=grounded_profile,
        listings=[l_no_elig, l_valid],
        eligibility_map={
            # "opp_no_elig" is intentionally missing from eligibility_map
            "opp_valid": EligibilityResult(verdict=EligibilityVerdict.ELIGIBLE),
        },
        risk_map={},
        ranked_listing_ids=["opp_no_elig", "opp_valid"],
    )

    with patch("agent.graph.generate_application_draft") as mock_gen:
        mock_gen.return_value = ApplicationDraft(
            draft_id="d_valid",
            opportunity_id="opp_valid",
            profile_id="p1",
            tailored_resume_bullets=["Valid bullet"],
            cover_letter="Valid letter",
            is_fully_grounded=True,
        )

        update = generate_node(state)

    # Confirms generate_application_draft was called only for opp_valid, never for opp_no_elig
    assert mock_gen.call_count == 1
    call_listing = mock_gen.call_args[1]["listing"] if "listing" in mock_gen.call_args[1] else mock_gen.call_args[0][0]
    assert call_listing.listing_id == "opp_valid"

    assert "opp_valid" in update["drafts_map"]
    assert "opp_no_elig" not in update["drafts_map"]
    assert len(update["drafts_map"]) == 1


# =====================================================================
# Milestone 3, Work Item 2: Unified StateGraph Workflow Tests
# =====================================================================

def test_compiled_unified_graph_sufficient_search_continues_to_generation(
    grounded_profile,
    sample_preference,
    sample_csv_content,
):
    """
    Verifies that the unified StateGraph (build_graph):
    START -> perceive -> plan -> act -> observe -> (sufficient: vet) -> rank -> generate -> END
    runs through the complete vetting, ranking, and draft generation pipeline.
    """
    app = build_graph()

    csv_with_deadline = (
        "title,organization,description,locations,work_mode,stipend,deadline,required_skills,canonical_url\n"
        "Machine Learning Intern,FinTech Corp,Build predictive models in FinTech,Bangalore,remote,35000,2026-12-31,Python;Machine Learning,https://example.com/fintech\n"
        "Machine Learning Intern,HealthAI Labs,Clinical NLP and ML models in Healthcare,Bangalore,hybrid,40000,2026-12-31,Python;Machine Learning,https://example.com/healthai\n"
        "Machine Learning Intern,DataCorp,Deep learning and NLP systems in FinTech,Bangalore,remote,32000,2026-12-31,Python;Machine Learning,https://example.com/datacorp\n"
    )

    initial_input = {
        "run_id": "run_unified_sufficient",
        "preference": sample_preference,
        "profile": grounded_profile,
        "csv_content": csv_with_deadline,
    }

    result = app.invoke(initial_input)

    assert result["completion_status"] == "generated"
    assert len(result["listings"]) == 3
    assert len(result["eligibility_map"]) == 3
    assert len(result["scores_map"]) > 0
    assert len(result["ranked_listing_ids"]) > 0
    assert len(result["drafts_map"]) > 0
    # Every generated draft is fully grounded
    for d in result["drafts_map"].values():
        assert d.is_fully_grounded is True


def test_compiled_unified_graph_exhausted_search_still_vets_and_ranks(
    grounded_profile,
    sample_preference,
):
    """
    Verifies that when search is exhausted after 4 attempts,
    route_after_observe routes 'exhausted' to 'vet', completing the pipeline safely.
    """
    app = build_graph()

    # Empty CSV causes zero results across all 4 attempts (exhausted)
    initial_input = {
        "run_id": "run_unified_exhausted",
        "preference": sample_preference,
        "profile": grounded_profile,
        "csv_content": "title,organization,description,locations,work_mode,stipend,canonical_url\n",
    }

    result = app.invoke(initial_input)

    assert result["iteration"] == 4
    assert result["budget"].current_replan_count == 3
    assert result["completion_status"] == "generated"
    assert result["drafts_map"] == {}


def test_compiled_unified_graph_missing_preference_terminates_immediately(
    grounded_profile,
):
    """Verifies that missing preference terminates at END before planning or vetting."""
    app = build_graph()

    initial_input = {
        "run_id": "run_unified_no_pref",
        "preference": None,
        "profile": grounded_profile,
    }

    result = app.invoke(initial_input)

    assert result["completion_status"] == "failed_validation"
    assert result.get("current_plan") is None
    assert result.get("drafts_map", {}) == {}


def test_compiled_search_loop_graph_preserved(
    grounded_profile,
    sample_preference,
    sample_csv_content,
):
    """
    Verifies that build_search_loop_graph() preserves the Search-Observe-Replan loop
    behavior from Work Item 1, terminating at END without invoking vet/rank/generate.
    """
    app = build_search_loop_graph()

    initial_input = {
        "run_id": "run_search_loop_preserved",
        "preference": sample_preference,
        "profile": grounded_profile,
        "csv_content": sample_csv_content,
    }

    result = app.invoke(initial_input)

    # In Work Item 1, search loop finishes after observe
    assert result["completion_status"] == "observed"
    assert result.get("drafts_map", {}) == {}
    assert result.get("ranked_listing_ids", []) == []


def test_plan_node_uses_configured_llm_and_falls_back_safely(
    monkeypatch,
    grounded_profile,
    sample_preference,
):
    """Verifies plan_node executes configured LLM planning, validates sources, tracks tokens, and falls back."""
    import json
    import agent.graph as graph_mod

    class FakePlannerModel:
        metadata = {"input_tokens": 120, "output_tokens": 45}

        def __call__(self, prompt: str) -> str:
            return json.dumps({
                "target_sources": ["csv", "greenhouse"],
                "queries": ["Machine Learning Engineer Intern", "Applied ML Intern"],
                "rationale": "Tailored to candidate ML profile",
            })

    monkeypatch.setattr(graph_mod, "configured_planner_model", lambda: FakePlannerModel())

    state = InternIQAgentState(
        run_id="run_llm_plan_node",
        preference=sample_preference,
        profile=grounded_profile,
    )
    update = plan_node(state)
    assert update["completion_status"] == "planned"
    assert update["current_plan"]["planner_type"] == "llm"
    assert update["current_plan"]["target_sources"] == ["manual_csv", "greenhouse"]
    assert update["current_plan"]["filters"]["min_stipend"] == sample_preference.min_stipend
    assert update["budget"].current_tokens == 165

    # Simulate misconfigured / unavailable LLM provider falling back deterministically
    def failing_config():
        raise RuntimeError("unsupported_model_provider")

    monkeypatch.setattr(graph_mod, "configured_planner_model", failing_config)
    fallback_update = plan_node(state)
    assert fallback_update["completion_status"] == "planned"
    assert fallback_update["current_plan"]["planner_type"] == "deterministic_fallback"
    assert fallback_update["current_plan"]["fallback_reason"] == "invalid_model_configuration"


def test_distinct_goals_trigger_distinct_tool_queries_and_three_round_replan_bound(
    monkeypatch,
    grounded_profile,
):
    """P03: Distinct goals drive distinct queries/outcomes; insufficient sources halt after 3 replans."""
    import json
    import agent.graph as graph_mod
    from tools.fetchers.job_search import SearchResult

    queries_by_run: dict[str, list[str]] = {}
    current_key = "ml"

    class DistinctGoalPlanner:
        metadata = {"input_tokens": 25, "output_tokens": 15}

        def __call__(self, prompt: str) -> str:
            if "Quantum Compiler" in prompt:
                return json.dumps({
                    "target_sources": ["job_search"],
                    "queries": ["Quantum Compiler Intern"],
                    "rationale": "Sparse niche search expecting replan relaxation",
                })
            if "Frontend React" in prompt:
                return json.dumps({
                    "target_sources": ["job_search"],
                    "queries": ["Frontend React TypeScript Intern"],
                    "rationale": "Frontend specialization",
                })
            return json.dumps({
                "target_sources": ["job_search"],
                "queries": ["Machine Learning PyTorch Intern"],
                "rationale": "ML specialization",
            })

    def fake_search(request):
        queries_by_run.setdefault(current_key, []).append(request.query)
        if current_key == "niche":
            return SearchResult(
                provider=request.provider,
                query=request.query,
                status="empty",
                listings=[],
                attribution="Adzuna",
                freshness_notice="Check employer directly.",
            )
        title = (
            "Frontend React Intern"
            if "React" in request.query
            else "Machine Learning PyTorch Intern"
        )
        return SearchResult(
            provider=request.provider,
            query=request.query,
            status="ok",
            listings=[
                Listing(
                    listing_id=f"{current_key}_{i}",
                    source_id="adzuna",
                    source_record_id=str(i),
                    canonical_url=f"https://www.adzuna.in/details/{i}",
                    title=title,
                    organization=(
                        f"Verified AI Lab {i}" if current_key == "ml" else f"Verified Web Studio {i}"
                    ),
                    description=f"Build AI and web systems for {title}.",
                    work_mode=WorkMode.REMOTE,
                )
                for i in range(1, 4)
            ],
            attribution="Adzuna",
            freshness_notice="Check employer directly.",
        )

    monkeypatch.setattr(graph_mod, "configured_planner_model", lambda: DistinctGoalPlanner())
    monkeypatch.setattr("tools.fetchers.job_search.search_opportunities", fake_search)

    app = build_search_loop_graph()

    current_key = "ml"
    res_ml = app.invoke({
        "run_id": "p03_ml",
        "profile": grounded_profile,
        "preference": Preference(
            profile_id=grounded_profile.profile_id,
            target_roles=["Machine Learning Intern"],
            domains=["AI"],
            min_stipend=25000.0,
            constraints={"natural_language_goal": "Machine Learning Intern remote"},
        ),
    })
    assert res_ml["budget"].current_replan_count == 0
    assert res_ml["current_plan"]["filters"]["min_stipend"] == 25000.0
    assert any("PyTorch" in q for q in queries_by_run["ml"])

    current_key = "fe"
    res_fe = app.invoke({
        "run_id": "p03_fe",
        "profile": grounded_profile,
        "preference": Preference(
            profile_id=grounded_profile.profile_id,
            target_roles=["Frontend React Intern"],
            domains=["Web"],
            min_stipend=20000.0,
            constraints={"natural_language_goal": "Frontend React Intern Bengaluru"},
        ),
    })
    assert queries_by_run["fe"] != queries_by_run["ml"]
    assert res_fe["listings"][0].title != res_ml["listings"][0].title

    current_key = "niche"
    res_niche = app.invoke({
        "run_id": "p03_niche",
        "profile": grounded_profile,
        "preference": Preference(
            profile_id=grounded_profile.profile_id,
            target_roles=["Quantum Compiler Architect Intern"],
            locations=["Remote"],
            min_stipend=30000.0,
            constraints={"natural_language_goal": "Quantum Compiler research role"},
        ),
    })
    # 1 initial search + strictly 3 bounded re-plan rounds (4 total attempts)
    assert res_niche["budget"].current_replan_count == 3
    assert res_niche["iteration"] == 4
    assert res_niche["current_plan"]["filters"]["min_stipend"] == 30000.0
    assert len(res_niche["tool_events"]) == 4
