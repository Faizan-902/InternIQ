"""
InternIQ Streamlit User Interface
Owner: Samriddhi Raj (Team HumanBot)
Status: Full Student Workflow Implementation

Implements the human-in-the-loop Streamlit UI (Section 4.1, Section 8.4, Table 8):
1. Profile & Preferences (Resume upload/parse + editable confirmation + AgentMemoryManager)
2. Multi-Source Discovery & Bounded LangGraph Execution (build_application_graph)
3. Vetted Shortlist, Score Breakdowns & Scam-Signal Warnings
4. Application Packet Review, Claim Audit & Explicit Approval Gate (Command resume)
5. SQLite Application Tracker & DPDP Export / Full Erasure
"""

from __future__ import annotations

import json
import os
import sys
from datetime import datetime
from pathlib import Path
from typing import Any
from uuid import uuid4

import streamlit as st
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.types import Command

# Ensure repository root is on sys.path
REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from agent.memory import AgentMemoryManager
from agent.pipeline import build_application_graph
from agent.verifier import ClaimVerifier
from tools.fetchers import import_csv, import_url_opportunity, normalize_dedupe
from tools.packet import (
    export_deadline_ics,
    export_packet_ics,
    export_packet_json,
    export_packet_markdown,
    export_packet_text,
    generate_deadline_reminders,
)
from tools.parser import parse_profile
from tools.schemas import (
    ApplicationDraft,
    Approval,
    Education,
    EligibilityVerdict,
    EvidenceFact,
    Listing,
    Preference,
    Profile,
    UserDecision,
    WorkMode,
)
from tools.tracker import ApplicationTracker


# =====================================================================
# Pure Workflow & Controller Helpers (Testable without UI runtime)
# =====================================================================

def get_default_db_path() -> str:
    """Returns the configured SQLite database path for the Streamlit workspace."""
    return os.environ.get("INTERNIQ_DB_PATH", str(REPO_ROOT / "interniq_streamlit.db"))


def parse_uploaded_resume(
    file_bytes: bytes,
    filename: str,
    profile_id: str | None = None,
) -> Profile:
    """Parses uploaded resume bytes into a validated Profile with EvidenceFacts."""
    return parse_profile(
        file_content=file_bytes,
        filename=filename,
        profile_id=profile_id or "prof_default",
    )


def build_profile_from_inputs(
    profile_id: str,
    full_name: str,
    email: str,
    degree: str,
    institution: str,
    branch: str,
    graduation_year: int | None,
    cgpa: float | None,
    skills: list[str],
    existing_profile: Profile | None = None,
    absent_skills: list[str] | None = None,
) -> Profile:
    """Builds or updates a student-confirmed Profile with grounded EvidenceFacts."""
    cleaned_skills = [s.strip() for s in skills if s.strip()]
    education = [
        Education(
            degree=degree.strip() or "B.Tech",
            institution=institution.strip() or "University",
            branch=branch.strip() or None,
            graduation_year=int(graduation_year) if graduation_year is not None else None,
            cgpa=float(cgpa) if cgpa is not None else None,
            is_verified=True,
        )
    ]

    facts: list[EvidenceFact] = [
        fact.model_copy(update={"confirmed_by_user": True})
        for fact in (existing_profile.confirmed_facts if existing_profile else [])
    ]
    existing_ids = {f.fact_id for f in facts}
    for skill in cleaned_skills:
        fid = f"{profile_id}_ui_skill_{skill.lower().replace(' ', '_')}"
        if fid not in existing_ids:
            facts.append(
                EvidenceFact(
                    fact_id=fid,
                    fact_type="skill",
                    text=f"Confirmed skill: {skill}",
                    source_doc="student_ui_confirmation",
                    confidence=1.0,
                    confirmed_by_user=True,
                )
            )
            existing_ids.add(fid)

    return Profile(
        profile_id=profile_id.strip() or "student_ui",
        full_name=full_name.strip() or "Student",
        email=email.strip() or "student@example.edu",
        phone=existing_profile.phone if existing_profile else None,
        education=education,
        skills=cleaned_skills,
        absent_skills=[skill.strip() for skill in absent_skills if skill.strip()] if absent_skills is not None else (list(existing_profile.absent_skills) if existing_profile else []),
        projects=list(existing_profile.projects) if existing_profile else [],
        confirmed_facts=facts,
    )


