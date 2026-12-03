"""
Resume and Profile Parsing Module
Owner: Sadiqua Parween (Team HumanBot)
Specification: Technical Report Section 6.2, Table 5, FR-02

Implements tool contract for `parse_profile`:
File bytes / text -> Profile + unconfirmed atomic EvidenceFacts

Guarantees:
- Multi-format extraction: PDF (pypdf), DOCX (python-docx), and plain text.
- File size boundary enforcement (max 10MB) and explicit error on malformed binary files.
- Never invents default skills, education, institutions, graduation years, or projects.
- Preserves unknown/missing fields as empty or None.
- Extracted facts and education entries start unconfirmed (`confirmed_by_user=False`,
  `is_verified=False`); explicit student confirmation happens through the interface.
"""

import io
import re
import zipfile
from datetime import UTC, datetime

import docx
import pypdf

from tools.schemas import Education, EvidenceFact, Experience, Profile, Project

# File limit: 10 MB
MAX_RESUME_BYTES = 10 * 1024 * 1024
MAX_RESUME_TEXT = 64_000
MAX_PDF_PAGES = 15

# Comprehensive canonical skills dictionary for extraction
KNOWN_SKILLS = [
    # Languages
    "Python", "Java", "C++", "C", "C#", "JavaScript", "TypeScript", "Go", "Rust",
    "SQL", "HTML", "CSS", "PHP", "Ruby", "Swift", "Kotlin", "R", "Bash", "Shell",
    # AI / ML / Data Science
    "Machine Learning", "Deep Learning", "Artificial Intelligence", "NLP",
    "Natural Language Processing", "Computer Vision", "PyTorch", "TensorFlow",
    "Keras", "Scikit-Learn", "Pandas", "NumPy", "Matplotlib", "Seaborn",
    "LangChain", "LangGraph", "HuggingFace", "Transformers", "FAISS", "Vector DB",
    # Web & Frameworks
    "React", "Node.js", "Express", "Django", "Flask", "FastAPI", "Next.js",
    "Vue.js", "Angular", "Spring Boot", "Tailwind CSS", "Bootstrap",
    # Cloud & DevOps & Tools
    "Git", "GitHub", "Docker", "Kubernetes", "AWS", "Google Cloud", "GCP", "Azure",
    "Linux", "CI/CD", "PostgreSQL", "MySQL", "MongoDB", "Redis", "SQLite",
    "REST API", "GraphQL", "Microservices",
]

DEGREE_PATTERNS = [
    (r"\b(b\.?\s*tech(?:nology)?|bachelor of technology)\b", "B.Tech"),
    (r"\b(b\.?\s*e\.?|bachelor of engineering)\b", "B.E."),
    (r"\b(m\.?\s*tech(?:nology)?|master of technology)\b", "M.Tech"),
    (r"\b(m\.?\s*s\.?|master of science)\b", "M.S."),
    (r"\b(bca|bachelor of computer applications)\b", "BCA"),
    (r"\b(mca|master of computer applications)\b", "MCA"),
    (r"\b(b\.?\s*sc\.?|bachelor of science)\b", "B.Sc"),
]

BRANCH_PATTERNS = [
    (r"\b(computer science(?:\s*(?:&|and)\s*engineering)?|cse|comp\.?\s*sci\.?)\b", "Computer Science & Engineering"),
    (r"\b(information technology|it)\b", "Information Technology"),
    (r"\b(artificial intelligence(?:\s*(?:&|and)\s*(?:machine learning|ml))?)\b", "Artificial Intelligence & Machine Learning"),
    (r"\b(data science)\b", "Data Science"),
    (r"\b(electronics(?:\s*(?:&|and)\s*communication)?|ece)\b", "Electronics & Communication Engineering"),
    (r"\b(electrical(?:\s*(?:&|and)\s*electronics)?|eee)\b", "Electrical Engineering"),
    (r"\b(mechanical)\b", "Mechanical Engineering"),
]


