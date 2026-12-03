"""Production graph gates and tool execution tests (synthetic model/source responses)."""

from agent.graph import (
    InternIQAgentState,
    act_node,
    build_graph,
    build_search_loop_graph,
    plan_node,
)
from tools.fetchers.job_search import SearchResult
from tools.schemas import Preference, Profile


def test_employer_feed_trace_records_success_empty_and_failure(monkeypatch):
    from tools.fetchers.errors import ConnectorResult, ConnectorErrorKind
    from tools.schemas import Listing

    listing = Listing(listing_id="trace-intern", source_id="greenhouse", source_record_id="trace-intern",
                      title="Python Intern", organization="Synthetic Employer",
                      canonical_url="https://example.com/internship", description="Python")

    def fetch(*, source_id, target_identifier):
        if target_identifier == "offline":
            return ConnectorResult(source_id=source_id, status="error", listings=[],
                                   error_kind=ConnectorErrorKind.NOT_FOUND,
                                   error_message="Public board unavailable")
        return ConnectorResult(source_id=source_id, status="ok" if target_identifier == "ready" else "empty",
                               listings=[listing] if target_identifier == "ready" else [])

    monkeypatch.setattr("agent.graph.fetch_opportunities_result", fetch)
    current = state().model_copy(update={
        "current_plan": {"target_sources": ["greenhouse"]},
        "source_config": {"greenhouse": ["ready", "empty", "offline"]},
    })
    result = act_node(current)
    events = result["tool_events"]
    assert [event["status"] for event in events] == ["ok", "empty", "error"]
    assert [event["internship_count"] for event in events] == [1, 0, 0]
    assert result["budget"].current_tool_calls == 3
    assert events[-1]["error_kind"] == "not_found"
    assert all(event["duration_ms"] >= 0 for event in events)
    assert all("error_message" not in event and "description" not in event for event in events)


def state(goal="Python internship"):
    return InternIQAgentState(
        run_id="synthetic-run",
        profile=Profile(profile_id="student", full_name="Synthetic Student", email=""),
        preference=Preference(
            profile_id="student",
            target_roles=["Intern"],
            constraints={"natural_language_goal": goal},
        ),
    )


def test_production_invalid_planner_stops_both_graphs_before_tools(monkeypatch):
    monkeypatch.setenv("INTERNIQ_RUNTIME_MODE", "production")
    monkeypatch.setenv("LLM_PROVIDER", "deterministic")

    def forbidden(*args, **kwargs):
        raise AssertionError(
            "No source calls permitted after model configuration failure"
        )

    monkeypatch.setattr("agent.graph.fetch_opportunities", forbidden)
    monkeypatch.setattr("tools.fetchers.job_search.search_opportunities", forbidden)
    for graph in [build_search_loop_graph(), build_graph()]:
        result = graph.invoke(state().model_dump())
        assert result["completion_status"] == "failed_model_configuration"
        assert result["budget"].current_tool_calls == 0


def test_goal_changes_model_prompt_and_executed_queries(monkeypatch):
    prompts, executed = [], []

    def model(prompt):
        prompts.append(prompt)
        return {
            "queries": [
                "Python internship" if "Python goal" in prompt else "React internship"
            ],
            "target_sources": ["job_search"],
            "rationale": "Explicit goal",
        }

    def search(request):
        executed.append(request.query)
        return SearchResult(
            provider=request.provider,
            query=request.query,
            status="empty",
            attribution="Adzuna",
            freshness_notice="Unverified freshness",
        )

    monkeypatch.setattr("tools.fetchers.job_search.search_opportunities", search)
    for goal in ["Python goal", "React goal"]:
        current = state(goal)
        plan = plan_node(current, llm_callable=model)
        current = current.model_copy(update=plan)
        output = act_node(current)
        assert output["budget"].current_tool_calls == 1
        assert output["tool_events"][0]["status"] == "empty"
        assert output["listings"] == []
    assert executed == ["Python internship", "React internship"]
    assert prompts[0] != prompts[1]


