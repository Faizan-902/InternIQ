"""
Application Packet Builder Module
Owner: Sadiqua Parween (Team HumanBot)
Specification: Technical Report Section 3.1, FR-09, Section 4.2

Prepares full application packet (tailored resume bullets, cover letter,
eligibility summary, company notes) for manual student review and copy-paste.

Guarantees:
- Strict Human-in-the-Loop policy: automatic application submission is disabled.
- Outputs structured reviewable packet dictionary.
- Provides multi-format export functions (Markdown, JSON, Plaintext) for clipboard/export.
"""

import json
from collections.abc import Iterable
from datetime import date, datetime, timedelta
from typing import Any

from tools.schemas import ApplicationDraft, Listing, Profile, ScoreBreakdown


def build_application_packet(
    listing: Listing,
    profile: Profile,
    draft: ApplicationDraft,
    score_breakdown: ScoreBreakdown | None = None,
) -> dict[str, Any]:
    """
    Assembles a field-by-field packet ready for the student to review,
    copy into the employer portal, and manually submit.
    """
    packet = {
        "opportunity_id": listing.listing_id,
        "title": listing.title,
        "organization": listing.organization,
        "canonical_application_url": listing.canonical_url,
        "deadline": listing.deadline or "Not specified",
        "work_mode": listing.work_mode.value if hasattr(listing.work_mode, "value") else str(listing.work_mode),
        "locations": listing.locations,
        "stipend": f"{listing.stipend} {listing.currency}" if listing.stipend else "Not disclosed",
        
        # Applicant Information
        "applicant": {
            "full_name": profile.full_name,
            "email": profile.email,
            "phone": profile.phone or "Not specified",
            "education": [
                {
                    "degree": e.degree,
                    "institution": e.institution,
                    "graduation_year": e.graduation_year,
                    "cgpa": e.cgpa,
                }
                for e in profile.education
            ],
            "skills": profile.skills,
        },
        
        # Generated Application Materials
        "tailored_resume_bullets": draft.tailored_resume_bullets,
        "cover_letter": draft.cover_letter,
        "generation_metadata": draft.generation_metadata,
        
        # Claim-Level Grounding Audit Summary
        "claims_audit_summary": {
            "is_fully_grounded": draft.is_fully_grounded,
            "total_claims": len(draft.claims),
            "unsupported_claims": draft.unsupported_claim_count,
            "audited_claims": [
                {
                    "claim_id": c.claim_id,
                    "claim_text": c.claim_text,
                    "status": c.status.value if hasattr(c.status, "value") else str(c.status),
                    "supporting_facts": c.supporting_fact_ids,
                }
                for c in draft.claims
            ],
        },
        
        # Score Breakdown (if available)
        "match_score": {
            "total_score": round(score_breakdown.total_score, 4) if score_breakdown and score_breakdown.total_score is not None else None,
            "factor_scores": score_breakdown.factor_scores if score_breakdown else {},
            "missing_skills": score_breakdown.missing_skills if score_breakdown else [],
            "unknown_skills": score_breakdown.unknown_skills if score_breakdown else [],
            "evidence_coverage": score_breakdown.evidence_coverage if score_breakdown else None,
            "weights_version": score_breakdown.weights_version if score_breakdown else None,
            "semantic_backend": score_breakdown.semantic_backend if score_breakdown else None,
        } if score_breakdown else None,
        
        # Mandatory Safety & Human Control Notice
        "human_control_notice": (
            "NOTICE: Automatic application submission is disabled by design. "
            "Please review the materials above, click the canonical application URL, "
            "and submit manually in the employer's official portal."
        ),
    }

    return packet


