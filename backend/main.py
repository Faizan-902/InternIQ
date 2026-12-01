import hmac
import os
import sys
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Literal, Optional
from uuid import uuid4

from fastapi import Depends, FastAPI, File, HTTPException, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

# Ensure repo root is on sys.path
REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from agent.verifier import ClaimVerifier
from backend.portal_ranking import router as portal_ranking_router
from backend.workflows import WorkflowService, extract_workspace_id
from tools.docgen import generate_configured_application_draft as generate_application_draft
from tools.eligibility import check_eligibility
from tools.fetchers import import_csv, normalize_dedupe
from tools.fetchers.url_safety import validate_safe_url
from tools.parser import parse_profile
from tools.ranker import score_opportunity
from tools.scam_check import check_scam_signals
from tools.schemas import (
    ApplicationDraft,
    Listing,
    Preference,
    Profile,
    TrackerEvent,
    TrackerEventType,
)
from tools.tracker import ApplicationTracker


def require_service_auth(request: Request) -> None:
    """Enforces authenticated service-to-service access when configured or in production."""
    configured_key = os.getenv("INTERNIQ_BACKEND_API_KEY", "").strip()
    env = os.getenv("ENV", "development").strip().lower()
    if not configured_key:
        if env == "production":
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


app = FastAPI(
    title="InternIQ API",
    description="Flagship Agentic Internship & Verification Intelligence Platform",
    version="1.0.0",
)

app.include_router(portal_ranking_router, dependencies=[Depends(require_service_auth)])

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

# Persistent SQLite tracker & durable LangGraph workflow service
DB_PATH = Path(os.getenv("SQLITE_DB_PATH", str(REPO_ROOT / "interniq_app.db")))
tracker = ApplicationTracker(db_path=str(DB_PATH))
workflow_service = WorkflowService(
    tracker,
    auth_dependency=Depends(require_service_auth),
)
app.include_router(workflow_service.router)

# Legacy module-level aliases kept for existing "default" workspace unit tests;
# per-workspace requests via X-InternIQ-Workspace are isolated inside WORKSPACES.
CURRENT_PROFILE: Optional[Dict[str, Any]] = None
CURRENT_PROFILE_MODEL: Profile | None = None
DRAFTS: dict[str, ApplicationDraft] = {}
DRAFT_APPROVALS: dict[str, bool] = {}
CUSTOM_OPPORTUNITIES: list[Listing] = []
WORKSPACES: dict[str, dict[str, Any]] = {}


def _get_workspace_session(workspace_id: str) -> dict[str, Any]:
    if workspace_id not in WORKSPACES:
        WORKSPACES[workspace_id] = {
            "profile_data": None,
            "profile_model": None,
            "drafts": {},
            "draft_approvals": {},
            "custom_opportunities": [],
        }
    return WORKSPACES[workspace_id]


# ---------------------------------------------------------------------------
# Schemas
# ---------------------------------------------------------------------------
class IngestRequest(BaseModel):
    url: Optional[str] = None
    csv_text: Optional[str] = None


class DraftUpdateRequest(BaseModel):
    tailoredBullets: List[str]
    coverLetter: str
    approved: bool = False


class TrackerCreateRequest(BaseModel):
    opportunityId: str
    company: str
    role: str
    status: Literal["Saved", "Shortlisted", "Applied", "Interview", "Offer", "Rejected"]
    confirmed: bool = False
    idempotencyKey: str | None = Field(None, min_length=1, max_length=128)
    notes: Optional[str] = None


# ---------------------------------------------------------------------------
# Utility Helpers
# ---------------------------------------------------------------------------
def load_default_opportunities(workspace_id: str = "default") -> list[dict[str, Any]]:
    """Evaluate the labelled demonstration corpus using workspace profile facts."""
    fixtures = import_csv(
        (REPO_ROOT / "eval" / "labelled_listings.csv").read_text(encoding="utf-8"),
        source_id="benchmark",
    )
    aliases = ["opp-google-sde", "opp-msft-ai", "opp-amazon-fe"]
    fixtures = [
        listing.model_copy(update={"listing_id": aliases[index]}) if index < 3 else listing
        for index, listing in enumerate(fixtures)
    ]
    if workspace_id == "default":
        custom = CUSTOM_OPPORTUNITIES
        profile = CURRENT_PROFILE_MODEL or Profile(profile_id="unconfigured", full_name="", email="")
    else:
        session = _get_workspace_session(workspace_id)
        custom = session["custom_opportunities"]
        profile = session["profile_model"] or Profile(profile_id=f"unconfigured-{workspace_id}", full_name="", email="")

    listings = normalize_dedupe([*fixtures, *custom])
    preference = Preference(profile_id=profile.profile_id)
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
@app.get("/api/health")
async def health_check():
    return {
        "status": "healthy",
        "timestamp": datetime.utcnow().isoformat(),
        "database": "sqlite_ready",
        "agent_runtime": "langgraph_active",
        "checkpointer": "sqlite_durable" if workflow_service.checkpointer is not None else "in_memory",
        "auth_configured": bool(os.getenv("INTERNIQ_BACKEND_API_KEY", "").strip()),
    }


