import sys
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Literal
from uuid import uuid4

from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

# Ensure repo root is on sys.path
REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from agent.verifier import ClaimVerifier
from agent.pipeline import build_application_graph
from backend.portal_ranking import router as portal_ranking_router
from backend.workflows import WorkflowService
from tools.docgen import generate_configured_application_draft as generate_application_draft
from tools.eligibility import check_eligibility
from tools.fetchers import import_csv, normalize_dedupe
from tools.fetchers.url_safety import validate_safe_url
from tools.parser import parse_profile
from tools.ranker import score_opportunity
from tools.scam_check import check_scam_signals
from tools.schemas import ApplicationDraft, Listing, Preference, Profile, TrackerEvent, TrackerEventType
from tools.tracker import ApplicationTracker

app = FastAPI(
    title="InternIQ API",
    description="Flagship Agentic Internship & Verification Intelligence Platform",
    version="1.0.0",
)

app.include_router(portal_ranking_router)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Persistent SQLite tracker instance
DB_PATH = REPO_ROOT / "interniq_app.db"
tracker = ApplicationTracker(db_path=str(DB_PATH))
workflow_service = WorkflowService(tracker)
app.include_router(workflow_service.router)

# In-memory storage for active session
CURRENT_PROFILE: Optional[Dict[str, Any]] = None
CURRENT_PROFILE_MODEL: Profile | None = None
DRAFTS: dict[str, ApplicationDraft] = {}
DRAFT_APPROVALS: dict[str, bool] = {}
CUSTOM_OPPORTUNITIES: list[Listing] = []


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
def load_default_opportunities() -> list[dict[str, Any]]:
    """Evaluate the labelled demonstration corpus using available profile facts."""
    fixtures = import_csv((REPO_ROOT / "eval" / "labelled_listings.csv").read_text(encoding="utf-8"), source_id="benchmark")
    # Preserve existing client identifiers for the first three demonstration roles.
    aliases = ["opp-google-sde", "opp-msft-ai", "opp-amazon-fe"]
    fixtures = [listing.model_copy(update={"listing_id": aliases[index]}) if index < 3 else listing for index, listing in enumerate(fixtures)]
    listings = normalize_dedupe([*fixtures, *CUSTOM_OPPORTUNITIES])
    profile = CURRENT_PROFILE_MODEL or Profile(profile_id="unconfigured", full_name="", email="")
    preference = Preference(profile_id=profile.profile_id)
    opportunities = []
    for listing in listings:
        eligibility = check_eligibility(listing, profile, preference)
        risk = check_scam_signals(listing)
        score = score_opportunity(listing, profile, preference)
        factor = score.factor_scores
        opportunities.append({
            "id": listing.listing_id, "company": listing.organization, "role": listing.title,
            "location": " / ".join(listing.locations),
            "matchScore": round(100 * score.total_score) if score.total_score is not None else 0,
            "eligible": eligibility.verdict.value.upper(), "eligibilityReasons": eligibility.reasons,
            "scamSignal": bool(risk.flags), "scamReason": risk.verdict_summary,
            "breakdown": {
                "technical": round(100 * (factor["skills"] or 0)),
                "experience": round(100 * (factor["semantic_fit"] or 0)),
                "location": round(100 * (factor["preference_fit"] or 0)),
            },
            "unknownSkills": score.unknown_skills, "evidenceCoverage": score.evidence_coverage,
            "missingSkills": score.missing_skills, "deadline": listing.deadline or "Unspecified",
            "applyUrl": listing.canonical_url, "portalVerified": False,
            "description": listing.description, "source": listing.source_id,
            "evidence": score.explanations, "listing": listing.model_dump(mode="json"),
        })
    return sorted(opportunities, key=lambda item: (item["scamSignal"], item["eligible"] != "ELIGIBLE", -item["matchScore"]))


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
    }


@app.post("/api/profile/upload")
async def upload_resume(file: UploadFile = File(...)):
    """Parses PDF or DOCX resume using tools.parser and returns structured profile."""
    global CURRENT_PROFILE, CURRENT_PROFILE_MODEL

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
            "degree": (
                edu.degree if edu else ""
            ),
            "graduationYear": (
                edu.graduation_year if edu else None
            ),
            "skills": profile_obj.skills,
            "rolesPreference": ["SDE Intern", "AI / ML Intern"],
            "locationsPreference": ["Bengaluru", "Remote"],
            "resumeParsed": True,
            "rawFilename": filename,
            "factsCount": len(profile_obj.confirmed_facts),
        }
        CURRENT_PROFILE_MODEL = profile_obj
        DRAFTS.clear()
        DRAFT_APPROVALS.clear()
        CURRENT_PROFILE = parsed_data
        return JSONResponse(content=parsed_data)
    except Exception as exc:
        raise HTTPException(status_code=422, detail="Resume could not be parsed. Upload a readable PDF or DOCX.") from exc


