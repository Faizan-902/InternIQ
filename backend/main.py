import asyncio
import hmac
import logging
from contextlib import asynccontextmanager
import os
import sqlite3
import sys
import time
from datetime import UTC, datetime
from pathlib import Path
from threading import Lock
from typing import Any, Literal
from uuid import uuid4

from fastapi import Depends, FastAPI, File, Form, HTTPException, Query, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field
from starlette.concurrency import run_in_threadpool

# Ensure repo root is on sys.path
REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from agent.verifier import ClaimVerifier
from backend.portal_ranking import router as portal_ranking_router
from backend.portal_engine import app as verification_app
from backend.workflows import WorkflowService, extract_workspace_id
from backend.preparation import create_preparation_router
from backend.readiness import checkpoint_storage_kind
from tools.preparation_store import PreparationService
from tools.docgen import generate_configured_application_draft as generate_application_draft
from tools.eligibility import check_eligibility
from tools.fetchers import import_csv, normalize_dedupe
from tools.fetchers.url_safety import validate_safe_url
from tools.parser import parse_profile
from tools.llm import HOSTED_PROVIDERS, ModelFailure
from tools.runtime import configured_provider, production_mode
from tools.ranker import score_opportunity
from tools.scam_check import check_scam_signals
from tools.schemas import (
    ApplicationDraft,
    Approval,
    Listing,
    Preference,
    Profile,
    TrackerEvent,
    TrackerEventType,
    UserDecision,
)
from tools.tracker import ApplicationTracker

logger = logging.getLogger("interniq.api")


def require_open_request_workspace(request: Request) -> None:
    if request.url.path.startswith((
        "/api/profile", "/api/agent", "/api/preparation", "/api/tracker",
        "/api/feedback", "/api/workspace/export", "/api/workspaces/",
    )):
        from tools.workspace_lifecycle import bind_workspace_deadline, require_open_workspace
        workspace_id = extract_workspace_id(request)
        deadline = request.headers.get("x-interniq-workspace-expires-at")
        if deadline is not None:
            try:
                bind_workspace_deadline(tracker.backend, workspace_id, deadline)
            except ValueError:
                raise HTTPException(400, "Invalid trusted workspace deadline") from None
        elif production_mode() and request.method != "DELETE":
            raise HTTPException(400, "Trusted workspace expiry is required")
        if request.method != "DELETE":
            require_open_workspace(tracker.backend, workspace_id)


def _verify_service_key(request: Request) -> None:
    """Enforces authenticated service-to-service access when configured or in production."""
    configured_key = os.getenv("INTERNIQ_BACKEND_API_KEY", "").strip()
    if not configured_key:
        if production_mode():
            raise HTTPException(
                status_code=503,
                detail="Service authentication key is not configured.",
            )
        return

    provided = (request.headers.get("x-interniq-service-key") or "").strip()
    if not provided:
        auth_header = (request.headers.get("authorization") or "").strip()
        if auth_header.lower().startswith("bearer "):
            provided = auth_header[7:].strip()

    if not provided or not hmac.compare_digest(provided, configured_key):
        raise HTTPException(status_code=401, detail="Unauthorized service access")


def require_service_auth(request: Request) -> None:
    _verify_service_key(request)
    require_open_request_workspace(request)


@asynccontextmanager
async def lifespan(application: FastAPI):
    from backend.maintenance import run_preparation_retention
    task = asyncio.create_task(run_preparation_retention(preparation_service, workflow_service))
    workflow_service.ensure_worker()
    try:
        yield
    finally:
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
        await workflow_service.close()


app = FastAPI(
    lifespan=lifespan,
    title="InternIQ API",
    description="Flagship Agentic Internship & Verification Intelligence Platform",
    version="1.0.0",
)

_telemetry_lock = Lock()
_telemetry = {"requests_total": 0, "server_errors": 0, "total_latency_ms": 0.0}


