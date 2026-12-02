"""Reproducible P03 adaptive planning and 3-round replan bound verification script."""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import agent.graph as graph_mod
from agent.graph import build_search_loop_graph
from tools.fetchers.job_search import SearchResult
from tools.schemas import Listing, Preference, Profile, WorkMode


def run_adaptive_planning_proof() -> dict:
    profile = Profile(
        profile_id="p_adaptive",
        full_name="Samriddhi Raj",
        email="samriddhi@example.edu",
        skills=["Python", "PyTorch", "React", "TypeScript"],
    )

    executed: dict[str, list[dict]] = {}
    active_case = ""

    class StructuredGoalPlanner:
        def __init__(self):
            self.metadata = {"input_tokens": 42, "output_tokens": 24}

        def __call__(self, prompt: str) -> str:
            if "Quantum Compiler" in prompt:
                return json.dumps({
                    "target_sources": ["job_search"],
                    "queries": ["Quantum Compiler Intern"],
                    "rationale": "Exact niche role query triggering bounded relaxation",
                })
            if "Frontend React" in prompt:
                return json.dumps({
                    "target_sources": ["job_search"],
                    "queries": ["Frontend React TypeScript Intern"],
                    "rationale": "Frontend skill-matched query",
                })
            return json.dumps({
                "target_sources": ["job_search"],
                "queries": ["Machine Learning PyTorch Intern"],
                "rationale": "ML role + PyTorch query",
            })

    def transport_search(request):
        listings = []
        status = "empty"
        if active_case == "goal_ml":
            status = "ok"
            listings = [
                Listing(
                    listing_id=f"ml_{i}",
                    source_id="adzuna",
                    source_record_id=f"ml_{i}",
                    canonical_url=f"https://www.adzuna.in/details/ml_{i}",
                    title="Machine Learning PyTorch Intern",
                    organization=f"AI Lab {i}",
                    description="Work on PyTorch model training and evaluation.",
                    work_mode=WorkMode.REMOTE,
                )
                for i in range(1, 4)
            ]
        elif active_case == "goal_frontend":
            status = "ok"
            listings = [
                Listing(
                    listing_id=f"fe_{i}",
                    source_id="adzuna",
                    source_record_id=f"fe_{i}",
                    canonical_url=f"https://www.adzuna.in/details/fe_{i}",
                    title="Frontend React TypeScript Intern",
                    organization=f"Web Studio {i}",
                    description="Build React + TypeScript interfaces.",
                    locations=["Bengaluru"],
                    work_mode=WorkMode.HYBRID,
                )
                for i in range(1, 4)
            ]
        executed.setdefault(active_case, []).append({
            "query": request.query,
            "location": request.location,
            "status": status,
            "count": len(listings),
        })
        return SearchResult(
            provider=request.provider,
            query=request.query,
            status=status,
            listings=listings,
            attribution="Adzuna",
            freshness_notice="Verify original employer listing.",
        )

    orig_planner = graph_mod.configured_planner_model
    import tools.fetchers.job_search as js_mod
    orig_search = js_mod.search_opportunities
    graph_mod.configured_planner_model = lambda: StructuredGoalPlanner()
    js_mod.search_opportunities = transport_search

    try:
        app = build_search_loop_graph()

        active_case = "goal_ml"
        res_ml = app.invoke({
            "run_id": "adaptive_goal_ml",
            "profile": profile,
            "preference": Preference(
                profile_id="p_adaptive",
                target_roles=["Machine Learning Intern"],
                locations=["Remote"],
                min_stipend=25000.0,
                constraints={"natural_language_goal": "Find remote Machine Learning Internships"},
            ),
        })

        active_case = "goal_frontend"
        res_fe = app.invoke({
            "run_id": "adaptive_goal_frontend",
            "profile": profile,
            "preference": Preference(
                profile_id="p_adaptive",
                target_roles=["Frontend React Intern"],
                locations=["Bengaluru"],
                min_stipend=20000.0,
                constraints={"natural_language_goal": "Find Frontend React Internships in Bengaluru"},
            ),
        })

        active_case = "goal_failing_replan_bound"
        res_niche = app.invoke({
            "run_id": "adaptive_goal_niche",
            "profile": profile,
            "preference": Preference(
                profile_id="p_adaptive",
                target_roles=["Quantum Compiler Intern"],
                locations=["Remote"],
                min_stipend=30000.0,
                constraints={"natural_language_goal": "Quantum Compiler Systems Intern"},
            ),
        })

        return {
            "mode": "structured_planner_and_mock_search_transport",
            "goals": {
                "ml": {
                    "executed_queries": [e["query"] for e in executed["goal_ml"]],
                    "replans_used": res_ml["budget"].current_replan_count,
                    "tool_calls": res_ml["budget"].current_tool_calls,
                    "min_stipend_preserved": res_ml["current_plan"]["filters"]["min_stipend"],
                    "listing_titles": [l.title for l in res_ml["listings"]],
                },
                "frontend": {
                    "executed_queries": [e["query"] for e in executed["goal_frontend"]],
                    "replans_used": res_fe["budget"].current_replan_count,
                    "tool_calls": res_fe["budget"].current_tool_calls,
                    "min_stipend_preserved": res_fe["current_plan"]["filters"]["min_stipend"],
                    "listing_titles": [l.title for l in res_fe["listings"]],
                },
                "failing_niche_replan_bound": {
                    "executed_queries": [e["query"] for e in executed["goal_failing_replan_bound"]],
                    "replans_used": res_niche["budget"].current_replan_count,
                    "iterations": res_niche["iteration"],
                    "tool_calls": res_niche["budget"].current_tool_calls,
                    "min_stipend_preserved": res_niche["current_plan"]["filters"]["min_stipend"],
                    "completion_status": res_niche["completion_status"],
                },
            },
        }
    finally:
        graph_mod.configured_planner_model = orig_planner
        js_mod.search_opportunities = orig_search


if __name__ == "__main__":
    summary = run_adaptive_planning_proof()
    out_path = ROOT / "docs" / "production-agent" / "evidence" / "adaptive-planning-runs.json"
    out_path.write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(summary, indent=2))