def export_packet_markdown(packet: dict[str, Any]) -> str:
    """
    Renders an application packet as clean, human-readable Markdown.
    """
    lines = []
    lines.append(f"# Application Packet: {packet['title']} at {packet['organization']}")
    lines.append("")
    lines.append(f"> **Application URL:** [{packet['canonical_application_url']}]({packet['canonical_application_url']})  ")
    lines.append(f"> **Deadline:** {packet['deadline']} | **Work Mode:** {packet['work_mode']} | **Stipend:** {packet['stipend']}")
    lines.append("")
    lines.append("---")
    lines.append("## 👤 Applicant Profile")
    applicant = packet.get("applicant", {})
    lines.append(f"- **Name:** {applicant.get('full_name')}")
    lines.append(f"- **Email:** {applicant.get('email')} | **Phone:** {applicant.get('phone')}")
    if applicant.get("education"):
        edu = applicant["education"][0]
        lines.append(f"- **Education:** {edu.get('degree')} from {edu.get('institution')} (Graduation: {edu.get('graduation_year')}, CGPA: {edu.get('cgpa')})")
    lines.append(f"- **Key Skills:** {', '.join(applicant.get('skills', []))}")
    lines.append("")
    lines.append("---")
    lines.append("## 📝 Tailored Resume Bullets")
    for bullet in packet.get("tailored_resume_bullets", []):
        lines.append(f"* {bullet}")
    lines.append("")
    lines.append("---")
    lines.append("## ✉️ Tailored Cover Letter")
    lines.append(packet.get("cover_letter", ""))
    lines.append("")
    lines.append("---")
    lines.append("## 🛡️ Grounding & Claim Audit")
    audit = packet.get("claims_audit_summary", {})
    lines.append(f"- **Fully Grounded:** {'✅ Yes' if audit.get('is_fully_grounded') else '❌ No'}")
    lines.append(f"- **Total Audited Claims:** {audit.get('total_claims')} | **Unsupported Claims:** {audit.get('unsupported_claims')}")
    lines.append("")
    lines.append("---")
    lines.append(f"> ⚠️ **{packet.get('human_control_notice')}**")
    lines.append("")
    return "\n".join(lines)


def export_packet_json(packet: dict[str, Any]) -> str:
    """Serializes packet dictionary to formatted JSON."""
    return json.dumps(packet, indent=2, default=str)


def export_packet_text(packet: dict[str, Any]) -> str:
    """Serializes packet to simple plain text suitable for direct copy-paste."""
    out = []
    out.append(f"INTERNSHIP APPLICATION PACKET: {packet['title']} - {packet['organization']}")
    out.append(f"Official Portal Link: {packet['canonical_application_url']}\n")
    out.append("--- RESUME BULLETS ---")
    for b in packet.get("tailored_resume_bullets", []):
        out.append(f"- {b}")
    out.append("\n--- COVER LETTER ---")
    out.append(packet.get("cover_letter", ""))
    out.append("\n--- SUBMISSION REMINDER ---")
    out.append(packet.get("human_control_notice", ""))
    return "\n".join(out)


def parse_deadline_date(deadline_str: str | None) -> date | None:
    """Parses a YYYY-MM-DD or ISO date string; returns None when absent or invalid."""
    if not deadline_str or not isinstance(deadline_str, str):
        return None
    cleaned = deadline_str.strip().split("T")[0]
    if cleaned.lower() in ("", "not specified", "unspecified", "none", "null"):
        return None
    try:
        return datetime.strptime(cleaned, "%Y-%m-%d").date()
    except ValueError:
        return None


def _escape_ics(value: str) -> str:
    return (
        value.replace("\\", "\\\\")
        .replace(";", r"\;")
        .replace(",", r"\,")
        .replace("\r\n", r"\n")
        .replace("\n", r"\n")
    )


def build_deadline_reminder(
    *,
    opportunity_id: str,
    title: str,
    organization: str,
    deadline: str | None,
    canonical_url: str = "",
    reference_date: date | None = None,
    lead_days: int = 3,
) -> dict[str, Any] | None:
    """Builds a structured deadline reminder when a valid deadline date exists."""
    due = parse_deadline_date(deadline)
    if due is None:
        return None
    today = reference_date or datetime.utcnow().date()
    days_remaining = (due - today).days
    if days_remaining < 0:
        urgency = "overdue"
    elif days_remaining == 0:
        urgency = "due_today"
    elif days_remaining <= lead_days:
        urgency = "due_soon"
    else:
        urgency = "upcoming"

    remind_on = due - timedelta(days=max(0, lead_days))
    return {
        "opportunity_id": opportunity_id,
        "title": title,
        "organization": organization,
        "deadline": due.isoformat(),
        "remind_on": remind_on.isoformat(),
        "days_remaining": days_remaining,
        "urgency": urgency,
        "canonical_url": canonical_url,
        "summary": f"Deadline ({due.isoformat()}) for {title} at {organization}",
    }