@app.middleware("http")
async def record_telemetry_middleware(request: Request, call_next):
    started = time.monotonic()
    status_code = 500
    try:
        response = await call_next(request)
        status_code = response.status_code
        return response
    finally:
        elapsed_ms = (time.monotonic() - started) * 1000.0
        with _telemetry_lock:
            _telemetry["requests_total"] += 1
            if status_code >= 500:
                _telemetry["server_errors"] += 1
            _telemetry["total_latency_ms"] += elapsed_ms

app.include_router(portal_ranking_router, dependencies=[Depends(require_service_auth)])
app.mount("/verification", verification_app)

_default_origins = "http://127.0.0.1:5174,http://localhost:5174,http://127.0.0.1:3000,http://localhost:3000"
_allowed_origins = [
    origin.strip()
    for origin in os.getenv("INTERNIQ_ALLOWED_ORIGINS", _default_origins).split(",")
    if origin.strip()
]

app.add_middleware(
    CORSMiddleware,
    allow_origins=_allowed_origins,
    allow_credentials=False,
    allow_methods=["GET", "POST", "PUT", "DELETE", "OPTIONS"],
    allow_headers=["Content-Type", "Authorization", "X-InternIQ-Service-Key", "X-InternIQ-Workspace"],
)

# Persistent tracker instance (SQLite locally, or Neon Postgres when INTERNIQ_DATABASE_URL / DATABASE_URL is set)
DB_PATH = Path(os.getenv("SQLITE_DB_PATH", str(REPO_ROOT / "interniq_app.db")))
tracker = ApplicationTracker(
    db_path=str(DB_PATH),
    database_url=os.environ.get("INTERNIQ_DATABASE_URL") or os.environ.get("DATABASE_URL"),
)
workflow_service = WorkflowService(
    tracker,
    auth_dependency=Depends(require_service_auth),
)
app.include_router(workflow_service.router)
preparation_service = PreparationService(tracker.backend)
app.include_router(create_preparation_router(preparation_service, auth_dependency=Depends(require_service_auth)))

from tools.workspace_lifecycle import WorkspaceClosed


@app.exception_handler(WorkspaceClosed)
async def workspace_closed_handler(request: Request, error: WorkspaceClosed):
    return JSONResponse(status_code=410, content={
        "detail": "This private workspace is closed or expired. Start a new session to continue."
    })

# ---------------------------------------------------------------------------
# Schemas
# ---------------------------------------------------------------------------
class IngestRequest(BaseModel):
    url: str | None = None
    csv_text: str | None = None


class DraftUpdateRequest(BaseModel):
    tailoredBullets: list[str]
    coverLetter: str
    approved: bool = False


class TrackerCreateRequest(BaseModel):
    opportunityId: str
    company: str
    role: str
    status: Literal["Saved", "Shortlisted", "Applied", "Interview", "Offer", "Rejected"]
    confirmed: bool = False
    idempotencyKey: str | None = Field(None, min_length=1, max_length=128)
    notes: str | None = None


class FeedbackCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    opportunityId: str = Field(min_length=1, max_length=160)
    label: Literal["good_match", "irrelevant", "poor_match"]
    reason: str | None = Field(None, max_length=500)
    confirmed: bool = False
    runId: str | None = Field(None, min_length=1, max_length=160)


# ---------------------------------------------------------------------------
# Utility Helpers (Workspace-Scoped; Zero Global Student State)
# ---------------------------------------------------------------------------
def _workspace_profile_id(ws_id: str) -> str:
    return "default" if ws_id == "default" else f"prof_{ws_id[:24]}"