def extract_raw_text(file_content: bytes, filename: str) -> str:
    """Extracts raw text string from PDF, DOCX, or text bytes.

    Raises ValueError if file exceeds MAX_RESUME_BYTES or if a PDF/DOCX container
    is malformed/unreadable.
    """
    if len(file_content) > MAX_RESUME_BYTES:
        raise ValueError(
            f"Resume file exceeds maximum allowed size ({MAX_RESUME_BYTES // (1024 * 1024)}MB)."
        )

    lower_name = filename.lower()
    if not file_content:
        return ""

    if lower_name.endswith(".pdf"):
        try:
            reader = pypdf.PdfReader(io.BytesIO(file_content))
            if len(reader.pages) > MAX_PDF_PAGES:
                raise ValueError("Resume PDF exceeds page limit")
            pages_text = []
            for page in reader.pages:
                contents = page.get_contents()
                if contents is not None and len(contents.get_data()) > 5 * 1024 * 1024:
                    raise ValueError("PDF page content exceeds processing limit")
                extracted = page.extract_text(extraction_mode="layout")
                if extracted:
                    pages_text.append(extracted)
            text = "\n".join(pages_text).strip()
            if len(text.encode()) > MAX_RESUME_TEXT:
                raise ValueError("Resume text exceeds processing limit")
            return text
        except Exception as exc:
            raise ValueError("Could not parse PDF document.") from exc

    if lower_name.endswith(".docx"):
        try:
            with zipfile.ZipFile(io.BytesIO(file_content)) as archive:
                if sum(entry.file_size for entry in archive.infolist()) > 20 * 1024 * 1024:
                    raise ValueError("DOCX expanded content exceeds processing limit")
            doc = docx.Document(io.BytesIO(file_content))
            # Preserve paragraph/table ordering in mixed and two-column layouts.
            # https://python-docx.readthedocs.io/en/latest/api/document.html#docx.document.Document.iter_inner_content
            blocks = []
            for item in doc.iter_inner_content():
                if isinstance(item, docx.table.Table):
                    blocks.extend(" | ".join(cell.text for cell in row.cells) for row in item.rows)
                elif item.text:
                    blocks.append(item.text)
            text = "\n".join(blocks).strip()
            if len(text.encode()) > MAX_RESUME_TEXT:
                raise ValueError("Resume text exceeds processing limit")
            return text
        except Exception as exc:
            raise ValueError("Could not parse DOCX document.") from exc

    try:
        return file_content.decode("utf-8").strip()
    except UnicodeDecodeError:
        return file_content.decode("latin-1", errors="replace").strip()


def extract_contact_info(text: str) -> tuple[str, str | None, str | None]:
    """Extracts full name, email, and phone number without inventing defaults."""
    if not text.strip():
        return "", None, None

    email_match = re.search(
        r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Z|a-z]{2,}\b", text
    )
    email = email_match.group(0) if email_match else None

    phone_match = re.search(
        r"(?:(?:\+91[\-\s]?)?[6789]\d{9}|\+?\d{1,3}[\-\s]?\(?\d{3}\)?[\-\s]?\d{3}[\-\s]?\d{4})",
        text,
    )
    phone = phone_match.group(0).strip() if phone_match else None

    lines = [line.strip() for line in text.splitlines() if line.strip()]
    full_name = ""
    skip_markers = (
        "resume",
        "curriculum",
        "vitae",
        "profile",
        "contact",
        "http",
        "education",
        "skills",
        "projects",
        "experience",
    )
    for line in lines[:5]:
        if email and email in line:
            continue
        if phone and phone in line:
            continue
        if any(marker in line.lower() for marker in skip_markers):
            continue
        if re.match(r"^[A-Z][a-zA-Z\s\.\'-]{2,50}$", line):
            full_name = line
            break

    return full_name, email, phone


def is_education_header(value: str) -> bool:
    """Reject column labels, including labels merged by PDF text extraction."""
    words = re.findall(r"[a-z]+", value.casefold())
    labels = {"year", "degree", "exam", "institute", "institution", "cgpa",
              "gpa", "marks", "percentage", "qualification", "course", "board",
              "university", "college", "duration", "score"}
    return bool(words) and all(word in labels for word in words)


def extract_institution(text: str) -> str:
    """Keep candidate names inside a source line/cell; never bridge contacts.

    This conservative development parser does not infer missing institution
    names. Hosted evidence-grounded extraction remains a separate boundary.
    """
    for line in text.splitlines():
        cells = re.split(r"[|;\t]|\s{2,}", line.strip())
        parts = cells if len(cells) > 1 else re.split(r",", line)
        for part in parts:
            candidate = part.strip(" :,-•*\t")
            if not candidate or "@" in candidate or re.search(r"https?://|www\.", candidate, re.IGNORECASE):
                continue
            labelled = re.match(r"^(?:institution|university|college|alma mater)\s*:\s*(.+)$", candidate, re.IGNORECASE)
            if labelled:
                candidate = labelled.group(1).strip()
            else:
                candidate = re.split(r"\s+(?:at|from)\s+", candidate, flags=re.IGNORECASE)[-1].strip()
                if any(re.search(pattern, candidate, re.IGNORECASE) for pattern, _ in DEGREE_PATTERNS):
                    continue
                if not re.search(r"\b(?:University|Institute|College|Academy|School)\b", candidate, re.IGNORECASE) and not re.search(r"\b(?:IIT|IIIT|NIT)\b", candidate):
                    continue
                if re.match(r"^(?:i|we|skills|projects|experience)\b", candidate, re.IGNORECASE):
                    continue
            if is_education_header(candidate):
                continue
            if 3 <= len(candidate) <= 160 and re.search(r"[A-Za-z]", candidate):
                return candidate
    return ""


