"""Reproducible P06 end-to-end FastAPI preparation verification script."""

from __future__ import annotations

import json
import sys
import tempfile
from datetime import date, timedelta
from pathlib import Path

from fastapi import FastAPI
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.preparation import create_preparation_router
from tools.preparation import AssessmentOutput, PreparationOutput
from tools.preparation_store import PreparationService
from tools.schemas import Listing, Profile
from tools.tracker import ApplicationTracker


class ContractPreparationModel:
    def __init__(self):
        self.metadata = {"actual_model": "contract-verification-model", "provider": "contract"}

    def complete(self, output, system, prompt):
        ctx = json.loads(prompt)
        if output is PreparationOutput:
            topics = ctx["topics"]
            return output.model_validate(
                {
                    "questions": [
                        {
                            "topic_id": topics[idx % len(topics)]["topic_id"],
                            "kind": "technical",
                            "question": f"Explain {topics[idx % len(topics)]['skill']} design trade-offs ({idx + 1}).",
                            "criteria": [
                                "Reference concrete constraints or failure handling",
                                "Include verification or testing strategy",
                            ],
                        }
                        for idx in range(3)
                    ],
                    "tasks": [
                        {
                            "topic_id": topics[0]["topic_id"],
                            "action": f"Practice {topics[0]['skill']} fundamentals with unit tests.",
                            "minutes": 20,
                        }
                    ],
                }
            )
        if output is AssessmentOutput:
            criteria = ctx["question"]["criteria"]
            answer_text = ctx["answer"]
            return output.model_validate(
                {
                    "judgments": [
                        {
                            "criterion_id": c["criterion_id"],
                            "verdict": "met" if i == 0 else "partial",
                            "answer_quote": answer_text[:28].strip()
                            if len(answer_text.strip()) >= 3
                            else "bounded retry",
                        }
                        for i, c in enumerate(criteria)
                    ]
                }
            )
        raise AssertionError("Unexpected schema")


def main() -> int:
    profile = Profile(
        profile_id="p_prep_e2e",
        full_name="Samriddhi Raj",
        email="sam@example.edu",
        skills=["Python"],
        absent_skills=["Java"],
        confirmed_by_user=True,
    )
    listing = Listing(
        listing_id="prep_role_1",
        source_id="greenhouse",
        source_record_id="gh_1",
        canonical_url="https://boards.greenhouse.io/example/jobs/1",
        title="Backend Engineering Intern",
        organization="PrepCorp",
        description="Build reliable Python microservices.",
        required_skills=["Python", "Java", "Docker"],
        deadline=(date.today() + timedelta(days=14)).isoformat(),
    )

    with tempfile.TemporaryDirectory(prefix="interniq_p06_") as tmp:
        tracker = ApplicationTracker(str(Path(tmp) / "prep.db"))
        service = PreparationService(tracker.backend, model_factory=ContractPreparationModel)
        app = FastAPI()
        app.include_router(create_preparation_router(service))

        with TestClient(app) as client:
            # 1. Explicit consent gate
            no_consent = client.post(
                "/api/preparation/sessions",
                headers={"X-InternIQ-Workspace": "ws_prep_a"},
                json={
                    "profile": profile.model_dump(mode="json"),
                    "listing": listing.model_dump(mode="json"),
                    "consent": False,
                    "request_key": "req_key_1234",
                },
            )
            assert no_consent.status_code == 422

            # 2. Unconfirmed profile gate
            unconfirmed = profile.model_copy(update={"confirmed_by_user": False})
            no_confirm = client.post(
                "/api/preparation/sessions",
                headers={"X-InternIQ-Workspace": "ws_prep_a"},
                json={
                    "profile": unconfirmed.model_dump(mode="json"),
                    "listing": listing.model_dump(mode="json"),
                    "consent": True,
                    "request_key": "req_key_1234",
                },
            )
            assert no_confirm.status_code == 409

            # 3. Personalized question generation + confirmed/absent/unknown statuses
            created = client.post(
                "/api/preparation/sessions",
                headers={"X-InternIQ-Workspace": "ws_prep_a"},
                json={
                    "profile": profile.model_dump(mode="json"),
                    "listing": listing.model_dump(mode="json"),
                    "consent": True,
                    "goal": "Prepare for Backend Engineering Intern",
                    "request_key": "req_key_1234",
                },
            )
            assert created.status_code == 200
            session = created.json()
            session_id = session["session_id"]
            plan = session["plan"]
            topic_statuses = {t["skill"]: t["evidence_status"] for t in plan["topics"]}
            assert topic_statuses == {
                "Python": "confirmed",
                "Java": "explicitly_absent",
                "Docker": "unknown",
            }

            # 4. Excerpt-checked answer evaluation
            assessed = client.post(
                f"/api/preparation/sessions/{session_id}/answers",
                headers={"X-InternIQ-Workspace": "ws_prep_a"},
                json={
                    "profile": profile.model_dump(mode="json"),
                    "question_id": "q1",
                    "answer": "I handle failure with bounded retries and test edge cases thoroughly.",
                    "consent": True,
                },
            )
            assert assessed.status_code == 200
            eval_body = assessed.json()
            assert eval_body["score_percent"] == 75.0
            assert eval_body["evaluated_criteria"] == 2

            # 5. Reload persistence + cross-workspace isolation
            restored = client.post(
                "/api/preparation/restore",
                headers={"X-InternIQ-Workspace": "ws_prep_a"},
                json={"profile": profile.model_dump(mode="json"), "listing_id": "prep_role_1"},
            )
            assert restored.status_code == 200 and restored.json()["session_id"] == session_id

            other_ws = client.post(
                "/api/preparation/sessions/" + session_id + "/answers",
                headers={"X-InternIQ-Workspace": "ws_prep_b"},
                json={
                    "profile": profile.model_dump(mode="json"),
                    "question_id": "q1",
                    "answer": "Attempt cross-workspace access.",
                    "consent": True,
                },
            )
            assert other_ws.status_code == 404

            # 6. Full managed deletion removes preparation store rows
            tracker.delete_workspace_with_receipt(workspace_id="ws_prep_a")
            after_delete = client.post(
                "/api/preparation/restore",
                headers={"X-InternIQ-Workspace": "ws_prep_a"},
                json={"profile": profile.model_dump(mode="json"), "listing_id": "prep_role_1"},
            )
            assert after_delete.json() is None

            report = {
                "mode": "contract_model_end_to_end",
                "consent_gate_status": no_consent.status_code,
                "confirmation_gate_status": no_confirm.status_code,
                "topic_statuses": topic_statuses,
                "question_count": len(plan["questions"]),
                "assessment_score_percent": eval_body["score_percent"],
                "evaluated_criteria": eval_body["evaluated_criteria"],
                "cross_workspace_status": other_ws.status_code,
                "restored_after_delete": after_delete.json(),
            }
            out_path = ROOT / "docs" / "production-agent" / "evidence" / "preparation-e2e-verification.json"
            out_path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
            print(json.dumps(report, indent=2))
            return 0


if __name__ == "__main__":
    raise SystemExit(main())