def load_workspace_opportunities(ws_id: str) -> list[dict[str, Any]]:
    """Evaluate benchmark fixtures + workspace-imported listings using that workspace's profile."""
    fixtures = import_csv(
        (REPO_ROOT / "eval" / "labelled_listings.csv").read_text(encoding="utf-8"),
        source_id="benchmark",
    )
    aliases = ["opp-google-sde", "opp-msft-ai", "opp-amazon-fe"]
    fixtures = [
        listing.model_copy(update={"listing_id": aliases[index]}) if index < 3 else listing
        for index, listing in enumerate(fixtures)
    ]
    custom_listings = tracker.list_opportunities(workspace_id=ws_id)
    listings = normalize_dedupe([*custom_listings, *fixtures])

    profile = tracker.get_profile(workspace_id=ws_id) or Profile(
        profile_id=_workspace_profile_id(ws_id), full_name="", email=""
    )
    preference = tracker.get_preference(profile_id=profile.profile_id, workspace_id=ws_id) or Preference(
        profile_id=profile.profile_id
    )
    opportunities = []
    for listing in listings:
        eligibility = check_eligibility(listing, profile, preference)
        risk = check_scam_signals(listing)
        score = score_opportunity(listing, profile, preference)
        factor = score.factor_scores
        opportunities.append({
            "id": listing.listing_id,
            "company": listing.organization,
            "role": listing.title,
            "location": " / ".join(listing.locations),
            "matchScore": round(100 * score.total_score) if score.total_score is not None else 0,
            "eligible": eligibility.verdict.value.upper(),
            "eligibilityReasons": eligibility.reasons,
            "scamSignal": bool(risk.flags),
            "scamReason": risk.verdict_summary,
            "breakdown": {
                "technical": round(100 * (factor["skills"] or 0)),
                "experience": round(100 * (factor["semantic_fit"] or 0)),
                "location": round(100 * (factor["preference_fit"] or 0)),
            },
            "unknownSkills": score.unknown_skills,
            "evidenceCoverage": score.evidence_coverage,
            "missingSkills": score.missing_skills,
            "deadline": listing.deadline or "Unspecified",
            "applyUrl": listing.canonical_url,
            "portalVerified": False,
            "description": listing.description,
            "source": listing.source_id,
            "evidence": score.explanations,
            "listing": listing.model_dump(mode="json"),
        })
    return sorted(
        opportunities,
        key=lambda item: (item["scamSignal"], item["eligible"] != "ELIGIBLE", -item["matchScore"]),
    )


# ---------------------------------------------------------------------------
# API Routes
# ---------------------------------------------------------------------------
@app.get("/api/live")
async def liveness():
    return {"status": "alive", "readiness_verified": False}


@app.get("/api/health")
async def health_check(strict: bool = False):
    from tools.hosted_llm import hosted_provider_status

    db_ok = True
    try:
        tracker.backend.fetchone("SELECT 1 AS ok")
    except (sqlite3.Error, RuntimeError, OSError, ValueError):
        db_ok = False

    db_status = (
        ("neon_postgres_ready" if tracker.backend.dialect == "postgres" else "sqlite_ready")
        if db_ok
        else "unavailable"
    )
    auth_configured = bool(os.getenv("INTERNIQ_BACKEND_API_KEY", "").strip())
    model_provider = hosted_provider_status()
    model_ready = bool(model_provider.get("ready"))
    embedding_ready = bool(getattr(workflow_service, "embedding_model_ready", False))
    inline_worker = os.getenv("INTERNIQ_INLINE_WORKER", "1" if not production_mode() else "0").strip() == "1"
    worker_lease_row = None
    if db_ok:
        try:
            worker_lease_row = tracker.backend.fetchone(
                "SELECT MAX(lease_until) AS lease_until FROM workflow_worker_lease WHERE lease_name LIKE 'worker_heartbeat:%'"
            )
        except (sqlite3.Error, RuntimeError, OSError, ValueError):
            worker_lease_row = None
    worker_until = float((worker_lease_row or {}).get("lease_until") or 0)
    worker_alive = 0 < worker_until - time.time() <= 30
    checkpointer_kind = checkpoint_storage_kind(workflow_service.checkpointer)
    shared_cache = (
        "postgres"
        if bool(os.getenv("INTERNIQ_DATABASE_URL") or os.getenv("DATABASE_URL"))
        else "sqlite"
    )
    if production_mode():
        ready = (
            db_ok
            and auth_configured
            and model_ready
            and embedding_ready
            and worker_alive
            and checkpointer_kind != "in_memory"
        )
    else:
        ready = db_ok and embedding_ready and worker_alive

    payload = {
        "status": "healthy" if ready else "degraded",
        "ready": ready,
        "runtime_mode": "production" if production_mode() else "development",
        "timestamp": datetime.now(UTC).isoformat(),
        "database": db_status,
        "database_ok": db_ok,
        "agent_runtime": "langgraph_active",
        "checkpointer": checkpointer_kind,
        "auth_configured": auth_configured,
        "model_ready": model_ready,
        "readiness_scope": "runtime_and_configuration",
        "hosted_model_access_verified": False,
        "model_provider": model_provider,
        "embedding_ready": embedding_ready,
        "inline_worker": inline_worker,
        "worker_alive": worker_alive,
        "shared_cache_backend": shared_cache,
    }
    if strict and not ready:
        return JSONResponse(payload, status_code=503)
    return payload