def generate_deadline_reminders(
    items: Iterable[Listing | dict[str, Any]],
    *,
    reference_date: date | None = None,
    lead_days: int = 3,
) -> list[dict[str, Any]]:
    """Generates sorted deadline reminders for all items with valid deadlines."""
    reminders: list[dict[str, Any]] = []
    for item in items:
        if isinstance(item, Listing):
            rem = build_deadline_reminder(
                opportunity_id=item.listing_id,
                title=item.title,
                organization=item.organization,
                deadline=item.deadline,
                canonical_url=item.canonical_url,
                reference_date=reference_date,
                lead_days=lead_days,
            )
        else:
            rem = build_deadline_reminder(
                opportunity_id=str(item.get("opportunity_id", "")),
                title=str(item.get("title", "")),
                organization=str(item.get("organization", "")),
                deadline=item.get("deadline"),
                canonical_url=str(item.get("canonical_application_url", item.get("canonical_url", ""))),
                reference_date=reference_date,
                lead_days=lead_days,
            )
        if rem is not None:
            reminders.append(rem)
    reminders.sort(key=lambda r: (r["deadline"], r["organization"], r["title"]))
    return reminders


def export_deadline_ics(
    items: Iterable[Listing | dict[str, Any]],
    *,
    lead_days: int = 3,
) -> str | None:
    """
    Generates an RFC 5545 iCalendar (.ics) file with VALARM reminders for all
    items that have a valid deadline. Returns None if no valid deadlines exist.
    """
    reminders = generate_deadline_reminders(items, lead_days=lead_days)
    if not reminders:
        return None

    dtstamp = datetime.utcnow().strftime("%Y%m%dT%H%M%SZ")
    lines = [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        "PRODID:-//Team HumanBot//InternIQ//EN",
        "CALSCALE:GREGORIAN",
        "METHOD:PUBLISH",
    ]
    for rem in reminders:
        due = date.fromisoformat(rem["deadline"])
        dtstart = due.strftime("%Y%m%d")
        dtend = (due + timedelta(days=1)).strftime("%Y%m%d")
        uid = f"interniq-{rem['opportunity_id'] or dtstart}@interniq.local"
        summary = _escape_ics(f"Internship Deadline: {rem['title']} ({rem['organization']})")
        desc_parts = [
            f"Application deadline for {rem['title']} at {rem['organization']}.",
            "Manual review and submission required on the employer's official portal.",
        ]
        if rem["canonical_url"]:
            desc_parts.append(f"Portal URL: {rem['canonical_url']}")
        description = _escape_ics("\n".join(desc_parts))
        lines.extend([
            "BEGIN:VEVENT",
            f"UID:{uid}",
            f"DTSTAMP:{dtstamp}",
            f"DTSTART;VALUE=DATE:{dtstart}",
            f"DTEND;VALUE=DATE:{dtend}",
            f"SUMMARY:{summary}",
            f"DESCRIPTION:{description}",
            *( [f"URL:{rem['canonical_url']}"] if rem["canonical_url"] else [] ),
            "BEGIN:VALARM",
            "ACTION:DISPLAY",
            f"DESCRIPTION:{summary}",
            f"TRIGGER:-P{max(1, lead_days)}D",
            "END:VALARM",
            "END:VEVENT",
        ])
    lines.append("END:VCALENDAR")
    return "\r\n".join(lines) + "\r\n"


def export_packet_ics(packet: dict[str, Any], *, lead_days: int = 3) -> str | None:
    """Convenience wrapper exporting a single packet's deadline as RFC 5545 .ics."""
    return export_deadline_ics([packet], lead_days=lead_days)