def extract_education(text: str) -> list[Education]:
    """Extracts explicitly stated education records; preserves unknown subfields."""
    if not text.strip():
        return []

    detected_degree: str | None = None
    for pattern, deg in DEGREE_PATTERNS:
        if re.search(pattern, text, re.IGNORECASE):
            detected_degree = deg
            break

    detected_branch: str | None = None
    for pattern, br in BRANCH_PATTERNS:
        if re.search(pattern, text, re.IGNORECASE):
            detected_branch = br
            break

    education_block = re.search(
        r"(?:^|\n)\s*(?:education|academic background)\s*:?\s*\n([\s\S]*?)(?=\n\s*(?:projects|skills|experience|certifications)\s*:?\s*\n|$)",
        text, re.IGNORECASE,
    )
    scope = education_block[1] if education_block else text
    explicit_years = re.findall(
        r"(?:graduat(?:e|ion|ing)(?:\s+year)?|expected|class of|batch|pass(?:ing)?)[^\n]{0,40}\b(20[0-3][0-9])\b",
        scope, re.IGNORECASE,
    )
    degree_ranges = re.findall(
        r"(?m)^\s*20\d{2}\s*[-–]\s*(20\d{2})[^\n]*(?:bachelor|b\.?\s*tech|b\.?\s*e\b|bca|master|m\.?\s*tech)",
        scope, re.IGNORECASE,
    )
    grad_year = int(explicit_years[-1]) if explicit_years else int(degree_ranges[0]) if degree_ranges else None

    cgpa_val: float | None = None
    max_cgpa = None
    scale_match = re.search(
        r"(?:cgpa|gpa)?[\s:\-]*([0-9]+(?:\.[0-9]{1,2})?)\s*(?:/|out\s+of)\s*(4(?:\.0)?|10(?:\.0)?)\b",
        text,
        re.IGNORECASE,
    )
    if scale_match:
        try:
            candidate_gpa = float(scale_match.group(1))
            candidate_scale = float(scale_match.group(2))
            if 0.0 <= candidate_gpa <= candidate_scale:
                cgpa_val = candidate_gpa
                max_cgpa = candidate_scale
        except ValueError:
            cgpa_val = None
    else:
        cgpa_match = re.search(
            r"(?:cgpa|gpa)[\s:\-]*([0-9](?:\.[0-9]{1,2})?|10(?:\.0)?)\b|\b([0-9](?:\.[0-9]{1,2})?|10(?:\.0)?)\s*(?:cgpa|gpa)\b",
            text,
            re.IGNORECASE,
        )
        if cgpa_match:
            try:
                raw_gpa = cgpa_match.group(1) or cgpa_match.group(2)
                candidate_gpa = float(raw_gpa)
                if 0.0 <= candidate_gpa <= 10.0:
                    cgpa_val = candidate_gpa
            except ValueError:
                cgpa_val = None

    institution = extract_institution(text)

    # Do not fabricate an education record if nothing educational was found
    if not any([detected_degree, detected_branch, grad_year, cgpa_val is not None, institution]):
        return []

    degree_name = detected_degree or ""
    if detected_degree and detected_branch:
        degree_name = f"{detected_degree} in {detected_branch}"

    return [
        Education(
            degree=degree_name,
            institution=institution,
            branch=detected_branch,
            graduation_year=grad_year,
            cgpa=cgpa_val,
            max_cgpa=max_cgpa,
            is_verified=False,
        )
    ]


def extract_skills(text: str) -> list[str]:
    """Extracts known tech stack skills explicitly present in text."""
    if not text.strip():
        return []
    found_skills: set[str] = set()
    for skill in KNOWN_SKILLS:
        escaped = re.escape(skill)
        pattern = rf"(?<!\w){escaped}(?!\w)"
        if re.search(pattern, text, re.IGNORECASE):
            found_skills.add(skill)
    return sorted(found_skills)