@app.get("/api/ops/metrics", dependencies=[Depends(_verify_service_key)])
async def ops_metrics():
    """Return PII-free operational queue, lease, quota, and HTTP telemetry."""
    jobs_by_status: dict[str, int] = {}
    lease_ttl = 0.0
    quota_total = 0
    try:
        for row in tracker.backend.fetchall(
            "SELECT status, COUNT(*) AS cnt FROM workflow_jobs GROUP BY status"
        ):
            jobs_by_status[str(row["status"])] = int(row["cnt"])
        lease = tracker.backend.fetchone(
            "SELECT lease_until FROM workflow_worker_lease WHERE lease_name='graph_writer'"
        )
        if lease:
            lease_ttl = max(0.0, float(lease["lease_until"]) - time.time())
        q = tracker.backend.fetchone("SELECT COALESCE(SUM(used), 0) AS total FROM service_quotas")
        if q:
            quota_total = int(q["total"])
    except (sqlite3.Error, RuntimeError, OSError, ValueError) as exc:
        logger.debug("Metrics query skipped: %s", type(exc).__name__)
    with _telemetry_lock:
        req_count = _telemetry["requests_total"]
        err_count = _telemetry["server_errors"]
        avg_ms = (_telemetry["total_latency_ms"] / req_count) if req_count else 0.0
    return {
        "timestamp": datetime.now(UTC).isoformat(),
        "database_dialect": tracker.backend.dialect,
        "jobs_by_status": jobs_by_status,
        "worker_lease_ttl_seconds": round(lease_ttl, 2),
        "quota_reservations_total": quota_total,
        "http_requests_total": req_count,
        "http_server_errors": err_count,
        "http_avg_latency_ms": round(avg_ms, 2),
    }


