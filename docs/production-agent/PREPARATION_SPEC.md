# Interview preparation acceptance contract

The existing Apply page gains a collapsible preparation panel. It keeps the current visual design, works independently of application submission, and never records an application or approval.

1. A confirmed owned profile and a selected real/imported listing are required. Preparation may cover an unknown/expired listing for learning; that does not make it eligible for application.
2. The student explicitly consents to sending selected profile evidence, the role description and submitted answers to the configured hosted model. Contact details and the original résumé file are excluded. No deterministic questions or simulated scores are returned when model access is unavailable.
3. Generate three personalized questions and a bounded rubric. Every topic references a server-built identifier from required or confirmed skills. Evidence status remains confirmed, explicitly absent or unknown; unknown does not mean missing skill. Model text must be general interview/practice questions, not invented claims about the student's history. URLs are not generated.
4. Validate rubric assessment using exactly the server-supplied criterion IDs. A met/partial judgment requires a verbatim excerpt of the submitted answer. Compute scores on the server, show raw criterion counts and coverage, exclude uncertain criteria, and label all feedback advisory, not a validated competency/employment decision.
5. Persist sessions and assessments in the configured SQLite/Neon backend, scoped to workspace and profile snapshot. Isolation, idempotent retries, expiration, export and deletion are tested. New data shares the existing managed deletion boundary. Per-user/provider usage is bounded atomically in the shared database, not process memory.
6. UI states: consent needed, working, unavailable, questions ready, assessment pending, assessment ready, expired and profile changed. Text remains React-escaped; changes of profile/listing invalidate stale responses. Final browser inspection covers these controls; mocked model contracts are labeled separately from blocked live provider verification.

Primary interfaces: strict Pydantic schemas through the existing hosted adapter; atomic UPSERT documented by SQLite and PostgreSQL. No new external dependency/provider is added.
