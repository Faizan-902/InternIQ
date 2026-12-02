# P04 AI & Deterministic Resume Intelligence Verification

**Owner:** Sadiqua Parween (Team HumanBot)  
**Date:** 2026-12-02

## 1. Extraction & Guardrail Architecture

- **Primary Quote-Grounded Extractor (`tools/resume_intelligence.py` — `extract_profile_ai`):** Extracts `full_name`, `email`, `phone`, `education` (with optional `gpa` and explicit `grading_scale`), `skills`, `projects`, and `experience`, rejecting any structured field whose quote cannot be found verbatim in the source text (`ModelFailure("resume_evidence_mismatch")`) and refusing external model calls unless explicit student consent (`consent_to_hosted_processing=True`) is recorded.
- **Deterministic Fallback Parity (`tools/parser.py` — `parse_profile`):** Extracts contact info, `education` (preserving `max_cgpa=None` whenever scale is unstated), `skills`, `projects`, and `experience` (`extract_experience()`), marking every extracted item and `EvidenceFact` unconfirmed (`confirmed_by_user=False`, `is_verified=False`) until explicit student confirmation.
- **OCR Scope & Scanned Document Boundary:** OCR for image-only PDFs or scanned photos is explicitly **not implemented / out of scope**. Blank or image-only PDFs containing no extractable text layer raise `ModelFailure("resume_text_unavailable_ocr_required")` in `extract_profile_ai()` and yield empty qualifications in `parse_profile()` without fabricating facts.

## 2. Automated Verification Coverage

- Multi-format extraction across plain text, multi-section DOCX (`python-docx` preserving paragraph + table document order for two-column/mixed layouts), and PDF containers (`pypdf`, enforcing `MAX_PDF_PAGES=15` and `MAX_RESUME_BYTES=10 MB`).
- Adversarial prompt-injection resilience (system instruction isolation), quote-grounding rejection on mismatched `education`, `skills`, and `experience` payloads, ambiguous <=4.0 GPA scale preservation (`max_cgpa=None`), and unconfirmed-claim isolation in `ClaimVerifier`.

## 3. Open Human Validation Dependency

- **External Student Résumé Audit:** Collecting diverse external student résumés under privacy consent and obtaining **independent human accuracy checks** across all extracted academic, skill, project, and experience fields cannot be completed by automated synthetic tests alone and remains open for consented human evaluation.