@app.post("/api/profile/upload", dependencies=[Depends(require_service_auth)])
async def upload_resume(request: Request, file: UploadFile = File(...), hosted_processing_consent: bool = Form(False)):
    """Parses PDF or DOCX resume using tools.parser and persists under the active workspace."""
    ws_id = extract_workspace_id(request)
    filename = file.filename or "resume.pdf"
    ext = Path(filename).suffix.lower()
    if ext not in [".pdf", ".docx"]:
        raise HTTPException(
            status_code=400, detail="Invalid format. Please upload .pdf or .docx resume."
        )

    content = await file.read(5 * 1024 * 1024 + 1)
    if len(content) > 5 * 1024 * 1024:
        raise HTTPException(
            status_code=400, detail="File size exceeds maximum 5MB threshold."
        )

    try:
        extraction_metadata = {"backend": "document_text_rules", "requires_confirmation": True}
        extraction_warnings = []
        field_evidence = {}
        if hosted_processing_consent and (production_mode() or configured_provider() in HOSTED_PROVIDERS):
            from tools.resume_intelligence import extract_profile_ai
            extraction = None
            try:
                extraction = await run_in_threadpool(extract_profile_ai, content, filename,
                    _workspace_profile_id(ws_id), consent_to_hosted_processing=hosted_processing_consent)
            except ModelFailure as failure:
                # Consent and document processing boundaries still apply. Only
                # recover model failures using independently extracted document text.
                recoverable = {
                    "model_rate_limited", "model_provider_unavailable",
                    "model_transport_or_schema_failure", "model_refused_or_incomplete",
                    "resume_evidence_mismatch", "resume_numeric_evidence_invalid",
                    "resume_academic_evidence_invalid",
                }
                if str(failure) not in recoverable:
                    raise
                try:
                    profile_obj = await run_in_threadpool(
                        parse_profile, content, filename, profile_id=_workspace_profile_id(ws_id))
                    if not (profile_obj.skills or profile_obj.education or profile_obj.full_name):
                        raise ValueError("No usable document fields")
                except Exception:
                    raise failure from None
                extraction_metadata = {
                    "backend": "document_text_rules", "fallback": True,
                    "requires_confirmation": True, "reason": str(failure),
                }
                extraction_warnings = [
                    "AI extraction could not finish reliably. Fields were extracted from document text instead. "
                    "Review your name, education, skills and projects, and fill any missing fields before confirming."
                ]
            if extraction is not None:
                profile_obj = extraction.profile
                extraction_metadata = extraction.metadata
                extraction_warnings = extraction.warnings
            if extraction is not None and extraction.evidence.education:
                extracted_education = extraction.evidence.education[0]
                for field, source_field in {"institution": "institution", "degree": "degree", "branch": "branch", "graduationYear": "graduation_year", "gpa": "gpa", "gpaScale": "grading_scale"}.items():
                    value = getattr(extracted_education, source_field)
                    if value.quote:
                        field_evidence[field] = {"snippet": value.quote, "confidence": "medium"}
        else:
            profile_obj = await run_in_threadpool(parse_profile, content, filename, profile_id=_workspace_profile_id(ws_id))
        if not (profile_obj.full_name or profile_obj.education or profile_obj.skills or profile_obj.projects or profile_obj.experience):
            raise ModelFailure("resume_text_unavailable_ocr_required")
        tracker.save_profile(profile_obj, workspace_id=ws_id)
        if tracker.get_preference(profile_id=profile_obj.profile_id, workspace_id=ws_id) is None:
            tracker.save_preference(
                Preference(
                    profile_id=profile_obj.profile_id,
                    target_roles=[],
                    locations=[],
                    work_modes=[],
                ),
                workspace_id=ws_id,
            )
        edu = profile_obj.education[0] if profile_obj.education else None
        parsed_data = {
            "name": profile_obj.full_name,
            "email": profile_obj.email,
            "degree": edu.degree if edu else "",
            "institution": edu.institution if edu else "",
            "branch": edu.branch if edu and edu.branch else "",
            "graduationYear": edu.graduation_year if edu else None,
            "gpa": edu.cgpa if edu else None,
            "gpaScale": edu.max_cgpa if edu else None,
            "skills": profile_obj.skills,
            "projects": [f"{p.title}: {p.description}".strip(": ") for p in profile_obj.projects],
            "experience": [" | ".join(value for value in [entry.organization, entry.role, entry.period, entry.description] if value) for entry in profile_obj.experience],
            "rolesPreference": [],
            "locationsPreference": [],
            "extractionMetadata": extraction_metadata,
            "extractionWarnings": extraction_warnings,
            "fieldEvidence": field_evidence,
            "resumeParsed": True,
            "profileConfirmed": False,
            "rawFilename": filename,
            "factsCount": len(profile_obj.confirmed_facts),
            "factsConfirmedByUser": all(f.confirmed_by_user for f in profile_obj.confirmed_facts) if profile_obj.confirmed_facts else False,
        }
        return JSONResponse(content=parsed_data)
    except ModelFailure as exc:
        reason = str(exc)
        messages = {
            "hosted_resume_processing_consent_required": "Hosted resume processing requires explicit student consent.",
            "model_transport_or_schema_failure": "The AI response could not be read or validated. Please retry.",
            "model_refused_or_incomplete": "The AI response was incomplete. Please retry.",
            "resume_numeric_evidence_invalid": "An academic number could not be verified from the document.",
            "resume_academic_evidence_invalid": "Academic fields need manual review.",
            "model_rate_limited": "The AI provider is rate limited. Please retry shortly. No profile was saved.",
            "model_provider_unavailable": "The AI provider is temporarily unavailable. Please retry. No profile was saved.",
            "resume_evidence_mismatch": "The extracted fields did not match the document evidence. Retry or enter confirmed profile fields manually. No profile was saved.",
            "resume_text_unavailable_ocr_required": "The document has no readable text. Upload a text-based PDF or DOCX.",
        }
        code = reason if reason in messages else "model_failure"
        logger.warning("AI resume extraction stopped: %s", code, extra={"event_code": "resume_extraction_failed", "failure_code": code})
        return JSONResponse(status_code=422 if code == "hosted_resume_processing_consent_required" else 503,
            content={"error_code": code, "detail": messages.get(code, "AI resume extraction is unavailable or could not verify document evidence. No inferred profile was saved.")})
    except Exception as exc:
        raise HTTPException(
            status_code=422, detail="Resume could not be parsed. Upload a readable PDF or DOCX."
        ) from exc