def build_preference_from_inputs(
    profile_id: str,
    target_roles: list[str],
    domains: list[str],
    locations: list[str],
    work_modes: list[WorkMode],
    min_stipend: float | None,
    max_drafts: int = 3,
    flexible_stipend: bool = False,
) -> Preference:
    """Constructs a validated Preference schema from UI selections."""
    constraints: dict[str, Any] = {"max_drafts": max(1, min(int(max_drafts), 10))}
    if flexible_stipend:
        constraints["flexible_stipend"] = True

    return Preference(
        profile_id=profile_id,
        target_roles=[r.strip() for r in target_roles if r.strip()],
        domains=[d.strip() for d in domains if d.strip()],
        locations=[loc.strip() for loc in locations if loc.strip()],
        work_modes=work_modes or [WorkMode.REMOTE, WorkMode.HYBRID],
        min_stipend=min_stipend if (min_stipend is not None and min_stipend > 0) else None,
        constraints=constraints,
    )


def ingest_sources(
    csv_text: str | None = None,
    source_url: str | None = None,
    use_sample_corpus: bool = False,
) -> tuple[list[Listing], list[str]]:
    """
    Collects listings from permitted user-supplied CSV, safe HTTPS URL, or sample corpus.
    Deduplicates results while preserving provenance.
    """
    collected: list[Listing] = []
    messages: list[str] = []

    if use_sample_corpus:
        sample_path = REPO_ROOT / "eval" / "labelled_listings.csv"
        if sample_path.exists():
            sample_listings = import_csv(sample_path.read_text(encoding="utf-8"), source_id="sample_corpus")
            collected.extend(sample_listings)
            messages.append(f"Loaded {len(sample_listings)} listings from sample corpus.")
        else:
            messages.append("Sample corpus file not found.")

    if csv_text and csv_text.strip():
        csv_listings = import_csv(csv_text, source_id="manual_csv")
        collected.extend(csv_listings)
        messages.append(f"Imported {len(csv_listings)} listings from CSV.")

    if source_url and source_url.strip():
        url_listing, url_error = import_url_opportunity(source_url.strip())
        if url_error or url_listing is None:
            raise ValueError(url_error or "Failed to import listing from URL.")
        collected.append(url_listing)
        messages.append(f"Imported listing '{url_listing.title}' from verified URL.")

    deduped = normalize_dedupe(collected)
    return deduped, messages


def run_agent_workflow(
    profile: Profile,
    preference: Preference,
    listings: list[Listing],
    tracker: ApplicationTracker,
    memory: AgentMemoryManager,
    checkpointer: Any = None,
    thread_id: str | None = None,
    source_config: dict[str, Any] | None = None,
    csv_content: str | None = None,
    max_packets: int = 5,
) -> tuple[Any, dict[str, Any], dict[str, Any]]:
    """
    Runs the complete 9-stage LangGraph application workflow up to the human approval pause
    (or completion if no reviewable matches exist).
    """
    run_id = thread_id or f"ui_{uuid4().hex[:10]}"
    cp = checkpointer if checkpointer is not None else InMemorySaver()
    graph_app = build_application_graph(tracker=tracker, checkpointer=cp, memory_manager=memory)
    config = {"configurable": {"thread_id": run_id}, "recursion_limit": 40}

    initial_state: dict[str, Any] = {
        "run_id": run_id,
        "profile": profile,
        "preference": preference,
        "listings": listings,
        "source_config": source_config or {},
        "csv_content": csv_content,
        "max_packets": max(1, min(int(max_packets), 10)),
    }
    result = graph_app.invoke(initial_state, config)
    return graph_app, config, result


