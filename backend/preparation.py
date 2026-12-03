"""Authenticated, workspace-scoped interview preparation API."""

import logging

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field
from starlette.concurrency import run_in_threadpool

from backend.workflows import extract_workspace_id
from tools.llm import ModelFailure
from tools.preparation_store import PreparationService, PreparationUnavailable
from tools.schemas import Listing, Profile


class PreparationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    profile: Profile
    listing: Listing
    consent: bool = False
    goal: str = Field("", max_length=2000)
    request_key: str = Field(min_length=8, max_length=80, pattern=r"^[a-zA-Z0-9_-]+$")


class AssessmentRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    profile: Profile
    question_id: str = Field(pattern=r"^q[1-3]$")
    answer: str = Field(min_length=1, max_length=8000)
    consent: bool = False


class RestoreRequest(BaseModel):
    profile: Profile
    listing_id: str = Field(min_length=1, max_length=160)


logger = logging.getLogger("interniq.preparation")


def _public_error(error):
    from tools.workspace_lifecycle import WorkspaceClosed
    if isinstance(error, WorkspaceClosed):
        return HTTPException(410, "This private workspace is closed or expired. Start a new session.")
    if isinstance(error, PreparationUnavailable):
        reason = str(error)
        status = (
            429
            if reason == "preparation_rate_limited"
            else 409
            if reason
            in {
                "preparation_profile_changed",
                "preparation_idempotency_conflict",
                "preparation_already_running",
            }
            else 404
        )
        detail = {
            "preparation_rate_limited": "Preparation request limit reached. Try again later.",
            "preparation_profile_changed": "Your profile changed. Generate a new practice session.",
            "preparation_already_running": "This practice request is already running.",
            "preparation_idempotency_conflict": "Request key belongs to different profile or role.",
        }.get(reason, "Practice session is unavailable or expired.")
        return HTTPException(status, detail)
    if isinstance(error, ModelFailure):
        known = {
            "model_rate_limited", "model_provider_unavailable", "model_request_rejected",
            "model_refused_or_incomplete", "model_transport_or_schema_failure",
            "model_authentication_failed", "model_credits_unavailable",
            "model_access_or_customer_verification_required",
            "preparation_duplicate_questions", "preparation_question_or_topic_invalid",
            "preparation_unsupported_personal_assumption", "preparation_rubric_invalid",
            "preparation_task_topic_invalid", "preparation_criterion_mismatch",
            "preparation_answer_evidence_mismatch", "preparation_unexpected_answer_quote",
            "preparation_hosted_processing_consent_required", "preparation_profile_confirmation_required",
        }
        code = str(error) if str(error) in known else "preparation_model_failure"
        logger.warning("Preparation failed; code=%s", code)
        if str(error) == "preparation_hosted_processing_consent_required":
            return HTTPException(
                422,
                "Explicit consent is required before hosted preparation processing.",
            )
        if str(error) == "preparation_profile_confirmation_required":
            return HTTPException(
                409, "Review and confirm your profile before preparation."
            )
    return HTTPException(
        503, "AI preparation is unavailable. Check provider access and retry."
    )


def create_preparation_router(service: PreparationService, *, auth_dependency=None):
    router = APIRouter(
        prefix="/api/preparation",
        dependencies=[auth_dependency] if auth_dependency else [],
    )

    @router.post("/sessions")
    async def create(payload: PreparationRequest, request: Request):
        workspace = extract_workspace_id(request)
        try:
            return await run_in_threadpool(
                service.create,
                workspace,
                payload.request_key,
                payload.profile,
                payload.listing,
                consent=payload.consent,
                goal=payload.goal,
            )
        except (ModelFailure, PreparationUnavailable) as error:
            raise _public_error(error) from None
        except Exception:  # noqa: BLE001 - sanitize database/provider failures at the HTTP boundary
            raise _public_error(None) from None

    @router.post("/restore")
    async def restore(payload: RestoreRequest, request: Request):
        workspace = extract_workspace_id(request)
        try:
            return await run_in_threadpool(
                service.latest, workspace, payload.listing_id, payload.profile
            )
        except Exception:  # noqa: BLE001 - sanitize database/provider failures at the HTTP boundary
            raise _public_error(None) from None

    @router.post("/sessions/{session_id}/answers")
    async def answer(session_id: str, payload: AssessmentRequest, request: Request):
        workspace = extract_workspace_id(request)
        if len(session_id) > 80:
            raise HTTPException(404, "Practice session unavailable.")
        try:
            return await run_in_threadpool(
                service.assess,
                workspace,
                session_id,
                payload.question_id,
                payload.profile,
                payload.answer,
                consent=payload.consent,
            )
        except (ModelFailure, PreparationUnavailable) as error:
            raise _public_error(error) from None
        except Exception:  # noqa: BLE001 - sanitize database/provider failures at the HTTP boundary
            raise _public_error(None) from None

    return router