@app.post("/api/sources/ingest", dependencies=[Depends(require_service_auth)])
async def ingest_source(request: Request, payload: IngestRequest):
    """Validates user-submitted URLs or CSV text and persists into workspace storage."""
    ws_id = extract_workspace_id(request)

    if payload.url:
        is_safe, reason = validate_safe_url(payload.url)
        if not is_safe:
            raise HTTPException(
                status_code=400,
                detail=f"URL rejected by security guardrail: {reason}",
            )
        listing = Listing(
            listing_id=str(uuid4()),
            source_id="url",
            source_record_id=payload.url,
            canonical_url=payload.url,
            title="Imported opportunity",
            organization="",
            description="",
        )
        tracker.save_opportunity(listing, workspace_id=ws_id)
        return {"status": "success", "message": "URL stored. Employer metadata and eligibility require review."}

    if payload.csv_text:
        if len(payload.csv_text.encode("utf-8")) > 512_000:
            raise HTTPException(413, "CSV exceeds 512 KB")
        try:
            listings = import_csv(payload.csv_text)
        except (ValueError, TypeError) as exc:
            raise HTTPException(422, "CSV could not be parsed") from exc
        if not listings or len(listings) > 200:
            raise HTTPException(422, "CSV must contain between 1 and 200 listings")
        for item in listings:
            tracker.save_opportunity(item, workspace_id=ws_id)
        return {"status": "success", "count": len(listings), "message": "CSV records imported."}

    return {"status": "noop", "message": "No input provided"}


@app.get("/api/opportunities", dependencies=[Depends(require_service_auth)])
async def get_opportunities(request: Request):
    """Returns vetted and ranked internship opportunities for the current workspace."""
    ws_id = extract_workspace_id(request)
    opps = load_workspace_opportunities(ws_id)
    return JSONResponse(content=opps)


def _draft_context(opp_id: str, ws_id: str) -> tuple[Listing, Profile]:
    target = next(
        (item for item in load_workspace_opportunities(ws_id) if item["id"] == opp_id),
        None,
    )
    if target is None:
        raise HTTPException(status_code=404, detail="Opportunity not found")
    profile = tracker.get_profile(workspace_id=ws_id)
    if profile is None:
        raise HTTPException(status_code=409, detail="Upload a resume before generating an application packet")
    listing = Listing.model_validate(target["listing"])
    return listing, profile


@app.get("/api/drafts/{opp_id}", dependencies=[Depends(require_service_auth)])
async def get_draft(opp_id: str, request: Request):
    """Generate/load and audit assertions against the workspace's persisted profile."""
    ws_id = extract_workspace_id(request)
    listing, profile = _draft_context(opp_id, ws_id)
    draft = tracker.get_draft_for_opportunity(opp_id, workspace_id=ws_id)
    if draft is None:
        draft = generate_application_draft(listing, profile)
        tracker.save_draft(draft, workspace_id=ws_id)
    return {
        "opportunityId": opp_id,
        "version": draft.version,
        "tailoredBullets": draft.tailored_resume_bullets,
        "coverLetter": draft.cover_letter,
        "generationMetadata": draft.generation_metadata,
        "profileFactsVerified": draft.is_fully_grounded,
        "unsupportedClaimCount": draft.unsupported_claim_count,
        "approved": draft.approved_at is not None,
    }


