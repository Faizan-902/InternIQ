# InternIQ local completion deliverables

Updated 3 December 2026. The PDFs reflect the latest local implementation and measured software checks. Original source PDFs are preserved in assets/. The report has five pages (including a verification/reference appendix); the presentation has eight slides.

Editable sources: build_documents.py, verification.json, assets/, and the two HTML prose files. Rebuild with `uv run --no-project --python 3.11 --with pymupdf python build_documents.py`. HTML contains editable text, not a native PPTX or Word layout. Rendered page previews are in rendered/.

Actual checks: 552 tests on native ARM64 and emulated AMD64 Linux, 66 frontend tests, 27 combined-service checks, TypeScript/lint/build passed. Linux model inference ran offline as non-root. Synthetic fault outcomes: 7 recoveries and 3 safe escalations; recovery alone is 70%, below the proposed 90% target. No real participant or independent-label results exist.

This Desktop copy contains the current unpublished code at ../../ (the InternIQ project root). It was synchronized from codex/production-agent-local onto the existing codex/production-readiness working folder without committing or pushing. Current detailed evidence: docs/production-agent/CURRENT_STATUS.md; setup/remaining live acceptance: docs/production-agent/RELEASE_RUNBOOK.md under the project root. No commit, push, hosted migration or deployment was performed in this increment.

Actual Gemini component, combined and browser checks have passed with synthetic applicant data. Two real goal-specific employer-feed graph runs passed; all 35 current internships lacked deadlines, so no live eligible packet is claimed. CPU image sizes: 2.54 GB ARM64 and 688 MB AMD64. The Vercel release candidate is schema-checked, not deployed. Remaining: approved publication/migration/deployment, complete hosted acceptance and operations, authorized broad query search, real participant collection, individual contribution/AI-use confirmation and course report-length rule. See Correction_Log.md and Reference_Audit.md for document boundaries.
