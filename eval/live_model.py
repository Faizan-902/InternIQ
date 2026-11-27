"""Live local inference through the actual graph, review gate and SQLite tracker.

Only synthetic profiles are used. This command never sends an application.
It records generated text and claim audits so actual model use is distinguishable
from a deterministic fallback or a mocked provider contract.
"""

import os
from datetime import date, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from langgraph.types import Command

from agent.pipeline import build_application_graph
from eval.acceptance import fixture
from tools.tracker import ApplicationTracker


def run_live_model_evaluation():
    runs = []
    with (
        TemporaryDirectory(prefix="interniq-live-model-") as directory,
        patch.dict(os.environ, {"LLM_PROVIDER": "ollama"}),
    ):
        for decision in ["reject", "approve"]:
            profile, preference, listings = fixture("backend")
            deadline = (date.today() + timedelta(days=10)).isoformat()
            listings = [
                item.model_copy(update={"deadline": deadline}) for item in listings
            ]
            tracker = ApplicationTracker(str(Path(directory) / f"{decision}.db"))
            graph = build_application_graph(tracker)
            run_id = f"local-model-{decision}"
            config = {"configurable": {"thread_id": run_id}, "recursion_limit": 40}
            trace = []
            for event in graph.stream(
                {
                    "run_id": run_id,
                    "profile": profile,
                    "preference": preference,
                    "listings": listings,
                    "max_packets": 1,
                },
                config,
                stream_mode="updates",
            ):
                trace.extend(event.keys())
            paused = graph.get_state(config).values
            early_events = len(tracker.get_events())
            drafts = list(paused.get("drafts_map", {}).values())
            ready = bool(
                drafts and paused.get("packets") and graph.get_state(config).next
            )
            status = paused["completion_status"]
            if ready:
                payload = {
                    "run_id": run_id,
                    "opportunity_id": drafts[0].opportunity_id,
                    "action": "save_draft",
                    "user_decision": decision,
                }
                for event in graph.stream(
                    Command(resume=payload), config, stream_mode="updates"
                ):
                    trace.extend(event.keys())
                status = graph.get_state(config).values["completion_status"]
            events = len(tracker.get_events())
            used_model = bool(drafts) and all(
                d.generation_metadata.get("backend") == "model"
                and not d.generation_metadata.get("fallback")
                and d.generation_metadata.get("model_calls", 0) > 0
                for d in drafts
            )
            passed = (
                ready
                and used_model
                and early_events == 0
                and events == (1 if decision == "approve" else 0)
                and all(d.is_fully_grounded for d in drafts)
            )
            runs.append(
                {
                    "decision": decision,
                    "passed": bool(passed),
                    "actual_model_used": used_model,
                    "events_before_review": early_events,
                    "events_after_decision": events,
                    "final_status": status,
                    "trace": trace,
                    "drafts": [d.model_dump(mode="json") for d in drafts],
                }
            )
    return {
        "provenance": "actual_local_ollama_inference_synthetic_profiles",
        "date": date.today().isoformat(),
        "passed": all(r["passed"] for r in runs),
        "runs": runs,
        "application_submissions": 0,
        "limitations": [
            "Local synthetic profiles only",
            "No human participant performance claim",
            "No external source access tested",
        ],
    }