def extract_projects(text: str, skills: list[str]) -> list[Project]:
    """Extracts project items only when an explicit Projects section exists."""
    if not text.strip():
        return []

    proj_section_match = re.search(
        r"(?:^|\n)\s*(?:academic\s+projects|key\s+projects|projects)\s*:?\s*\n([\s\S]*?)(?:\n\s*(?:experience|education|skills|certifications|awards|languages|references)\b|$)",
        text,
        re.IGNORECASE,
    )
    if not proj_section_match:
        return []

    proj_text = proj_section_match.group(1).strip()
    if not proj_text:
        return []

    projects: list[Project] = []
    title = ""
    descriptions: list[str] = []

    def finish():
        if not title and not descriptions:
            return
        description = " ".join(descriptions)
        used = [skill for skill in skills if re.search(
            rf"(?<!\w){re.escape(skill)}(?!\w)", title + " " + description, re.IGNORECASE)]
        projects.append(Project(title=title or "Untitled project",
                                description=description[:3500], skills_used=used))

    for line in proj_text.splitlines():
        raw = line.strip()
        if not raw:
            continue
        bullet = bool(re.match(r"^[\u0080-\u009f•*–\-▪▸►◦]", raw))
        clean = re.sub(r"^[\u0080-\u009f•*–\-▪▸►◦]+\s*", "", raw)
        action = bool(re.match(
            r"^(?:built|developed|engineered|secured|designed|planned|collaborated|"
            r"co-led|implemented|created|used|integrated|deployed|worked)\b", clean, re.IGNORECASE))
        heading = not action and (
            (":" in clean and clean.index(":") <= 60) or (not bullet and (
            bool(re.search(r"\(\s*(?:github|demo|live)\s*\)", clean, re.IGNORECASE))
            or (":" in clean and clean.index(":") <= 60)
            or (len(clean) <= 90 and not clean.endswith(".")))))
        if heading:
            finish()
            header, separator, detail = clean.partition(":")
            title = re.sub(r"\(\s*(?:github|demo|live)\s*\)", "", header, flags=re.IGNORECASE)
            title = re.sub(r"\s+(?:January|February|March|April|May|June|July|August|September|October|November|December)\s+20\d{2}.*$", "", title, flags=re.IGNORECASE).strip()
            descriptions = [detail.strip()] if separator and detail.strip() else []
        else:
            descriptions.append(clean)
    finish()
    projects = projects[:10]

    return projects


def extract_experience(text: str) -> list[Experience]:
    """Extracts experience items only when an explicit Experience or Internships section exists."""
    if not text.strip():
        return []

    section_match = re.search(
        r"(?:^|\n)\s*(?:work\s+experience|internship\s+experience|internships|experience|employment)\s*(?::\s*([^\n]*))?\n([\s\S]*?)(?:\n\s*(?:academic\s+projects|key\s+projects|projects|education|skills|certifications|awards|languages|references)\b|$)",
        text,
        re.IGNORECASE,
    )
    if not section_match:
        return []

    header_org = (section_match.group(1) or "").strip()
    body = section_match.group(2).strip()
    lines = [
        line.strip(" •-*–\t")
        for line in body.splitlines()
        if len(line.strip(" •-*–\t")) >= 4
    ]
    if not lines and not header_org:
        return []

    items: list[Experience] = []
    if header_org:
        role_line = lines[0] if lines else ""
        period: str | None = None
        role = role_line
        if "|" in role_line:
            left, right = role_line.split("|", 1)
            role = left.strip()
            period = right.strip() or None
        desc = " ".join(lines[1:3]).strip()
        items.append(
            Experience(
                organization=header_org[:1200],
                role=role[:1200],
                description=desc[:1200],
                period=period[:1200] if period else None,
            )
        )
        return items

    for raw in lines[:6]:
        org = ""
        role = raw
        period = None
        period_match = re.search(r"\(([^()]{3,50})\)\s*$", raw)
        cleaned = raw
        if period_match:
            period = period_match.group(1).strip()
            cleaned = raw[: period_match.start()].strip()
        if "|" in cleaned:
            parts = [p.strip() for p in cleaned.split("|") if p.strip()]
            if len(parts) >= 2:
                org, role = parts[0], parts[1]
            if len(parts) >= 3 and not period:
                period = parts[2]
        elif " — " in cleaned or " - " in cleaned:
            sep = " — " if " — " in cleaned else " - "
            left, right = cleaned.split(sep, 1)
            org, role = left.strip(), right.strip()
        elif " at " in cleaned.lower():
            idx = cleaned.lower().index(" at ")
            role = cleaned[:idx].strip()
            org = cleaned[idx + 4 :].strip()
        items.append(
            Experience(
                organization=org[:1200],
                role=role[:1200],
                description=raw[:1200],
                period=period[:1200] if period else None,
            )
        )
    return items


