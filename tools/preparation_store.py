"""Workspace-scoped preparation persistence and expiration on SQLite/Neon."""

from __future__ import annotations

import hashlib
import json
import time
from uuid import uuid4

from tools.hosted_llm import HostedModel
from tools.llm import ModelFailure
from tools.preparation import (
    AnswerAssessment,
    PreparationPlan,
    assess_answer,
    generate_preparation,
)
from tools.quotas import RequestQuota
from tools.schemas import Listing, Profile

RETENTION_SECONDS = 30 * 86400


def initialize_preparation_schema(backend):
    backend.execute("""CREATE TABLE IF NOT EXISTS preparation_sessions (
        session_id TEXT PRIMARY KEY,workspace_id TEXT NOT NULL,request_key TEXT NOT NULL,
        profile_hash TEXT NOT NULL,listing_id TEXT NOT NULL,status TEXT NOT NULL,
        plan_json TEXT,consent_json TEXT NOT NULL,created_at DOUBLE PRECISION NOT NULL,
        expires_at DOUBLE PRECISION NOT NULL,lease_until DOUBLE PRECISION NOT NULL,
        UNIQUE(workspace_id,request_key))""")
    backend.execute("""CREATE TABLE IF NOT EXISTS preparation_assessments (
        assessment_id TEXT PRIMARY KEY,workspace_id TEXT NOT NULL,session_id TEXT NOT NULL,
        question_id TEXT NOT NULL,answer_hash TEXT NOT NULL,answer_text TEXT NOT NULL,
        result_json TEXT NOT NULL,consent_json TEXT NOT NULL,created_at DOUBLE PRECISION NOT NULL,
        expires_at DOUBLE PRECISION NOT NULL,UNIQUE(workspace_id,session_id,question_id,answer_hash))""")
    RequestQuota(backend)
    from tools.workspace_lifecycle import install_workspace_guards
    install_workspace_guards(backend, ("preparation_sessions", "preparation_assessments"))


def profile_fingerprint(profile: Profile):
    value = profile.model_dump(
        mode="json", exclude={"updated_at", "extraction_metadata"}
    )
    return hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()


class PreparationUnavailable(RuntimeError):
    """Public categorized error only; never a prompt, answer or provider body."""