def audit_edited_draft(
    listing: Listing,
    profile: Profile,
    draft: ApplicationDraft,
    bullets: list[str],
    cover_letter: str,
) -> ApplicationDraft:
    """Re-audits student-edited resume bullets and cover letter against verified profile facts."""
    updated = draft.model_copy(
        update={
            "tailored_resume_bullets": [b.strip() for b in bullets if b.strip()],
            "cover_letter": cover_letter.strip(),
            "version": draft.version + 1,
        },
        deep=True,
    )
    return ClaimVerifier(profile, listing).audit_draft(updated)


def submit_approval_decision(
    graph_app: Any,
    config: dict[str, Any],
    run_id: str,
    opportunity_id: str,
    action: str,
    user_decision: UserDecision,
    edited_fields: dict[str, str] | None = None,
) -> dict[str, Any]:
    """
    Resumes an interrupted LangGraph run with an explicit student Approval decision.
    Rejected, cancelled, or edited decisions never trigger tracker writes.
    """
    approval = Approval(
        run_id=run_id,
        opportunity_id=opportunity_id,
        action=action,
        user_decision=user_decision,
        decided_at=datetime.utcnow(),
        edited_fields=edited_fields or {},
        approval_token=f"tok_{uuid4().hex[:8]}" if user_decision == UserDecision.APPROVE else None,
    )
    return graph_app.invoke(Command(resume=approval.model_dump()), config)


def export_user_workspace(tracker: ApplicationTracker) -> str:
    """Exports all locally stored user records as formatted JSON."""
    return json.dumps(tracker.export_all_user_data(), indent=2, default=str)


def wipe_user_workspace(memory: AgentMemoryManager) -> int:
    """Performs full DPDP/GDPR local data deletion across memory and SQLite."""
    return memory.purge_all_data()


# =====================================================================
# Streamlit Session State & UI Rendering
# =====================================================================

def _ensure_session_state() -> None:
    if "db_path" not in st.session_state:
        st.session_state.db_path = get_default_db_path()
    if "tracker" not in st.session_state:
        st.session_state.tracker = ApplicationTracker(db_path=st.session_state.db_path)
    if "memory" not in st.session_state:
        st.session_state.memory = AgentMemoryManager(tracker=st.session_state.tracker)
    if "profile" not in st.session_state:
        st.session_state.profile = None
    if "preference" not in st.session_state:
        st.session_state.preference = None
    if "ingested_listings" not in st.session_state:
        st.session_state.ingested_listings = []
    if "graph_app" not in st.session_state:
        st.session_state.graph_app = None
    if "graph_config" not in st.session_state:
        st.session_state.graph_config = None
    if "run_result" not in st.session_state:
        st.session_state.run_result = None