def parse_profile(
    file_content: bytes,
    filename: str,
    profile_id: str = "prof_default",
) -> Profile:
    """
    Parses resume document (PDF, DOCX, or text) into a validated Profile model.
    Preserves unknown/missing fields without inventing defaults, and marks extracted
    EvidenceFacts and Education entries as unconfirmed (`confirmed_by_user=False`,
    `is_verified=False`) until the student confirms them through the interface.
    """
    raw_text = extract_raw_text(file_content, filename)

    full_name, email, phone = extract_contact_info(raw_text)
    education = extract_education(raw_text)
    skills = extract_skills(raw_text)
    projects = extract_projects(raw_text, skills)
    experience = extract_experience(raw_text)

    extracted_facts: list[EvidenceFact] = []

    if full_name:
        extracted_facts.append(
            EvidenceFact(
                fact_id=f"{profile_id}_fact_name",
                fact_type="identity",
                text=f"Candidate full name is {full_name}",
                source_doc=filename,
                confidence=0.9,
                confirmed_by_user=False,
            )
        )
    if email:
        extracted_facts.append(
            EvidenceFact(
                fact_id=f"{profile_id}_fact_email",
                fact_type="contact",
                text=f"Contact email is {email}",
                source_doc=filename,
                confidence=0.95,
                confirmed_by_user=False,
            )
        )

    for idx, edu in enumerate(education):
        if edu.degree or edu.institution:
            label = " from ".join(part for part in (edu.degree, edu.institution) if part)
            extracted_facts.append(
                EvidenceFact(
                    fact_id=f"{profile_id}_fact_edu_{idx}_degree",
                    fact_type="education",
                    text=f"Education: {label}",
                    source_doc=filename,
                    confidence=0.85,
                    confirmed_by_user=False,
                )
            )
        if edu.graduation_year is not None:
            extracted_facts.append(
                EvidenceFact(
                    fact_id=f"{profile_id}_fact_edu_{idx}_grad_year",
                    fact_type="education",
                    text=f"Graduation year is {edu.graduation_year}",
                    source_doc=filename,
                    confidence=0.85,
                    confirmed_by_user=False,
                )
            )
        if edu.cgpa is not None:
            extracted_facts.append(
                EvidenceFact(
                    fact_id=f"{profile_id}_fact_edu_{idx}_cgpa",
                    fact_type="education_metric",
                    text=f"Academic CGPA is {edu.cgpa}" + (f" out of {edu.max_cgpa}" if edu.max_cgpa is not None else "; grading scale not stated"),
                    source_doc=filename,
                    confidence=0.9,
                    confirmed_by_user=False,
                )
            )

    for skill in skills:
        safe_skill_id = re.sub(r"[^a-zA-Z0-9_]", "", skill.lower())
        extracted_facts.append(
            EvidenceFact(
                fact_id=f"{profile_id}_fact_skill_{safe_skill_id}",
                fact_type="skill",
                text=f"Proficient and experienced in {skill}",
                source_doc=filename,
                confidence=0.9,
                confirmed_by_user=False,
            )
        )

    for idx, proj in enumerate(projects):
        suffix = f" using {', '.join(proj.skills_used)}" if proj.skills_used else ""
        extracted_facts.append(
            EvidenceFact(
                fact_id=f"{profile_id}_fact_proj_{idx}",
                fact_type="project_achievement",
                text=f"Built project '{proj.title}': {proj.description[:120]}{suffix}",
                source_doc=filename,
                confidence=0.85,
                confirmed_by_user=False,
            )
        )

    for idx, exp in enumerate(experience):
        label = " — ".join(part for part in (exp.role, exp.organization) if part) or exp.description[:120]
        if label:
            extracted_facts.append(
                EvidenceFact(
                    fact_id=f"{profile_id}_fact_exp_{idx}",
                    fact_type="experience",
                    text=f"Experience: {label}",
                    source_doc=filename,
                    confidence=0.85,
                    confirmed_by_user=False,
                )
            )

    return Profile(
        confirmed_by_user=False,
        profile_id=profile_id,
        full_name=full_name,
        email=email or "",
        phone=phone,
        education=education,
        skills=skills,
        projects=projects,
        experience=experience,
        confirmed_facts=extracted_facts,
        updated_at=datetime.now(UTC),
    )
