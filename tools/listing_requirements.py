"""Conservative normalization of explicit, quoted posting requirements.

No dates, scales or qualifications are inferred. Unhandled academic/authorization
clauses force review. This extractor is not a complete interpretation of a job ad.
"""

from __future__ import annotations

import re
from datetime import datetime

from tools.schemas import Listing

DATE_CUE = r"(?:application\s+deadline|deadline|apply\s+by|applications?\s+close(?:s)?(?:\s+on)?|closing\s+date)\s*:?\s*"
SKILLS = (
    "Python",
    "SQL",
    "JavaScript",
    "TypeScript",
    "Java",
    "React",
    "PyTorch",
    "TensorFlow",
    "Docker",
    "Kubernetes",
    "Git",
    "C++",
)
ACADEMIC = re.compile(
    r"\b(?:degree|bachelor|master|ph\.?d|enrolled|pursuing|majoring|citizenship|citizen|clearance|sponsorship|work\s+authori[sz]ation|authori[sz]ed\s+to\s+work|right\s+to\s+work)\b",
    re.IGNORECASE,
)


# Ignore protected characteristics only inside an explicit nondiscrimination
# list. A separate work-authorization clause on the same line still applies.
PROTECTED_LIST = re.compile(
    r"\bregardless of\s+(?:(?:race|colou?r|ancestry|religion|sex|national origin|"
    r"sexual orientation|age|citizenship|marital status|disability|gender identity"
    r"(?:/expression)?|veteran status)\b(?:\s*,\s*|\s+or\s+)?)+",
    re.IGNORECASE,
)


def is_internship(listing: Listing) -> bool:
    return bool(re.search(r"\bintern(?:ship)?\b", listing.title, re.IGNORECASE)) or any(
        value.casefold()
        in {"source commitment: intern", "source commitment: internship"}
        for value in listing.source_evidence
    )


def normalize_listing_requirements(listing: Listing) -> Listing:
    updates = {}
    quotes = []
    text = listing.description[:64_000]
    # Accept explicit calendar dates only, never updated_at or a posting's year.
    dates = []
    patterns = [
        (DATE_CUE + r"(20\d{2}-\d{2}-\d{2})\b", "%Y-%m-%d"),
        (DATE_CUE + r"([A-Za-z]+\s+\d{1,2},?\s+20\d{2})\b", None),
    ]
    for pattern, fmt in patterns:
        for match in re.finditer(pattern, text, re.IGNORECASE):
            raw = match[1].replace(",", "")
            for date_format in [fmt] if fmt else ["%B %d %Y", "%b %d %Y"]:
                try:
                    dates.append(datetime.strptime(raw, date_format).date().isoformat())
                    quotes.append(match[0])
                    break
                except ValueError:
                    continue
    dates = sorted(set(dates))
    if not listing.deadline and len(dates) == 1:
        updates["deadline"] = dates[0]
    review = listing.requirements_review_required or len(dates) > 1
    if (
        listing.deadline
        and dates
        and any(value != listing.deadline[:10] for value in dates)
    ):
        review = True

    review_quotes = []
    years = set()
    required, preferred = [], []
    for line in re.split(r"[\n;]", text):
        line = line.strip()
        if not line:
            continue
        # Academic level, related disciplines and legal work conditions are not
        # interpreted by the limited typed fields below; never silently ignore.
        if ACADEMIC.search(PROTECTED_LIST.sub("", line)):
            review = True
            review_quotes.append("Eligibility clause: " + line[:500])
        optional = bool(
            re.search(
                r"\b(?:preferred|bonus|nice\s+to\s+have|not\s+required)\b",
                line,
                re.IGNORECASE,
            )
        )
        gpa = re.search(
            r"\b(?:minimum|min\.?|at\s+least)\s+(?:CGPA|GPA)\s*(?:of|:|>=)?\s*(\d+(?:\.\d+)?)\s*(?:/\s*(\d+(?:\.\d+)?))?",
            line,
            re.IGNORECASE,
        )
        if gpa and not optional:
            value, scale = float(gpa[1]), float(gpa[2]) if gpa[2] else None
            if listing.min_gpa is None:
                updates.update(min_gpa=value, min_gpa_scale=scale)
            elif listing.min_gpa != value or listing.min_gpa_scale != scale:
                review = True
            quotes.append(gpa[0])
        elif (
            re.search(
                r"\b(?:minimum|min\.?|at\s+least)\b.*\b(?:GPA|CGPA)\b",
                line,
                re.IGNORECASE,
            )
            and not optional
        ):
            review = True
        graduation = re.search(
            r"\b(?:graduat(?:e|ing|ion)|class\s+of|batch\s+of)[^.\n]{0,100}",
            line,
            re.IGNORECASE,
        )
        if graduation and not optional:
            found = {int(value) for value in re.findall(r"\b20\d{2}\b", graduation[0])}
            if found:
                years.update(found)
                quotes.append(graduation[0])
                if (
                    re.search(
                        r"\b(?:between|through|to)\b|\d\s*[-–]\s*20", graduation[0]
                    )
                    and len(found) == 2
                ):
                    low, high = sorted(found)
                    if high - low <= 6:
                        years.update(range(low, high + 1))
                    else:
                        review = True
            else:
                review = True
        if re.search(
            r"\b(?:required|must|proficien\w*|experience|knowledge|familiar\w*|skills)\b",
            line,
            re.IGNORECASE,
        ):
            for skill in SKILLS:
                if re.search(
                    r"(?<!\w)" + re.escape(skill) + r"(?!\w)", line, re.IGNORECASE
                ):
                    (preferred if optional else required).append(skill)
                    quotes.append(line[:1200])
    if years and not listing.eligible_years:
        updates["eligible_years"] = sorted(years)
    if required and not listing.required_skills:
        updates["required_skills"] = list(dict.fromkeys(required))
    if preferred and not listing.preferred_skills:
        updates["preferred_skills"] = list(dict.fromkeys(preferred))
    updates["requirements_review_required"] = review
    updates["source_evidence"] = list(
        dict.fromkeys(
            [
                *review_quotes,
                *listing.source_evidence,
                *("Requirement quote: " + quote for quote in quotes),
            ]
        )
    )[:20]
    return Listing.model_validate({**listing.model_dump(), **updates})