def _render_sidebar(tracker: ApplicationTracker, memory: AgentMemoryManager) -> None:
    with st.sidebar:
        st.header("Workspace & Privacy")
        active_profile: Profile | None = st.session_state.profile
        if active_profile:
            st.success(f"Profile: {active_profile.full_name}")
            st.caption(f"Skills: {len(active_profile.skills)} | Facts: {len(active_profile.confirmed_facts)}")
        else:
            st.info("No profile configured yet.")

        run_result = st.session_state.run_result
        if run_result:
            budget = run_result.get("budget")
            st.metric("Run Status", str(run_result.get("completion_status", "idle")))
            if budget is not None:
                st.caption(
                    f"Attempt {run_result.get('iteration', 1)}/4 | "
                    f"Replans: {budget.current_replan_count}/{budget.max_replan_rounds} | "
                    f"Tool Calls: {budget.current_tool_calls}/{budget.max_tool_calls}"
                )

        st.divider()
        st.subheader("DPDP Data Controls")
        export_json = export_user_workspace(tracker)
        st.download_button(
            "Export All Data (JSON)",
            data=export_json,
            file_name="interniq_export.json",
            mime="application/json",
            use_container_width=True,
        )
        st.caption(
            "Deletion erases all managed database records, vector index, memory, and checkpoints. "
            "Copies already downloaded to your device and provider backups follow device/provider retention."
        )
        if st.button("Delete All Local Data", type="secondary", use_container_width=True):
            run_id = (st.session_state.run_result or {}).get("run_id")
            graph_app = st.session_state.graph_app
            checkpointer = getattr(graph_app, "checkpointer", None) if graph_app is not None else None
            erased = memory.purge_all_data(
                checkpointer=checkpointer,
                thread_ids=[run_id] if run_id else None,
            )
            st.session_state.profile = None
            st.session_state.preference = None
            st.session_state.ingested_listings = []
            st.session_state.graph_app = None
            st.session_state.graph_config = None
            st.session_state.run_result = None
            st.warning(
                f"Managed workspace erased ({erased} tracker events removed). "
                "Previously downloaded files remain on your device."
            )