def test_api_does_not_mark_failed_production_plan_complete(tmp_path, monkeypatch):
    monkeypatch.setenv("INTERNIQ_INLINE_WORKER", "1")
    import json

    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from backend.workflows import WorkflowService
    from tools.tracker import ApplicationTracker

    monkeypatch.setenv("INTERNIQ_RUNTIME_MODE", "production")
    monkeypatch.setenv("LLM_PROVIDER", "deterministic")
    tracker = ApplicationTracker(str(tmp_path / "failure.sqlite3"))
    service = WorkflowService(tracker)
    app = FastAPI()
    app.include_router(service.router)
    with TestClient(app) as client:
        current = state()
        response = client.post(
            "/api/agent/run",
            json={
                "profile": current.profile.model_dump(mode="json"),
                "preference": current.preference.model_dump(mode="json"),
            },
            headers={"X-InternIQ-Workspace": "synthetic-owner"},
        )
        events = [
            json.loads(line[6:])
            for line in response.text.splitlines()
            if line.startswith("data: ")
        ]
        assert events[-1]["type"] == "error"
        assert not any(event["type"] == "complete" for event in events)
        run_id = events[-1]["runId"]
        assert service.runs[run_id]["status"] == "failed_model_configuration"


def test_production_never_silently_substitutes_tfidf(monkeypatch):
    import pytest

    from tools.ranker import semantic_factor_details
    from tools.schemas import Listing

    monkeypatch.setenv("INTERNIQ_RUNTIME_MODE", "production")
    monkeypatch.setattr("tools.ranker._get_embedding_model", lambda: None)
    listing = Listing(
        listing_id="job",
        source_id="synthetic",
        source_record_id="1",
        canonical_url="https://example.test/job",
        title="Python Intern",
        organization="Synthetic",
        description="Python development",
    )
    with pytest.raises(RuntimeError, match="semantic embedding model is unavailable"):
        semantic_factor_details(
            listing,
            state().profile.model_copy(update={"skills": ["Python"]}),
            state().preference,
        )


def test_unconfirmed_extracted_profile_cannot_start_application_graph():
    from agent.pipeline import ApplicationState, validate_run

    current = state()
    profile = current.profile.model_copy(update={"confirmed_by_user": False})
    result = validate_run(
        ApplicationState(
            run_id="synthetic", profile=profile, preference=current.preference
        )
    )
    assert result["completion_status"] == "failed_validation"


def test_production_missing_workspace_is_rejected(monkeypatch):
    import pytest
    from fastapi import HTTPException
    from starlette.requests import Request

    from backend.workflows import extract_workspace_id

    monkeypatch.setenv("INTERNIQ_RUNTIME_MODE", "production")
    with pytest.raises(HTTPException) as caught:
        extract_workspace_id(Request({"type": "http", "headers": []}))
    assert caught.value.status_code == 400


def test_production_plans_only_with_configured_sources_or_saved_inputs(monkeypatch):
    from unittest.mock import patch

    from tools.fetchers.sources import get_source_register
    from tools.schemas import Listing

    monkeypatch.setenv('INTERNIQ_RUNTIME_MODE', 'production')
    register=get_source_register()
    for key in ['job_search','greenhouse','lever']:
        register[key]=register[key].model_copy(update={'status':'pending_configuration','permitted':False})
    current=state()
    current.listings=[Listing(listing_id='owned',source_id='csv',source_record_id='1',
        canonical_url='https://example.com/role',title='Python Intern',organization='Example',description='Real user input fixture.')]
    prompts=[]
    def model(prompt):
        prompts.append(prompt)
        return {'target_sources':['manual_csv'],'queries':['Python internship'],'rationale':'Use supplied records'}
    with patch('agent.graph.get_source_register',return_value=register):
        result=plan_node(current,llm_callable=model)
        assert result['current_plan']['target_sources'] == ['manual_csv']
        assert "Allowed target_sources: ['manual_csv']" in prompts[0]
        current.listings=[]
        blocked=plan_node(current,llm_callable=model)
        assert blocked['completion_status'] == 'failed_source_configuration'
        assert len(prompts) == 1


def test_planner_rejects_unconfigured_proposals_when_enforcement_is_enabled():
    from agent.planner import SearchPlanner
    planner=SearchPlanner(default_sources=['manual_csv'],enforce_allowed_sources=True)
    assert planner._validate_proposed_sources(['job_search']) is None
    assert planner._validate_proposed_sources(['csv']) == ['manual_csv']