@app.post("/api/sources/ingest")
async def ingest_source(payload: IngestRequest):
    """Validates user-submitted URLs or CSV text."""
    if payload.url:
        is_safe, reason = validate_safe_url(payload.url)
        if not is_safe:
            raise HTTPException(
                status_code=400,
                detail=f"URL rejected by security guardrail: {reason}",
            )
        CUSTOM_OPPORTUNITIES.append(Listing(
            listing_id=str(uuid4()), source_id="url", source_record_id=payload.url,
            canonical_url=payload.url, title="Imported opportunity", organization="", description="",
        ))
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
        CUSTOM_OPPORTUNITIES[:] = normalize_dedupe([*CUSTOM_OPPORTUNITIES, *listings])
        return {"status": "success", "count": len(listings), "message": "CSV records imported."}

    return {"status": "noop", "message": "No input provided"}


@app.get("/api/opportunities")
async def get_opportunities():
    """Returns vetted and ranked internship opportunities."""
    opps = load_default_opportunities()
    return JSONResponse(content=opps)


def draft_context(opp_id: str) -> tuple[Listing, Profile]:
    target = next((item for item in load_default_opportunities() if item["id"] == opp_id), None)
    if target is None:
        raise HTTPException(status_code=404, detail="Opportunity not found")
    if CURRENT_PROFILE_MODEL is None:
        raise HTTPException(status_code=409, detail="Upload a resume before generating an application packet")
    listing = Listing.model_validate(target["listing"])
    return listing, CURRENT_PROFILE_MODEL


@app.get("/api/drafts/{opp_id}")
async def get_draft(opp_id: str):
    """Generate and audit assertions against the uploaded profile."""
    listing, profile = draft_context(opp_id)
    draft = DRAFTS.get(opp_id) or generate_application_draft(listing, profile)
    DRAFTS[opp_id] = draft
    return {
        "opportunityId": opp_id,
        "tailoredBullets": draft.tailored_resume_bullets,
        "coverLetter": draft.cover_letter,
        "generationMetadata": draft.generation_metadata,
        "profileFactsVerified": draft.is_fully_grounded,
        "unsupportedClaimCount": draft.unsupported_claim_count,
        "approved": DRAFT_APPROVALS.get(opp_id, False),
    }


@app.put("/api/drafts/{opp_id}")
async def update_draft(opp_id: str, payload: DraftUpdateRequest):
    """Audit edited assertions before allowing approval, then retain the draft."""
    listing, profile = draft_context(opp_id)
    previous = DRAFTS.get(opp_id) or generate_application_draft(listing, profile)
    edited = previous.model_copy(deep=True, update={
        "tailored_resume_bullets": payload.tailoredBullets,
        "cover_letter": payload.coverLetter,
        "version": previous.version + 1,
    })
    ClaimVerifier(profile, listing).audit_draft(edited)
    if payload.approved and not edited.is_fully_grounded:
        raise HTTPException(status_code=422, detail="Approval requires profile-grounded claims")
    DRAFTS[opp_id] = edited
    DRAFT_APPROVALS[opp_id] = payload.approved
    return {
        "opportunityId": opp_id, "status": "saved", "approved": payload.approved,
        "profileFactsVerified": edited.is_fully_grounded,
        "unsupportedClaimCount": edited.unsupported_claim_count,
        "updatedAt": datetime.utcnow().isoformat(),
    }


@app.get("/api/tracker/events")
async def list_tracker_events():
    """Lists tracked application statuses from SQLite."""
    items = []
    for event in tracker.get_events():
        listing = tracker.get_opportunity(event["opportunity_id"])
        items.append({
            "id": event["event_id"], "opportunityId": event["opportunity_id"],
            "company": listing.organization if listing else "",
            "role": listing.title if listing else "",
            "status": event["event_type"].title(), "timestamp": event["event_time"],
            "notes": event["notes"],
        })
    return items


@app.post("/api/tracker/events")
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
        tracker.save_opportunity(Listing(
        listing_id=payload.opportunityId, source_id="student", source_record_id=payload.opportunityId,
        canonical_url="", title=payload.role, organization=payload.company, description="",
    ))
    tracker.record_event(TrackerEvent(
        event_id=event_id, opportunity_id=payload.opportunityId,
        event_type=TrackerEventType(payload.status.lower()), user_confirmed=True,
        idempotency_key=key, notes=payload.notes,
    ))
    return next(item for item in await list_tracker_events() if item["id"] == event_id)


@app.delete("/api/profile/data")
async def wipe_profile_data():
    """DPDP compliance: wipes student profile and drafts from memory and database."""
    global CURRENT_PROFILE, CURRENT_PROFILE_MODEL
    if any(run["status"] in {"running", "resuming"} for run in workflow_service.runs.values()):
        raise HTTPException(409, "Wait for active workflow operations to finish before deletion")
    tracker.delete_all_user_data()
    workflow_service.runs.clear()
    workflow_service.graph = build_application_graph(workflow_service.tracker)
    CURRENT_PROFILE = None
    CURRENT_PROFILE_MODEL = None
    DRAFTS.clear()
    DRAFT_APPROVALS.clear()
    CUSTOM_OPPORTUNITIES.clear()
    return {
        "status": "deleted",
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

    uvicorn.run("backend.main:app", host="0.0.0.0", port=8000, reload=True)