def _render_profile_tab(memory: AgentMemoryManager) -> None:
    st.subheader("1. Student Profile & Preferences")
    st.caption("Upload a resume (PDF/DOCX/TXT) or edit your profile facts before running discovery.")

    uploaded = st.file_uploader("Upload Resume", type=["pdf", "docx", "txt"])
    if uploaded is not None and st.button("Parse Uploaded Resume"):
        try:
            parsed = parse_uploaded_resume(uploaded.getvalue(), uploaded.name)
            st.session_state.profile = parsed
            st.info(
                f"Extracted {len(parsed.skills)} skills and {len(parsed.confirmed_facts)} candidate facts "
                "(unconfirmed). Review the fields below and confirm before saving."
            )
        except Exception as exc:
            st.error(f"Could not parse resume: {exc}")

    current: Profile | None = st.session_state.profile
    default_edu = current.education[0] if current and current.education else None
    current_pref: Preference | None = st.session_state.preference
    if current and any(not fact.confirmed_by_user for fact in current.confirmed_facts):
        st.warning("Some extracted resume facts are unconfirmed. Review and confirm them below before running discovery.")

    with st.form("profile_preferences_form"):
        col1, col2 = st.columns(2)
        with col1:
            profile_id = st.text_input("Profile ID", value=current.profile_id if current else "student_ui")
            full_name = st.text_input("Full Name", value=current.full_name if current else "")
            email = st.text_input("Email", value=current.email if current else "")
            skills_str = st.text_input(
                "Skills (comma-separated)",
                value=", ".join(current.skills) if current else "Python, Machine Learning, SQL",
            )
            absent_skills_str = st.text_input("Skills explicitly confirmed absent (optional)", value=", ".join(current.absent_skills) if current else "", help="Leave uncertain skills unlisted. Missing resume evidence remains unknown.")
        with col2:
            degree = st.text_input("Degree", value=default_edu.degree if default_edu else "B.Tech")
            branch = st.text_input(
                "Branch / Major",
                value=(default_edu.branch or "") if default_edu else "Computer Science",
            )
            institution = st.text_input(
                "Institution",
                value=default_edu.institution if default_edu else "S-VYASA University",
            )
            grad_year = st.number_input(
                "Graduation Year",
                min_value=2024,
                max_value=2032,
                value=int(default_edu.graduation_year) if (default_edu and default_edu.graduation_year is not None) else 2027,
            )
            cgpa = st.number_input(
                "CGPA (out of 10)",
                min_value=0.0,
                max_value=10.0,
                value=float(default_edu.cgpa) if (default_edu and default_edu.cgpa is not None) else 8.5,
                step=0.1,
            )

        st.markdown("#### Search Preferences")
        pcol1, pcol2 = st.columns(2)
        with pcol1:
            roles_str = st.text_input(
                "Target Roles (comma-separated)",
                value=", ".join(current_pref.target_roles) if current_pref else "Machine Learning Intern, Software Engineering Intern",
            )
            domains_str = st.text_input(
                "Preferred Domains (comma-separated)",
                value=", ".join(current_pref.domains) if current_pref else "AI, Backend",
            )
            locations_str = st.text_input(
                "Preferred Locations (comma-separated)",
                value=", ".join(current_pref.locations) if current_pref else "Bangalore, Remote",
            )
        with pcol2:
            mode_options = [WorkMode.REMOTE.value, WorkMode.HYBRID.value, WorkMode.ON_SITE.value]
            default_modes = (
                [m.value for m in current_pref.work_modes if m.value in mode_options]
                if current_pref
                else [WorkMode.REMOTE.value, WorkMode.HYBRID.value]
            )
            selected_modes = st.multiselect("Work Modes", options=mode_options, default=default_modes)
            min_stipend = st.number_input(
                "Minimum Stipend (INR/month, 0 for no minimum)",
                min_value=0.0,
                value=float(current_pref.min_stipend or 0.0) if current_pref else 0.0,
                step=5000.0,
            )
            max_drafts = st.slider("Max Packets to Draft", min_value=1, max_value=10, value=3)

        confirmed = st.checkbox("I confirm these profile facts are accurate.", value=False)
        submitted = st.form_submit_button("Save Profile & Preferences", type="primary")

    if submitted:
        if not confirmed:
            st.error("Please confirm that your profile facts are accurate before saving.")
            return
        positive_skills = {" ".join(skill.casefold().split()) for skill in skills_str.split(",") if skill.strip()}
        positive_skills.update(" ".join(skill.casefold().split()) for project in (current.projects if current else []) for skill in project.skills_used)
        negative_skills = {" ".join(skill.casefold().split()) for skill in absent_skills_str.split(",") if skill.strip()}
        if positive_skills & negative_skills:
            st.error("A skill cannot be both confirmed present and explicitly absent. Correct the skill fields before saving.")
            return
        prof = build_profile_from_inputs(
            profile_id=profile_id,
            full_name=full_name,
            email=email,
            degree=degree,
            institution=institution,
            branch=branch,
            graduation_year=int(grad_year),
            cgpa=float(cgpa),
            skills=skills_str.split(","),
            absent_skills=absent_skills_str.split(","),
            existing_profile=current,
        )
        pref = build_preference_from_inputs(
            profile_id=prof.profile_id,
            target_roles=roles_str.split(","),
            domains=domains_str.split(","),
            locations=locations_str.split(","),
            work_modes=[WorkMode(m) for m in selected_modes],
            min_stipend=float(min_stipend) if min_stipend > 0 else None,
            max_drafts=max_drafts,
        )
        memory.set_profile(prof, persist=True)
        memory.set_preference(pref)
        st.session_state.profile = prof
        st.session_state.preference = pref
        st.success("Profile and preferences saved to local SQLite memory.")