class PreparationService:
    def __init__(self, backend, *, model_factory=None):
        self.backend = backend
        initialize_preparation_schema(backend)
        self.quota = RequestQuota(backend)
        self.model_factory = model_factory or HostedModel.from_env

    def purge_expired(self, now=None):
        clock = time.time() if now is None else now
        self.backend.execute(
            "DELETE FROM preparation_assessments WHERE expires_at<=?", (clock,)
        )
        self.backend.execute(
            "DELETE FROM preparation_sessions WHERE expires_at<=?", (clock,)
        )
        self.quota.purge_expired(clock)

    def _reserve(self, workspace_id):
        # Logical generation/assessment operations consume quota on failure.
        # Each bounded adapter operation may make up to two HTTP attempts; restarts never reset counters.
        if not self.quota.reserve(
            workspace_id, "preparation_model", 20
        ) or not self.quota.reserve("__global__", "preparation_model", 200):
            raise PreparationUnavailable("preparation_rate_limited")

    def get(self, session_id, workspace_id):
        self.purge_expired()
        row = self.backend.fetchone(
            "SELECT * FROM preparation_sessions WHERE session_id=? AND workspace_id=? AND expires_at>?",
            (session_id, workspace_id, time.time()),
        )
        if not row:
            return None
        plan = (
            PreparationPlan.model_validate_json(row["plan_json"])
            if row["plan_json"]
            else None
        )
        assessments = self.backend.fetchall(
            "SELECT question_id,result_json,created_at FROM preparation_assessments WHERE workspace_id=? AND session_id=? AND expires_at>? ORDER BY created_at",
            (workspace_id, session_id, time.time()),
        )
        latest = {
            item["question_id"]: json.loads(item["result_json"]) for item in assessments
        }
        return {
            "session_id": session_id,
            "status": row["status"],
            "profile_hash": row["profile_hash"],
            "listing_id": row["listing_id"],
            "plan": plan.model_dump(mode="json") if plan else None,
            "assessments": latest,
            "created_at": float(row["created_at"]),
            "expires_at": float(row["expires_at"]),
        }

    def latest(self, workspace_id, listing_id, profile: Profile):
        self.purge_expired()
        row = self.backend.fetchone(
            "SELECT session_id FROM preparation_sessions WHERE workspace_id=? AND listing_id=? AND profile_hash=? AND status='ready' AND expires_at>? ORDER BY created_at DESC LIMIT 1",
            (workspace_id, listing_id, profile_fingerprint(profile), time.time()),
        )
        return self.get(row["session_id"], workspace_id) if row else None

    def create(
        self,
        workspace_id: str,
        request_key: str,
        profile: Profile,
        listing: Listing,
        *,
        consent: bool,
        goal="",
    ):
        if not consent:
            raise ModelFailure("preparation_hosted_processing_consent_required")
        if not profile.confirmed_by_user:
            raise ModelFailure("preparation_profile_confirmation_required")
        if (
            not 8 <= len(request_key) <= 80
            or not workspace_id
            or len(workspace_id) > 128
        ):
            raise ValueError("Invalid preparation scope or request key")
        self.purge_expired()
        now = time.time()
        fingerprint = profile_fingerprint(profile)
        consent_record = json.dumps(
            {
                "purpose": "hosted_interview_preparation",
                "accepted": True,
                "recorded_at": now,
            }
        )
        session_id = "prep_" + uuid4().hex
        acquired = self.backend.execute(
            """INSERT INTO preparation_sessions
            (session_id,workspace_id,request_key,profile_hash,listing_id,status,plan_json,consent_json,created_at,expires_at,lease_until)
            VALUES(?,?,?,?,?,'generating',NULL,?,?,?,?) ON CONFLICT(workspace_id,request_key) DO NOTHING""",
            (
                session_id,
                workspace_id,
                request_key,
                fingerprint,
                listing.listing_id,
                consent_record,
                now,
                now + RETENTION_SECONDS,
                now + 180,
            ),
        )
        if not acquired:
            row = self.backend.fetchone(
                "SELECT * FROM preparation_sessions WHERE workspace_id=? AND request_key=?",
                (workspace_id, request_key),
            )
            if (
                not row
                or row["profile_hash"] != fingerprint
                or row["listing_id"] != listing.listing_id
            ):
                raise PreparationUnavailable("preparation_idempotency_conflict")
            session_id = row["session_id"]
            if row["status"] == "ready":
                return self.get(session_id, workspace_id)
            acquired = self.backend.execute(
                """UPDATE preparation_sessions SET status='generating',lease_until=?
                WHERE session_id=? AND workspace_id=? AND (status='failed' OR lease_until<?)""",
                (now + 180, session_id, workspace_id, now),
            )
            if not acquired:
                raise PreparationUnavailable("preparation_already_running")
        try:
            self._reserve(workspace_id)
            adapter = self.model_factory()
            plan = generate_preparation(
                profile, listing, consent=consent, goal=goal, model=adapter
            )
            saved = self.backend.execute(
                "UPDATE preparation_sessions SET plan_json=?,status='ready',lease_until=0 WHERE session_id=? AND workspace_id=? AND lease_until=?",
                (plan.model_dump_json(), session_id, workspace_id, now + 180),
            )
            if not saved:
                raise PreparationUnavailable("preparation_session_unavailable")
            return self.get(session_id, workspace_id)
        except Exception:
            self.backend.execute(
                "UPDATE preparation_sessions SET status='failed',lease_until=0 WHERE session_id=? AND workspace_id=? AND lease_until=?",
                (session_id, workspace_id, now + 180),
            )
            raise

    def assess(
        self,
        workspace_id,
        session_id,
        question_id,
        profile: Profile,
        answer: str,
        *,
        consent: bool,
    ):
        if not consent:
            raise ModelFailure("preparation_hosted_processing_consent_required")
        if not answer.strip() or len(answer) > 8000:
            raise ModelFailure("preparation_answer_limit_invalid")
        session = self.get(session_id, workspace_id)
        if not session or session["status"] != "ready":
            raise PreparationUnavailable("preparation_session_unavailable")
        if not profile.confirmed_by_user or session[
            "profile_hash"
        ] != profile_fingerprint(profile):
            raise PreparationUnavailable("preparation_profile_changed")
        plan = PreparationPlan.model_validate(session["plan"])
        question = next(
            (q for q in plan.questions if q.question_id == question_id), None
        )
        if question is None:
            raise PreparationUnavailable("preparation_question_unavailable")
        answer_hash = hashlib.sha256(answer.encode()).hexdigest()
        cached = self.backend.fetchone(
            "SELECT result_json FROM preparation_assessments WHERE workspace_id=? AND session_id=? AND question_id=? AND answer_hash=? AND expires_at>?",
            (workspace_id, session_id, question_id, answer_hash, time.time()),
        )
        if cached:
            return AnswerAssessment.model_validate_json(cached["result_json"])
        self._reserve(workspace_id)
        result = assess_answer(
            question, answer, consent=consent, model=self.model_factory()
        )
        now = time.time()
        stored = self.backend.execute(
            """INSERT INTO preparation_assessments
            (assessment_id,workspace_id,session_id,question_id,answer_hash,answer_text,result_json,consent_json,created_at,expires_at)
            SELECT ?,?,?,?,?,?,?,?,?,? WHERE EXISTS (SELECT 1 FROM preparation_sessions WHERE session_id=? AND workspace_id=? AND status='ready' AND expires_at>?)
            ON CONFLICT(workspace_id,session_id,question_id,answer_hash) DO NOTHING""",
            (
                "assessment_" + uuid4().hex,
                workspace_id,
                session_id,
                question_id,
                answer_hash,
                answer,
                result.model_dump_json(),
                json.dumps(
                    {
                        "purpose": "hosted_interview_answer_assessment",
                        "accepted": True,
                        "recorded_at": now,
                    }
                ),
                now,
                session["expires_at"],
                session_id,
                workspace_id,
                now,
            ),
        )
        if not stored and not self.get(session_id, workspace_id):
            raise PreparationUnavailable("preparation_session_unavailable")
        return result
