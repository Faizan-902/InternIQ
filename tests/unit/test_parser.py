"""
Unit Tests for Resume / Profile Parser Module
Owner: Sadiqua Parween (Team HumanBot)
Specification: Technical Report Section 6.2, Table 5, FR-02
"""

import io

import pypdf
import pytest

from tools.parser import (
    MAX_RESUME_BYTES,
    extract_raw_text,
    parse_profile,
)
from tools.schemas import Profile


def test_text_resume_parsing():
    sample_resume = (
        "Sadiqua Parween\n"
        "Email: falaksadiqua786@gmail.com\n"
        "Phone: +91 9876543210\n\n"
        "EDUCATION\n"
        "B.Tech in Computer Science & Engineering\n"
        "S-VYASA University\n"
        "Graduation Year: 2026\n"
        "CGPA: 8.9 / 10\n\n"
        "SKILLS\n"
        "Python, Machine Learning, PyTorch, LangGraph, SQL, Git, Docker, REST API\n\n"
        "PROJECTS\n"
        "• InternIQ: Agentic AI internship discovery and vetting system built using Python, LangGraph, and SQLite.\n"
        "• Data Pipeline: Scalable data ingestion engine built using Python and Docker.\n"
    )

    profile = parse_profile(
        file_content=sample_resume.encode("utf-8"),
        filename="sadiqua_resume.txt",
        profile_id="prof_sadiqua_01",
    )

    assert isinstance(profile, Profile)
    assert profile.profile_id == "prof_sadiqua_01"
    assert profile.full_name == "Sadiqua Parween"
    assert profile.email == "falaksadiqua786@gmail.com"
    assert profile.phone == "+91 9876543210"

    assert len(profile.education) == 1
    edu = profile.education[0]
    assert "B.Tech" in edu.degree
    assert edu.graduation_year == 2026
    assert edu.cgpa == 8.9
    # Confirmation happens through the interface, never automatically by the parser
    assert edu.is_verified is False

    assert "Python" in profile.skills
    assert "Machine Learning" in profile.skills
    assert "Git" in profile.skills
    assert len(profile.projects) == 2

    assert len(profile.confirmed_facts) > 0
    fact_types = {f.fact_type for f in profile.confirmed_facts}
    assert "identity" in fact_types
    assert "education" in fact_types
    assert "skill" in fact_types
    assert "education_metric" in fact_types

    for f in profile.confirmed_facts:
        assert f.source_doc == "sadiqua_resume.txt"
        assert f.confirmed_by_user is False


def test_blank_pdf_never_invents_qualifications():
    """A valid but blank PDF must produce empty qualifications and zero invented skills/projects."""
    writer = pypdf.PdfWriter()
    writer.add_blank_page(width=612, height=792)

    pdf_buffer = io.BytesIO()
    writer.write(pdf_buffer)
    pdf_bytes = pdf_buffer.getvalue()

    profile = parse_profile(
        file_content=pdf_bytes,
        filename="blank_resume.pdf",
        profile_id="prof_pdf_01",
    )
    assert isinstance(profile, Profile)
    assert profile.profile_id == "prof_pdf_01"
    assert profile.full_name == ""
    assert profile.email == ""
    assert profile.education == []
    assert profile.skills == []
    assert profile.projects == []
    assert profile.confirmed_facts == []


def test_corrupt_pdf_raises_error():
    """Malformed PDF container raises ValueError instead of fabricating a profile."""
    with pytest.raises(ValueError, match="Could not parse PDF"):
        parse_profile(b"not-a-pdf", "broken.pdf", profile_id="prof_broken")


@pytest.mark.parametrize(("text", "expected"), [
    ("Fixture Student\nfixture@example.invalid\nB.Tech Computer Science, Synthetic University, Graduation 2027", "Synthetic University"),
    ("Email: college@example.invalid\nB.Tech Computer Science", ""),
    ("Institution | S-VYASA University\nDegree | B.Tech", "S-VYASA University"),
    ("University of Delhi\nB.Tech", "University of Delhi"),
])
def test_institution_extraction_never_bridges_contact_or_degree_lines(text, expected):
    from tools.parser import extract_education
    education = extract_education(text)
    assert education[0].institution == expected


def test_file_size_limit_rejection():
    """Verifies files exceeding 10MB are strictly rejected."""
    oversized = b"0" * (MAX_RESUME_BYTES + 1024)
    with pytest.raises(ValueError, match="exceeds maximum allowed size"):
        extract_raw_text(oversized, "large_resume.txt")


def test_empty_and_incomplete_documents_preserve_unknowns():
    """Empty or incomplete documents never fabricate defaults."""
    empty_profile = parse_profile(b"", "empty.txt", profile_id="prof_empty")
    assert empty_profile.full_name == ""
    assert empty_profile.email == ""
    assert empty_profile.education == []
    assert empty_profile.skills == []
    assert empty_profile.projects == []
    assert empty_profile.confirmed_facts == []

    # Incomplete document with only a skill and degree, no year/institution/projects
    partial = parse_profile(
        b"Education: B.Tech\nSkills: Python\n",
        "partial.txt",
        profile_id="prof_partial",
    )
    assert partial.full_name == ""
    assert partial.email == ""
    assert partial.skills == ["Python"]
    assert partial.projects == []
    assert len(partial.education) == 1
    assert partial.education[0].degree == "B.Tech"
    assert partial.education[0].institution == ""
    assert partial.education[0].branch is None
    assert partial.education[0].graduation_year is None
    assert partial.education[0].cgpa is None
    assert partial.education[0].is_verified is False
    assert all(f.confirmed_by_user is False for f in partial.confirmed_facts)


@pytest.mark.parametrize("header", [
    "Year Degree/Exam Institute CGPA/Marks",
    "Year | Degree/Exam | Institute | CGPA/Marks",
    "Institute",
])
def test_institution_skips_table_headers(header):
    from tools.parser import extract_institution
    assert extract_institution(header + "\n2027  B.Tech  Synthetic University  8.5/10") == "Synthetic University"
    assert extract_institution(header) == ""


def test_project_bullets_remain_under_named_project():
    from tools.parser import extract_projects
    text = """PROJECTS
PulseCheck ( Github) ( Demo) October 2026
\x88 Built a platform to monitor API availability.
\x88 Developed a Node.js/Express API.
\x88 Engineered a worker using database leases.
\x88 Secured monitoring with SSRF protection.
SyncTone ( Github) ( Demo) October 2026
\x88 Co-led an audiobook project.
\x88 Designed backend flows for voice assignment.
CERTIFICATIONS
Course completion"""
    projects = extract_projects(text, ["Node.js"])
    assert [project.title for project in projects] == ["PulseCheck", "SyncTone"]
    assert "database leases" in projects[0].description
    assert "SSRF protection" in projects[0].description
    assert "voice assignment" in projects[1].description


def test_project_dates_do_not_override_degree_graduation_range():
    from tools.parser import extract_education
    text = """EDUCATION
Year Degree/Exam Institute CGPA/Marks
2025-2029 Bachelor of Technology (Computer Science)  Synthetic University  8.56/10
PROJECTS
PulseCheck October 2026
Built a server."""
    assert extract_education(text)[0].graduation_year == 2029