def _render_discover_tab(tracker: ApplicationTracker, memory: AgentMemoryManager) -> None:
    st.subheader("2. Authorized Source Discovery & Agent Execution")
    st.caption(
        "Read-only discovery from sample fixtures, user-supplied CSV, SSRF-validated HTTPS URLs, "
        "or explicitly configured Greenhouse/Lever boards."
    )

    use_sample = st.checkbox("Include labelled demonstration corpus (eval/labelled_listings.csv)", value=True)
    csv_upload = st.file_uploader("Upload Opportunity CSV (optional)", type=["csv"])
    source_url = st.text_input("Import Single Posting URL (HTTPS only)", value="")

    col_gh, col_lev = st.columns(2)
    with col_gh:
        gh_token = st.text_input("Greenhouse Board Token (optional)", value="")
    with col_lev:
        lev_site = st.text_input("Lever Site Identifier (optional)", value="")

    if st.button("Run InternIQ Agent", type="primary"):
        profile: Profile | None = st.session_state.profile
        preference: Preference | None = st.session_state.preference
        if profile is None or preference is None:
            st.error("Please save your Profile & Preferences in Tab 1 first.")
            return

        csv_text = csv_upload.getvalue().decode("utf-8", errors="replace") if csv_upload else None
        try:
            listings, msgs = ingest_sources(
                csv_text=csv_text,
                source_url=source_url or None,
                use_sample_corpus=use_sample,
            )
            for msg in msgs:
                st.info(msg)
        except Exception as exc:
            st.error(f"Source ingestion blocked or failed: {exc}")
            return

        source_config: dict[str, Any] = {}
        if gh_token.strip():
            source_config["greenhouse"] = gh_token.strip()
        if lev_site.strip():
            source_config["lever"] = lev_site.strip()

        graph_app, config, result = run_agent_workflow(
            profile=profile,
            preference=preference,
            listings=listings,
            tracker=tracker,
            memory=memory,
            source_config=source_config,
            csv_content=csv_text,
            max_packets=preference.constraints.get("max_drafts", 3),
        )
        st.session_state.ingested_listings = result.get("listings", listings)
        st.session_state.graph_app = graph_app
        st.session_state.graph_config = config
        st.session_state.run_result = result
        st.success(f"Agent finished discovery/vetting with status: {result.get('completion_status')}")

    run_result = st.session_state.run_result
    if run_result:
        st.markdown("#### Execution Summary")
        st.json({
            "run_id": run_result.get("run_id"),
            "completion_status": run_result.get("completion_status"),
            "listings_evaluated": len(run_result.get("listings", [])),
            "ranked_eligible": len(run_result.get("ranked_listing_ids", [])),
            "packets_ready": len(run_result.get("packets", {})),
            "excluded_already_applied": run_result.get("applied_listing_ids", []),
            "source_status": run_result.get("source_status", {}),
            "errors": run_result.get("errors", []),
        })


def _render_shortlist_tab() -> None:
    st.subheader("3. Vetted Shortlist, Score Breakdowns & Scam Signals")
    run_result = st.session_state.run_result
    if not run_result or not run_result.get("listings"):
        st.info("Run the InternIQ agent in Tab 2 to inspect vetted listings.")
        return

    listings_by_id = {l.listing_id: l for l in run_result["listings"]}
    eligibility_map = run_result.get("eligibility_map", {})
    risk_map = run_result.get("risk_map", {})
    scores_map = run_result.get("scores_map", {})
    ranked_ids = run_result.get("ranked_listing_ids", [])

    st.markdown("#### Ranked Eligible & Clean Matches")
    if not ranked_ids:
        st.warning("No fully eligible, zero-flag matches found for the current profile/preferences.")
    for idx, lid in enumerate(ranked_ids, start=1):
        listing = listings_by_id.get(lid)
        score = scores_map.get(lid)
        if not listing or not score:
            continue
        pct = f"{round((score.total_score or 0.0) * 100)}%"
        with st.expander(f"#{idx} {listing.title} — {listing.organization} (Match: {pct})", expanded=(idx == 1)):
            st.markdown(f"**Source URL:** [{listing.canonical_url}]({listing.canonical_url})")
            st.write(f"**Deadline:** {listing.deadline or 'Not specified'} | **Mode:** {listing.work_mode.value}")
            st.write("**Factor Scores:**", score.factor_scores)
            if score.missing_skills:
                st.write("**Confirmed skill gaps:**", ", ".join(score.missing_skills))
            if score.unknown_skills:
                st.write("**Skills needing confirmation:**", ", ".join(score.unknown_skills))
            st.caption(f"Required-skill evidence coverage: {score.evidence_coverage:.0%}")
            for exp in score.explanations:
                st.caption(f"- {exp}")

    st.markdown("#### Needs Review / Flagged / Ineligible")
    for lid, listing in listings_by_id.items():
        if lid in ranked_ids:
            continue
        elig = eligibility_map.get(lid)
        flags = risk_map.get(lid, [])
        verdict = elig.verdict.value if elig else "unassessed"
        if verdict == EligibilityVerdict.ELIGIBLE.value and not flags:
            continue
        with st.expander(f"{listing.title} — {listing.organization} [{verdict.upper()} | Flags: {len(flags)}]"):
            if elig:
                st.write("**Eligibility Reasons:**", elig.reasons)
                if elig.disqualifiers:
                    st.error(f"Disqualifiers: {', '.join(elig.disqualifiers)}")
                if elig.missing_fields:
                    st.warning(f"Unknown / Missing Fields: {', '.join(elig.missing_fields)}")
            for flag in flags:
                st.warning(f"Possible risk signal ({flag.code}, {flag.severity.value}): {flag.explanation}")


