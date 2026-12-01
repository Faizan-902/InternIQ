"""
Unit Tests for Application Packet Builder Module
Owner: Sadiqua Parween (Team HumanBot)
Specification: Technical Report Section 3.1, FR-09, Section 4.2
"""

import json
from datetime import date

from tools.packet import (
    build_application_packet,
    build_deadline_reminder,
    export_deadline_ics,
    export_packet_ics,
    export_packet_json,
    export_packet_markdown,
    export_packet_text,
    generate_deadline_reminders,
)
from tools.schemas import (
    ApplicationDraft,
    ClaimAudit,
    ClaimStatus,
    Education,
    Listing,
    Profile,
    Project,
    ScoreBreakdown,
)


def test_build_application_packet():
    profile = Profile(
        profile_id="prof_01",
        full_name="Sadiqua Parween",
        email="falaksadiqua786@gmail.com",
        phone="+91 9876543210",
        education=[
            Education(
                degree="B.Tech Computer Science",
                institution="S-VYASA University",
                graduation_year=2026,
                cgpa=8.9,
            )
        ],
        skills=["Python", "Machine Learning", "Git"],
        projects=[
            Project(
                title="InternIQ Assistant",
                description="Built automated internship assistant in Python.",
                skills_used=["Python", "LangGraph"],
            )
        ],
        confirmed_facts=[],
    )

    listing = Listing(
        listing_id="opp_100",
        source_id="greenhouse",
        source_record_id="gh_100",
        canonical_url="https://boards.greenhouse.io/corp/jobs/100",
        title="AI Engineering Intern",
        organization="Tech Corp",
        description="Develop deep learning models.",
        deadline="2026-12-01",
    )

    draft = ApplicationDraft(
        draft_id="draft_100",
        opportunity_id="opp_100",
        profile_id="prof_01",
        version=1,
        tailored_resume_bullets=[
            "Developed machine learning models using Python and PyTorch.",
            "Designed data ingestion pipeline handling structured feeds.",
        ],
        cover_letter="Dear Hiring Team,\n\nI am excited to apply for the AI Engineering Intern role at Tech Corp...",
        claims=[
            ClaimAudit(
                claim_id="c1",
                claim_text="Experienced in Python",
                claim_type="skill",
                status=ClaimStatus.SUPPORTED,
                supporting_fact_ids=["fact_python"],
            )
        ],
        is_fully_grounded=True,
    )

    score = ScoreBreakdown(
        total_score=0.88,
        factor_scores={"skills": 0.9, "semantic": 0.85, "preference": 0.9, "deadline": 0.8},
        weights_used={"skills": 0.35, "semantic": 0.35, "preference": 0.20, "deadline": 0.10},
        evidence_coverage=1.0,
        missing_skills=["Kubernetes"],
    )

    packet = build_application_packet(listing, profile, draft, score_breakdown=score)

    assert packet["opportunity_id"] == "opp_100"
    assert packet["title"] == "AI Engineering Intern"
    assert packet["organization"] == "Tech Corp"
    assert packet["canonical_application_url"] == "https://boards.greenhouse.io/corp/jobs/100"
    assert packet["applicant"]["full_name"] == "Sadiqua Parween"
    assert packet["claims_audit_summary"]["is_fully_grounded"] is True
    assert packet["claims_audit_summary"]["total_claims"] == 1
    assert "Automatic application submission is disabled" in packet["human_control_notice"]

    # Test Markdown export
    md_output = export_packet_markdown(packet)
    assert "# Application Packet: AI Engineering Intern at Tech Corp" in md_output
    assert "Sadiqua Parween" in md_output
    assert "Automatic application submission is disabled" in md_output

    # Test JSON export
    json_output = export_packet_json(packet)
    parsed = json.loads(json_output)
    assert parsed["opportunity_id"] == "opp_100"

    # Test Plaintext export
    txt_output = export_packet_text(packet)
    assert "INTERNSHIP APPLICATION PACKET" in txt_output
    assert "https://boards.greenhouse.io/corp/jobs/100" in txt_output

    # Test single-packet ICS deadline reminder export
    ics_output = export_packet_ics(packet)
    assert ics_output is not None
    assert "BEGIN:VCALENDAR" in ics_output
    assert "BEGIN:VEVENT" in ics_output
    assert "DTSTART;VALUE=DATE:20261201" in ics_output
    assert "BEGIN:VALARM" in ics_output
    assert "TRIGGER:-P3D" in ics_output


def test_deadline_reminders_and_missing_deadline():
    rem_valid = build_deadline_reminder(
        opportunity_id="opp_1",
        title="ML Intern",
        organization="Acme, Inc.",
        deadline="2026-12-03",
        canonical_url="https://example.com/jobs/1",
        reference_date=date(2026, 12, 1),
        lead_days=3,
    )
    assert rem_valid is not None
    assert rem_valid["urgency"] == "due_soon"
    assert rem_valid["days_remaining"] == 2
    assert rem_valid["remind_on"] == "2026-11-30"

    # Unspecified / invalid deadlines never fabricate reminders
    assert build_deadline_reminder(
        opportunity_id="opp_2",
        title="No Deadline Role",
        organization="Corp",
        deadline=None,
    ) is None
    assert export_deadline_ics([{"opportunity_id": "opp_2", "title": "X", "organization": "Y", "deadline": "Not specified"}]) is None

    reminders = generate_deadline_reminders(
        [
            {"opportunity_id": "opp_b", "title": "Later", "organization": "B", "deadline": "2026-12-20"},
            {"opportunity_id": "opp_a", "title": "Soon", "organization": "A", "deadline": "2026-12-02"},
            {"opportunity_id": "opp_c", "title": "None", "organization": "C", "deadline": None},
        ],
        reference_date=date(2026, 12, 1),
    )
    assert [r["opportunity_id"] for r in reminders] == ["opp_a", "opp_b"]
    ics = export_deadline_ics(reminders)
    assert ics is not None
    assert ics.count("BEGIN:VEVENT") == 2
    assert r"Acme\, Inc." not in ics  # Escaping sanity check for comma if present
    ics_escaped = export_deadline_ics([
        {"opportunity_id": "opp_esc", "title": "ML, Intern", "organization": "Acme; Corp", "deadline": "2026-12-10"}
    ])
    assert r"ML\, Intern" in ics_escaped and r"Acme\; Corp" in ics_escaped