@app.put("/api/drafts/{opp_id}", dependencies=[Depends(require_service_auth)])
async def update_draft(opp_id: str, payload: DraftUpdateRequest, request: Request):
    """Audit edited assertions before allowing approval, then persist draft and approval in DB."""
    ws_id = extract_workspace_id(request)
    listing, profile = _draft_context(opp_id, ws_id)
    previous = tracker.get_draft_for_opportunity(opp_id, workspace_id=ws_id) or generate_application_draft(listing, profile)
    now = datetime.utcnow()
    edited = previous.model_copy(
        deep=True,
        update={
            "tailored_resume_bullets": payload.tailoredBullets,
            "cover_letter": payload.coverLetter,
            "version": previous.version + 1,
            "approved_at": now if payload.approved else None,
        },
    )
    ClaimVerifier(profile, listing).audit_draft(edited)
    if payload.approved and not edited.is_fully_grounded:
        raise HTTPException(status_code=422, detail="Approval requires profile-grounded claims")

    tracker.save_opportunity(listing, workspace_id=ws_id)
    tracker.save_draft(edited, workspace_id=ws_id)
    if payload.approved:
        tracker.save_approval(
            Approval(
                run_id=f"draft_{edited.draft_id}",
                opportunity_id=opp_id,
                action="save_draft",
                user_decision=UserDecision.APPROVE,
                decided_at=now,
                approval_token=f"tok_{uuid4().hex[:12]}",
            ),
            workspace_id=ws_id,
        )
    return {
        "opportunityId": opp_id,
        "version": edited.version,
        "status": "saved",
        "approved": payload.approved,
        "profileFactsVerified": edited.is_fully_grounded,
        "unsupportedClaimCount": edited.unsupported_claim_count,
        "updatedAt": now.isoformat(),
    }


@app.get("/api/tracker/events", dependencies=[Depends(require_service_auth)])
async def list_tracker_events(request: Request):
    """Lists tracked application statuses from workspace persistence."""
    ws_id = extract_workspace_id(request)
    items = []
    for event in tracker.get_events(workspace_id=ws_id):
        listing = tracker.get_opportunity(event["opportunity_id"], workspace_id=ws_id)
        items.append({
            "id": event["event_id"],
            "opportunityId": event["opportunity_id"],
            "company": listing.organization if listing else "",
            "role": listing.title if listing else "",
            "status": event["event_type"].title(),
            "timestamp": event["event_time"],
            "notes": event["notes"],
        })
    return items