def _render_approval_tab() -> None:
    st.subheader("4. Application Packet Review & Explicit Human Approval")
    st.info(
        "Automatic application submission is disabled by design. "
        "Review every grounded claim below and explicitly confirm before saving or recording an application."
    )

    run_result = st.session_state.run_result
    packets: dict[str, dict[str, Any]] = (run_result or {}).get("packets", {})
    if not packets:
        st.info("No packets are currently awaiting review.")
        return

    selected_id = st.selectbox(
        "Select Application Packet",
        options=list(packets.keys()),
        format_func=lambda lid: f"{packets[lid]['title']} @ {packets[lid]['organization']}",
    )
    packet = packets[selected_id]
    draft: ApplicationDraft | None = run_result.get("drafts_map", {}).get(selected_id)
    listing = next((l for l in run_result.get("listings", []) if l.listing_id == selected_id), None)
    profile: Profile | None = st.session_state.profile

    st.markdown(f"**Target URL:** [{packet['canonical_application_url']}]({packet['canonical_application_url']})")
    metadata = packet.get("generation_metadata", {})
    st.caption(f"Draft backend: {metadata.get('backend', 'deterministic')}; fallback: {metadata.get('fallback', False)}")

    bullets_text = st.text_area(
        "Tailored Resume Bullets (one per line)",
        value="\n".join(packet.get("tailored_resume_bullets", [])),
        height=130,
    )
    cover_text = st.text_area(
        "Cover Letter Draft",
        value=packet.get("cover_letter", ""),
        height=180,
    )

    if st.button("Re-Audit Edited Draft") and draft and listing and profile:
        edited_bullets = [line.strip() for line in bullets_text.splitlines() if line.strip()]
        audited = audit_edited_draft(listing, profile, draft, edited_bullets, cover_text)
        if audited.is_fully_grounded:
            st.success("Edited draft passed ClaimVerifier with zero unsupported claims.")
        else:
            st.error(
                f"Edited draft contains {audited.unsupported_claim_count} unsupported claim(s). "
                "Remove unsupported assertions before recording."
            )

    st.markdown("#### Claim-Level Grounding Audit")
    st.json(packet.get("claims_audit_summary", {}))

    dcol1, dcol2, dcol3 = st.columns(3)
    with dcol1:
        st.download_button(
            "Download Packet (Markdown)",
            data=export_packet_markdown(packet),
            file_name=f"{selected_id}_packet.md",
            mime="text/markdown",
            use_container_width=True,
        )
    with dcol2:
        st.download_button(
            "Download Packet (JSON)",
            data=export_packet_json(packet),
            file_name=f"{selected_id}_packet.json",
            mime="application/json",
            use_container_width=True,
        )
    with dcol3:
        st.download_button(
            "Download Packet (Text)",
            data=export_packet_text(packet),
            file_name=f"{selected_id}_packet.txt",
            mime="text/plain",
            use_container_width=True,
        )
    ics_payload = export_packet_ics(packet)
    if ics_payload:
        st.download_button(
            "Download Deadline Reminder (.ics)",
            data=ics_payload,
            file_name=f"{selected_id}_deadline.ics",
            mime="text/calendar",
            use_container_width=True,
        )

    graph_app = st.session_state.graph_app
    graph_config = st.session_state.graph_config
    if run_result.get("completion_status") in {"recorded", "review_closed"}:
        st.success(f"Decision already recorded for this run ({run_result.get('completion_status')}).")
        return

    if graph_app is not None and graph_config is not None:
        st.markdown("#### Explicit Confirmation Gate")
        b1, b2, b3 = st.columns(3)
        if b1.button("Approve & Save Draft", type="primary", use_container_width=True):
            res = submit_approval_decision(
                graph_app, graph_config, run_result["run_id"], selected_id, "save_draft", UserDecision.APPROVE
            )
            st.session_state.run_result = res
            st.success(f"Draft persisted ({res.get('completion_status')}).")
        if b2.button("Confirm Manual Submission (Applied)", use_container_width=True):
            res = submit_approval_decision(
                graph_app, graph_config, run_result["run_id"], selected_id, "update_tracker", UserDecision.APPROVE
            )
            st.session_state.run_result = res
            st.success(f"Application recorded ({res.get('completion_status')}).")
        if b3.button("Reject / Close Review", use_container_width=True):
            res = submit_approval_decision(
                graph_app, graph_config, run_result["run_id"], selected_id, "save_draft", UserDecision.REJECT
            )
            st.session_state.run_result = res
            st.warning("Review rejected; no tracker write occurred.")


