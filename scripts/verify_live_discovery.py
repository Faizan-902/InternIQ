"""Bounded real-model, configured-employer discovery; no applications or hosted SQL.

Uses synthetic candidate facts and public listings. This is component/graph proof,
not a broad-search, hosted-browser, relevance-label or participant evaluation.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--env-file", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    load_dotenv(args.env_file, override=False)
    # Never initialize the hosted application database for this acceptance run.
    os.environ.update(DATABASE_URL="", INTERNIQ_DATABASE_URL="",
                      INTERNIQ_RUNTIME_MODE="production", OMP_NUM_THREADS="1")

    from agent.graph import InternIQAgentState, build_search_loop_graph, vet_node
    from agent.limits import ExecutionBudget
    from tools.fetchers.sources import get_source_register
    from tools.schemas import Education, Preference, Profile

    sources = get_source_register()
    ready = {name for name in ("greenhouse", "lever") if sources[name].configured_targets}
    if ready != {"greenhouse", "lever"}:
        raise SystemExit("Configure both employer source identifiers before verification")
    receipt = {"observed_at": datetime.now(UTC).isoformat(), "status": "failed",
               "scope": "Real Gemini + public configured employer feeds + search graph + deterministic eligibility; no hosted website or broad-search proof",
               "candidate": "synthetic", "runs": []}
    try:
        with tempfile.TemporaryDirectory(prefix="interniq-live-discovery-") as scratch:
            os.environ["SQLITE_DB_PATH"] = str(Path(scratch) / "app.db")
            os.environ["INTERNIQ_SOURCE_CACHE_DB"] = str(Path(scratch) / "cache.db")
            for role in ("Software Engineering Intern", "Product Design Intern"):
                goal = f"Search both configured Greenhouse and Lever employer boards for {role} opportunities. Do not use unconfigured search providers."
                current = InternIQAgentState(
                    run_id=f"live-{len(receipt['runs']) + 1}",
                    profile=Profile(profile_id="synthetic-live-check", full_name="Synthetic Learner", email="",
                                    skills=["Python", "React", "Figma"], education=[Education(
                                        degree="B.Tech Computer Science", institution="Synthetic University", graduation_year=2027)]),
                    preference=Preference(profile_id="synthetic-live-check", target_roles=[role],
                                          constraints={"natural_language_goal": goal}),
                    budget=ExecutionBudget(timeout_seconds=120, max_tool_calls=4, max_replan_rounds=1),
                )
                plans = []
                # Stream the real graph so every initial/re-planned model plan is retained.
                for update in build_search_loop_graph().stream(current.model_dump(), stream_mode="updates"):
                    for node, values in update.items():
                        current = current.model_copy(update=values)
                        if node == "plan" and values.get("current_plan"):
                            plans.append(values["current_plan"])
                vetted = vet_node(current)
                counts = Counter(result.verdict.value for result in vetted["eligibility_map"].values())
                receipt["runs"].append({"role": role, "plans": plans,
                    "completion_status": current.completion_status,
                    "source_status": current.source_status, "tool_events": current.tool_events,
                    "listing_count": len(current.listings), "eligibility_counts": dict(counts),
                    "missing_deadlines": sum(item.deadline is None for item in current.listings),
                    "requirements_review": sum(item.requirements_review_required for item in current.listings),
                    "replans": current.budget.current_replan_count, "tool_calls": current.budget.current_tool_calls,
                    "evaluation": current.evaluation.model_dump(mode="json") if current.evaluation else None})
        runs = receipt["runs"]
        observed_sources = {event["provider"] for run in runs for event in run["tool_events"] if event["status"] == "ok"}
        real_plans = all(run["plans"] and all(plan.get("planner_type") == "llm" for plan in run["plans"]) for run in runs)
        distinct = runs[0]["plans"][0]["search_queries"] != runs[1]["plans"][0]["search_queries"] if real_plans else False
        receipt["checks"] = {"real_model_plans": real_plans, "distinct_goal_queries": distinct,
                             "both_live_employer_protocols": ready <= observed_sources,
                             "bounded_runs": all(run["replans"] <= 1 and run["tool_calls"] <= 4 for run in runs),
                             "nonempty_public_results": all(run["listing_count"] > 0 for run in runs)}
        receipt["status"] = "passed" if all(receipt["checks"].values()) else "failed"
    except Exception:  # noqa: BLE001 - failed acceptance receipt excludes provider bodies and keys
        # Preserve completed stages; never serialize exception/provider bodies or keys.
        receipt["reason"] = "live_discovery_acceptance_failed"
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(receipt, indent=2, default=str) + "\n")
    print(json.dumps({"status": receipt["status"], "runs": len(receipt["runs"]), "checks": receipt.get("checks", {})}))
    return 0 if receipt["status"] == "passed" else 1


if __name__ == "__main__":
    raise SystemExit(main())