@app.post("/api/profile/upload", dependencies=[Depends(require_service_auth)])
async def upload_resume(request: Request, file: UploadFile = File(...)):
    """Parses PDF or DOCX resume using tools.parser and returns structured profile."""
    global CURRENT_PROFILE, CURRENT_PROFILE_MODEL
    workspace_id = extract_workspace_id(request)

    filename = file.filename or "resume.pdf"
    ext = Path(filename).suffix.lower()
    if ext not in [".pdf", ".docx"]:
        raise HTTPException(
            status_code=400, detail="Invalid format. Please upload .pdf or .docx resume."
        )

    content = await file.read()
    if len(content) > 5 * 1024 * 1024:
        raise HTTPException(
            status_code=400, detail="File size exceeds maximum 5MB threshold."
        )

    try:
        profile_obj = parse_profile(content, filename)
        edu = profile_obj.education[0] if profile_obj.education else None
        parsed_data = {
            "name": profile_obj.full_name,
            "email": profile_obj.email,
            "degree": edu.degree if edu else "",
            "branch": edu.branch if edu and edu.branch else "",
            "graduationYear": edu.graduation_year if edu else None,
            "gpa": edu.cgpa if edu else None,
            "gpaScale": edu.max_cgpa if edu else 10.0,
            "skills": profile_obj.skills,
            "projects": [f"{p.title}: {p.description}".strip(": ") for p in profile_obj.projects],
            "rolesPreference": ["SDE Intern", "AI / ML Intern"],
            "locationsPreference": ["Bengaluru", "Remote"],
            "resumeParsed": True,
            "profileConfirmed": False,
            "rawFilename": filename,
            "factsCount": len(profile_obj.confirmed_facts),
        }
        if workspace_id == "default":
            CURRENT_PROFILE_MODEL = profile_obj
            DRAFTS.clear()
            DRAFT_APPROVALS.clear()
            CURRENT_PROFILE = parsed_data
        else:
            session = _get_workspace_session(workspace_id)
            session["profile_model"] = profile_obj
            session["drafts"].clear()
            session["draft_approvals"].clear()
            session["profile_data"] = parsed_data
        return JSONResponse(content=parsed_data)
    except Exception as exc:
        raise HTTPException(
            status_code=422, detail="Resume could not be parsed. Upload a readable PDF or DOCX."
        ) from exc


@app.post("/api/sources/ingest", dependencies=[Depends(require_service_auth)])
async def ingest_source(payload: IngestRequest, request: Request):
    """Validates user-submitted URLs or CSV text scoped to workspace."""
    workspace_id = extract_workspace_id(request)
    target_custom = (
        CUSTOM_OPPORTUNITIES
        if workspace_id == "default"
        else _get_workspace_session(workspace_id)["custom_opportunities"]
    )

    if payload.url:
        is_safe, reason = validate_safe_url(payload.url)
        if not is_safe:
            raise HTTPException(
                status_code=400,
                detail=f"URL rejected by security guardrail: {reason}",
            )
        target_custom.append(
            Listing(
                listing_id=str(uuid4()),
                source_id="url",
                source_record_id=payload.url,
                canonical_url=payload.url,
                title="Imported opportunity",
                organization="",
                description="",
            )
        )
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
        target_custom[:] = normalize_dedupe([*target_custom, *listings])
        return {"status": "success", "count": len(listings), "message": "CSV records imported."}

    return {"status": "noop", "message": "No input provided"}


@app.get("/api/opportunities", dependencies=[Depends(require_service_auth)])
async def get_opportunities(request: Request):
    """Returns vetted and ranked internship opportunities."""
    workspace_id = extract_workspace_id(request)
    opps = load_default_opportunities(workspace_id=workspace_id)
    return JSONResponse(content=opps)


def draft_context(opp_id: str, workspace_id: str = "default") -> tuple[Listing, Profile, dict, dict]:
    target = next((item for item in load_default_opportunities(workspace_id=workspace_id) if item["id"] == opp_id), None)
    if target is None:
        raise HTTPException(status_code=404, detail="Opportunity not found")
    if workspace_id == "default":
        profile = CURRENT_PROFILE_MODEL
        drafts = DRAFTS
        approvals = DRAFT_APPROVALS
    else:
        session = _get_workspace_session(workspace_id)
        profile = session["profile_model"]
        drafts = session["drafts"]
        approvals = session["draft_approvals"]

    if profile is None:
        raise HTTPException(status_code=409, detail="Upload a resume before generating an application packet")
    listing = Listing.model_validate(target["listing"])
    return listing, profile, drafts, approvals


@app.get("/api/drafts/{opp_id}", dependencies=[Depends(require_service_auth)])
async def get_draft(opp_id: str, request: Request):
    """Generate and audit assertions against the uploaded profile."""
    workspace_id = extract_workspace_id(request)
    listing, profile, drafts, approvals = draft_context(opp_id, workspace_id=workspace_id)
    draft = drafts.get(opp_id) or generate_application_draft(listing, profile)
    drafts[opp_id] = draft
    return {
        "opportunityId": opp_id,
        "version": draft.version,
        "tailoredBullets": draft.tailored_resume_bullets,
        "coverLetter": draft.cover_letter,
        "generationMetadata": draft.generation_metadata,
        "profileFactsVerified": draft.is_fully_grounded,
        "unsupportedClaimCount": draft.unsupported_claim_count,
        "approved": approvals.get(opp_id, False),
    }