def _render_tracker_tab(tracker: ApplicationTracker, memory: AgentMemoryManager) -> None:
    st.subheader("5. Application Tracker & Audit Trail")
    events = tracker.get_events()
    applied_ids = memory.get_past_application_ids()
    opportunities = tracker.list_opportunities()
    reminders = generate_deadline_reminders(opportunities)

    col1, col2, col3 = st.columns(3)
    col1.metric("Recorded Tracker Events", len(events))
    col2.metric("Confirmed Applied Roles", len(applied_ids))
    col3.metric("Active Deadline Reminders", len(reminders))

    if reminders:
        st.markdown("#### Upcoming Deadline Reminders")
        st.dataframe(reminders, use_container_width=True)
        ics_all = export_deadline_ics(opportunities)
        if ics_all:
            st.download_button(
                "Export All Deadlines (.ics Calendar)",
                data=ics_all,
                file_name="interniq_deadlines.ics",
                mime="text/calendar",
            )

    if events:
        st.dataframe(events, use_container_width=True)
    else:
        st.info("No confirmed application events recorded yet.")


def main() -> None:
    st.set_page_config(page_title="InternIQ - Agentic Internship Assistant", layout="wide")
    _ensure_session_state()

    st.title("InternIQ: Agentic Internship Discovery & Application Assistant")
    st.caption("Team HumanBot — S-VYASA University × Newton School of Technology")

    tracker: ApplicationTracker = st.session_state.tracker
    memory: AgentMemoryManager = st.session_state.memory

    _render_sidebar(tracker, memory)

    tab_profile, tab_discover, tab_shortlist, tab_approve, tab_tracker = st.tabs([
        "1. Profile & Preferences",
        "2. Discover & Run",
        "3. Shortlist & Vetting",
        "4. Packet & Approval",
        "5. Tracker",
    ])

    with tab_profile:
        _render_profile_tab(memory)
    with tab_discover:
        _render_discover_tab(tracker, memory)
    with tab_shortlist:
        _render_shortlist_tab()
    with tab_approve:
        _render_approval_tab()
    with tab_tracker:
        _render_tracker_tab(tracker, memory)


if __name__ == "__main__":
    main()