@app.post("/api/tracker/events", dependencies=[Depends(require_service_auth)])
async def record_tracker_event(payload: TrackerCreateRequest, request: Request):
    """Persist an explicitly confirmed event atomically through the authoritative tracker."""
    ws_id = extract_workspace_id(request)
    if not payload.confirmed:
        raise HTTPException(422, "Student confirmation is required")
    event_id = str(uuid4())
    key = payload.idempotencyKey or event_id
    fallback_listing = None
    if tracker.get_opportunity(payload.opportunityId, workspace_id=ws_id) is None:
        fallback_listing = Listing(
            listing_id=payload.opportunityId,
            source_id="student",
            source_record_id=payload.opportunityId,
            canonical_url="",
            title=payload.role,
            organization=payload.company,
            description="",
        )
    try:
        tracker.record_authoritative_event(
            event=TrackerEvent(
                event_id=event_id,
                opportunity_id=payload.opportunityId,
                event_type=TrackerEventType(payload.status.lower()),
                user_confirmed=True,
                idempotency_key=key,
                notes=payload.notes,
            ),
            workspace_id=ws_id,
            listing=fallback_listing,
        )
    except PermissionError as exc:
        raise HTTPException(403, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc

    recorded = next(
        (item for item in await list_tracker_events(request) if item["opportunityId"] == payload.opportunityId),
        None,
    )
    if recorded is None:
        raise HTTPException(500, "Event recorded but could not be reloaded")
    return recorded


async def require_feedback_opportunity(workspace_id: str, opportunity_id: str, run_id: str | None):
    if tracker.get_opportunity(opportunity_id, workspace_id=workspace_id) is not None:
        return
    # Discovered roles live in the owned durable run before packet approval.
    # Do not require an approval/tracker write merely to assess relevance.
    if run_id:
        run = await workflow_service._resolve_run(run_id, workspace_id)
        snapshot = await workflow_service.graph.aget_state(run["config"])
        for listing in (snapshot.values or {}).get("listings", []):
            identifier = listing.get("listing_id") if isinstance(listing, dict) else listing.listing_id
            if identifier == opportunity_id:
                return
    raise HTTPException(404, "Opportunity is unavailable in this workspace")


@app.post("/api/feedback", dependencies=[Depends(require_service_auth)])
async def create_feedback(payload: FeedbackCreateRequest, request: Request):
    ws_id = extract_workspace_id(request)
    if not payload.confirmed:
        raise HTTPException(422, "Confirm your feedback before saving it")
    await require_feedback_opportunity(ws_id, payload.opportunityId, payload.runId)
    from tools.quotas import RequestQuota
    if not RequestQuota(tracker.backend).reserve(ws_id, "ranking_feedback", 30):
        raise HTTPException(429, "Feedback limit reached. Try again later.")
    fb_id = tracker.save_feedback(
        payload.opportunityId, payload.label, payload.reason, workspace_id=ws_id
    )
    return {"id": fb_id, "opportunityId": payload.opportunityId, "label": payload.label,
            "reason": payload.reason}


@app.get("/api/feedback", dependencies=[Depends(require_service_auth)])
async def latest_feedback(request: Request, opportunity_id: str = Query(min_length=1, max_length=160),
                          run_id: str | None = Query(None, min_length=1, max_length=160)):
    ws_id = extract_workspace_id(request)
    await require_feedback_opportunity(ws_id, opportunity_id, run_id)
    row = tracker.backend.fetchone(
        "SELECT feedback_id, label, reason FROM feedback WHERE workspace_id=? AND opportunity_id=? "
        "ORDER BY created_at DESC, feedback_id DESC LIMIT 1", (ws_id, opportunity_id))
    return None if row is None else {"id": row["feedback_id"], "opportunityId": opportunity_id,
                                    "label": row["label"], "reason": row["reason"]}


@app.get("/api/workspace/export", dependencies=[Depends(require_service_auth)])
async def export_workspace(request: Request):
    ws_id = extract_workspace_id(request)
    return tracker.export_all_user_data(workspace_id=ws_id)


@app.delete("/api/workspaces/{workspace_id}", dependencies=[Depends(require_service_auth)])
async def delete_workspace(workspace_id: str):
    """Deletes workspace persistence rows, LangGraph checkpoints, and FAISS embeddings."""
    deleted_runs = await workflow_service.purge_workspace(workspace_id)
    receipt = tracker.delete_workspace_with_receipt(workspace_id=workspace_id)
    return {
        "status": "deleted",
        "workspaceId": workspace_id,
        "deletedRuns": deleted_runs,
        "deletionReceipt": receipt,
    }


@app.delete("/api/profile/data", dependencies=[Depends(require_service_auth)])
async def wipe_profile_data(request: Request):
    """Deletes application-managed workspace checkpoints, vectors and database rows."""
    ws_id = extract_workspace_id(request)
    deleted_runs = await workflow_service.purge_workspace(ws_id)
    receipt = tracker.delete_workspace_with_receipt(workspace_id=ws_id)
    return {
        "status": "deleted",
        "workspaceId": ws_id,
        "deletedRuns": deleted_runs,
        "deletionReceipt": receipt,
        "message": "Application-managed workspace data deleted. External copies and separately managed backups are not covered by this receipt.",
    }


# ---------------------------------------------------------------------------
# Static Web App Hosting
# ---------------------------------------------------------------------------
web_dist = REPO_ROOT / "web" / "dist"
if web_dist.exists():
    app.mount("/", StaticFiles(directory=str(web_dist), html=True), name="static")

if __name__ == "__main__":
    import uvicorn

    uvicorn.run("backend.main:app", host="0.0.0.0", port=int(os.getenv("PORT", "8000")), reload=False)