@app.put("/api/drafts/{opp_id}", dependencies=[Depends(require_service_auth)])
async def update_draft(opp_id: str, payload: DraftUpdateRequest, request: Request):
    """Audit edited assertions before allowing approval, then retain the draft."""
    workspace_id = extract_workspace_id(request)
    listing, profile, drafts, approvals = draft_context(opp_id, workspace_id=workspace_id)
    previous = drafts.get(opp_id) or generate_application_draft(listing, profile)
    edited = previous.model_copy(
        deep=True,
        update={
            "tailored_resume_bullets": payload.tailoredBullets,
            "cover_letter": payload.coverLetter,
            "version": previous.version + 1,
        },
    )
    ClaimVerifier(profile, listing).audit_draft(edited)
    if payload.approved and not edited.is_fully_grounded:
        raise HTTPException(status_code=422, detail="Approval requires profile-grounded claims")
    drafts[opp_id] = edited
    approvals[opp_id] = payload.approved
    return {
        "opportunityId": opp_id,
        "version": edited.version,
        "status": "saved",
        "approved": payload.approved,
        "profileFactsVerified": edited.is_fully_grounded,
        "unsupportedClaimCount": edited.unsupported_claim_count,
        "updatedAt": datetime.utcnow().isoformat(),
    }


@app.get("/api/tracker/events", dependencies=[Depends(require_service_auth)])
async def list_tracker_events():
    """Lists tracked application statuses from SQLite."""
    items = []
    for event in tracker.get_events():
        listing = tracker.get_opportunity(event["opportunity_id"])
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
async def record_tracker_event(payload: TrackerCreateRequest):
    """Persist an explicitly confirmed event through the idempotent tracker."""
    if not payload.confirmed:
        raise HTTPException(422, "Student confirmation is required")
    event_id = str(uuid4())
    key = payload.idempotencyKey or event_id
    existing = next((event for event in tracker.get_events() if event["idempotency_key"] == key), None)
    if existing:
        if existing["opportunity_id"] != payload.opportunityId or existing["event_type"] != payload.status.lower():
            raise HTTPException(409, "Idempotency key is already used for another event")
        return next(item for item in await list_tracker_events() if item["id"] == existing["event_id"])
    if tracker.get_opportunity(payload.opportunityId) is None:
        tracker.save_opportunity(
            Listing(
                listing_id=payload.opportunityId,
                source_id="student",
                source_record_id=payload.opportunityId,
                canonical_url="",
                title=payload.role,
                organization=payload.company,
                description="",
            )
        )
    tracker.record_event(
        TrackerEvent(
            event_id=event_id,
            opportunity_id=payload.opportunityId,
            event_type=TrackerEventType(payload.status.lower()),
            user_confirmed=True,
            idempotency_key=key,
            notes=payload.notes,
        )
    )
    return next(item for item in await list_tracker_events() if item["id"] == event_id)


@app.delete("/api/workspaces/{workspace_id}", dependencies=[Depends(require_service_auth)])
async def delete_workspace(workspace_id: str):
    """Deletes workspace session state, LangGraph checkpoints, and FAISS embeddings."""
    deleted_runs = await workflow_service.purge_workspace(workspace_id)
    WORKSPACES.pop(workspace_id, None)
    if workspace_id == "default":
        global CURRENT_PROFILE, CURRENT_PROFILE_MODEL
        CURRENT_PROFILE = None
        CURRENT_PROFILE_MODEL = None
        DRAFTS.clear()
        DRAFT_APPROVALS.clear()
        CUSTOM_OPPORTUNITIES.clear()
        tracker.delete_all_user_data()
    return {
        "status": "deleted",
        "workspaceId": workspace_id,
        "deletedRuns": deleted_runs,
    }


@app.delete("/api/profile/data", dependencies=[Depends(require_service_auth)])
async def wipe_profile_data(request: Request):
    """DPDP compliance: wipes workspace checkpoints, FAISS vectors, and SQLite data."""
    global CURRENT_PROFILE, CURRENT_PROFILE_MODEL
    workspace_id = extract_workspace_id(request)
    deleted_runs = await workflow_service.purge_workspace(workspace_id)
    WORKSPACES.pop(workspace_id, None)
    if workspace_id == "default":
        tracker.delete_all_user_data()
        CURRENT_PROFILE = None
        CURRENT_PROFILE_MODEL = None
        DRAFTS.clear()
        DRAFT_APPROVALS.clear()
        CUSTOM_OPPORTUNITIES.clear()
    return {
        "status": "deleted",
        "workspaceId": workspace_id,
        "deletedRuns": deleted_runs,
        "message": "All student profile data wiped successfully in compliance with DPDP regulations.",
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
