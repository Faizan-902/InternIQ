"""
Application Tracker and Workspace-Isolated Persistence Module
Owner: Sadiqua Parween (Team HumanBot)
Specification: Technical Report Section 7, Table 6, FR-10, FR-11

Implements workspace-scoped persistence over local SQLite or hosted Neon Postgres
for profiles, preferences, opportunities, runs, drafts, approvals, tracker events,
feedback, and audit logs.
"""

from __future__ import annotations

import json
import uuid
from datetime import datetime
from typing import Any

from tools.persistence import (
    NeonPostgresBackend,
    SQLiteBackend,
    TrackerCheckpointSaver,
    create_persistence_backend,
)
from tools.schemas import (
    ApplicationDraft,
    Approval,
    ClaimAudit,
    Education,
    EvidenceFact,
    Experience,
    Listing,
    Preference,
    Profile,
    Project,
    TrackerEvent,
    UserDecision,
    WorkMode,
)


class ApplicationTracker:
    def __init__(
        self,
        db_path: str = "interniq.db",
        *,
        workspace_id: str = "default",
        database_url: str | None = None,
        backend: SQLiteBackend | NeonPostgresBackend | None = None,
    ):
        self.db_path = db_path
        self.workspace_id = workspace_id or "default"
        self.backend = backend or create_persistence_backend(
            db_path=db_path, database_url=database_url
        )
        self._init_db()
        from tools.preparation_store import initialize_preparation_schema
        initialize_preparation_schema(self.backend)
        from tools.jobs import initialize_job_schema
        initialize_job_schema(self.backend)
        from tools.workspace_lifecycle import install_workspace_guards
        install_workspace_guards(self.backend, (
            "tracker_events", "profiles", "preferences", "opportunities", "runs",
            "drafts", "approvals", "feedback", "audit_log",
        ))

    def _ws(self, workspace_id: str | None) -> str:
        return (workspace_id or self.workspace_id or "default").strip() or "default"

    def create_checkpointer(self) -> TrackerCheckpointSaver:
        """Returns a durable LangGraph checkpointer backed by this tracker's database."""
        return TrackerCheckpointSaver(self.backend)

    def _init_db(self) -> None:
        audit_id_col = (
            "audit_id SERIAL PRIMARY KEY"
            if self.backend.dialect == "postgres"
            else "audit_id INTEGER PRIMARY KEY AUTOINCREMENT"
        )
        with self.backend.transaction() as conn:
            conn.execute("""
                CREATE TABLE IF NOT EXISTS tracker_events (
                    event_id TEXT PRIMARY KEY,
                    workspace_id TEXT NOT NULL DEFAULT 'default',
                    opportunity_id TEXT NOT NULL,
                    event_type TEXT NOT NULL,
                    event_time TEXT NOT NULL,
                    user_confirmed INTEGER NOT NULL,
                    idempotency_key TEXT UNIQUE NOT NULL,
                    notes TEXT
                )
            """)
            conn.execute("""
                CREATE TABLE IF NOT EXISTS profiles (
                    profile_id TEXT PRIMARY KEY,
                    workspace_id TEXT NOT NULL DEFAULT 'default',
                    full_name TEXT NOT NULL,
                    email TEXT NOT NULL,
                    phone TEXT,
                    education_json TEXT NOT NULL,
                    skills_json TEXT NOT NULL,
                    projects_json TEXT NOT NULL,
                    confirmed_facts_json TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    absent_skills_json TEXT NOT NULL DEFAULT '[]'
                )
            """)
            conn.execute("""
                CREATE TABLE IF NOT EXISTS preferences (
                    pref_key TEXT PRIMARY KEY,
                    workspace_id TEXT NOT NULL DEFAULT 'default',
                    profile_id TEXT NOT NULL,
                    target_roles_json TEXT NOT NULL,
                    domains_json TEXT NOT NULL,
                    locations_json TEXT NOT NULL,
                    work_modes_json TEXT NOT NULL,
                    min_stipend REAL,
                    constraints_json TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                )
            """)
            conn.execute("""
                CREATE TABLE IF NOT EXISTS opportunities (
                    opportunity_id TEXT PRIMARY KEY,
                    workspace_id TEXT NOT NULL DEFAULT 'default',
                    source_id TEXT NOT NULL,
                    source_record_id TEXT NOT NULL,
                    canonical_url TEXT NOT NULL,
                    title TEXT NOT NULL,
                    organization TEXT NOT NULL,
                    description TEXT NOT NULL,
                    locations_json TEXT NOT NULL,
                    work_mode TEXT NOT NULL,
                    deadline TEXT,
                    eligibility_text TEXT,
                    min_gpa REAL,
                    eligible_branches_json TEXT NOT NULL,
                    eligible_years_json TEXT NOT NULL,
                    required_skills_json TEXT NOT NULL,
                    preferred_skills_json TEXT NOT NULL,
                    stipend REAL,
                    currency TEXT NOT NULL,
                    retrieved_at TEXT NOT NULL,
                    content_hash TEXT NOT NULL,
                    required_skill_weights_json TEXT NOT NULL DEFAULT '{}'
                )
            """)
            conn.execute("""
                CREATE TABLE IF NOT EXISTS runs (
                    run_id TEXT PRIMARY KEY,
                    workspace_id TEXT NOT NULL DEFAULT 'default',
                    profile_id TEXT NOT NULL,
                    goal TEXT NOT NULL DEFAULT '',
                    plan_json TEXT NOT NULL DEFAULT '{}',
                    status TEXT NOT NULL,
                    limits_json TEXT NOT NULL DEFAULT '{}',
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                )
            """)
            conn.execute("""
                CREATE TABLE IF NOT EXISTS drafts (
                    draft_id TEXT PRIMARY KEY,
                    workspace_id TEXT NOT NULL DEFAULT 'default',
                    opportunity_id TEXT NOT NULL,
                    profile_id TEXT NOT NULL,
                    version INTEGER NOT NULL,
                    resume_bullets_json TEXT NOT NULL,
                    cover_letter TEXT NOT NULL,
                    claims_json TEXT NOT NULL,
                    is_fully_grounded INTEGER NOT NULL,
                    created_at TEXT NOT NULL,
                    approved_at TEXT,
                    generation_metadata_json TEXT NOT NULL DEFAULT '{}'
                )
            """)
            conn.execute("""
                CREATE TABLE IF NOT EXISTS approvals (
                    approval_id TEXT PRIMARY KEY,
                    run_id TEXT NOT NULL,
                    workspace_id TEXT NOT NULL DEFAULT 'default',
                    opportunity_id TEXT NOT NULL,
                    action TEXT NOT NULL,
                    user_decision TEXT NOT NULL,
                    decided_at TEXT NOT NULL,
                    edited_fields_json TEXT NOT NULL DEFAULT '{}',
                    approval_token TEXT
                )
            """)
            conn.execute("""
                CREATE TABLE IF NOT EXISTS feedback (
                    feedback_id TEXT PRIMARY KEY,
                    workspace_id TEXT NOT NULL DEFAULT 'default',
                    opportunity_id TEXT NOT NULL,
                    label TEXT NOT NULL,
                    reason TEXT,
                    created_at TEXT NOT NULL
                )
            """)
            conn.execute(f"""
                CREATE TABLE IF NOT EXISTS audit_log (
                    {audit_id_col},
                    workspace_id TEXT NOT NULL DEFAULT 'default',
                    action TEXT NOT NULL,
                    actor TEXT NOT NULL,
                    timestamp TEXT NOT NULL,
                    details TEXT
                )
            """)

        # Commit table creation before inspecting schema columns (important for Neon HTTP).
        migrations = (
            ("profiles", "confirmed_by_user", "INTEGER NOT NULL DEFAULT 0"),
            ("profiles", "experience_json", "TEXT NOT NULL DEFAULT '[]'"),
            ("profiles", "extraction_metadata_json", "TEXT NOT NULL DEFAULT '{}'"),
            ("profiles", "absent_skills_json", "TEXT NOT NULL DEFAULT '[]'"),
            ("profiles", "workspace_id", "TEXT NOT NULL DEFAULT 'default'"),
            ("opportunities", "required_skill_weights_json", "TEXT NOT NULL DEFAULT '{}'"),
            ("opportunities", "workspace_id", "TEXT NOT NULL DEFAULT 'default'"),
            ("opportunities", "snapshot_json", "TEXT"),
            ("drafts", "generation_metadata_json", "TEXT NOT NULL DEFAULT '{}'"),
            ("drafts", "workspace_id", "TEXT NOT NULL DEFAULT 'default'"),
            ("drafts", "approved_at", "TEXT"),
            ("tracker_events", "workspace_id", "TEXT NOT NULL DEFAULT 'default'"),
            ("feedback", "workspace_id", "TEXT NOT NULL DEFAULT 'default'"),
            ("audit_log", "workspace_id", "TEXT NOT NULL DEFAULT 'default'"),
        )
        with self.backend.transaction() as conn:
            for table_name, column_name, col_def in migrations:
                columns = self.backend.table_columns(table_name)
                if columns and column_name not in columns:
                    conn.execute(f"ALTER TABLE {table_name} ADD COLUMN {column_name} {col_def}")

    # =========================================================================
    # Tracker Events (Human Approval Gate & Idempotency)
    # =========================================================================

    def record_event(self, event: TrackerEvent, workspace_id: str | None = None) -> bool:
        """
        Records an application lifecycle event atomically and idempotently with
        explicit student confirmation and strict workspace/idempotency conflict checks.
        """
        if not event.user_confirmed:
            raise ValueError("Tracker event requires explicit student confirmation.")

        ws = self._ws(workspace_id)
        event_type_val = event.event_type.value if hasattr(event.event_type, "value") else str(event.event_type)

        with self.backend.transaction() as conn:
            existing_cur = conn.execute(
                "SELECT event_id, workspace_id, opportunity_id, event_type FROM tracker_events WHERE idempotency_key = ?",
                (event.idempotency_key,),
            )
            existing = existing_cur.fetchone()
            if existing is not None:
                ex = dict(existing)
                if ex["workspace_id"] != ws:
                    raise PermissionError("Idempotency key belongs to another workspace.")
                if ex["opportunity_id"] != event.opportunity_id or ex["event_type"] != event_type_val:
                    raise ValueError(
                        "Idempotency key conflict: already used for a different opportunity or event type."
                    )
                return True

            conn.execute(
                """
                INSERT INTO tracker_events
                (event_id, workspace_id, opportunity_id, event_type, event_time, user_confirmed, idempotency_key, notes)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    event.event_id,
                    ws,
                    event.opportunity_id,
                    event_type_val,
                    event.event_time.isoformat(),
                    1 if event.user_confirmed else 0,
                    event.idempotency_key,
                    event.notes,
                ),
            )
            conn.execute(
                """
                INSERT INTO audit_log (workspace_id, action, actor, timestamp, details)
                VALUES (?, ?, ?, ?, ?)
                """,
                (
                    ws,
                    "RECORD_EVENT",
                    "student",
                    datetime.utcnow().isoformat(),
                    json.dumps({
                        "event_id": event.event_id,
                        "type": str(event.event_type),
                        "opportunity_id": event.opportunity_id,
                        "workspace_id": ws,
                    }),
                ),
            )
        return True

    def record_authoritative_event(
        self,
        *,
        event: TrackerEvent,
        workspace_id: str | None = None,
        listing: Listing | None = None,
        approval: Approval | None = None,
        draft: ApplicationDraft | None = None,
    ) -> bool:
        """
        Atomically validates ownership, confirmation, optional grounded approval,
        and idempotency before recording an authoritative tracker event.
        """
        if not event.user_confirmed:
            raise ValueError("Tracker event requires explicit student confirmation.")
        ws = self._ws(workspace_id)
        if approval is not None:
            if approval.user_decision != UserDecision.APPROVE:
                raise PermissionError("Approval decision must be APPROVE.")
            if approval.opportunity_id != event.opportunity_id:
                raise PermissionError("Approval opportunity mismatch.")
        if draft is not None:
            if not draft.is_fully_grounded:
                raise ValueError("Draft must be fully grounded before recording approval.")
            if draft.opportunity_id != event.opportunity_id:
                raise PermissionError("Draft opportunity mismatch.")

        event_type_val = event.event_type.value if hasattr(event.event_type, "value") else str(event.event_type)
        with self.backend.transaction() as conn:
            existing_cur = conn.execute(
                "SELECT event_id, workspace_id, opportunity_id, event_type FROM tracker_events WHERE idempotency_key = ?",
                (event.idempotency_key,),
            )
            existing = existing_cur.fetchone()
            if existing is not None:
                ex = dict(existing)
                if ex["workspace_id"] != ws:
                    raise PermissionError("Idempotency key belongs to another workspace.")
                if ex["opportunity_id"] != event.opportunity_id or ex["event_type"] != event_type_val:
                    raise ValueError(
                        "Idempotency key conflict: already used for a different opportunity or event type."
                    )
                return True

            if listing is not None:
                l_storage_id = listing.listing_id if ws == "default" else f"{ws}::{listing.listing_id}"
                conn.execute(
                    """
                    INSERT INTO opportunities
                    (opportunity_id, workspace_id, source_id, source_record_id, canonical_url, title, organization, description,
                     locations_json, work_mode, deadline, eligibility_text, min_gpa, eligible_branches_json,
                     eligible_years_json, required_skills_json, preferred_skills_json, stipend, currency, retrieved_at, content_hash, required_skill_weights_json)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(opportunity_id) DO NOTHING
                    """,
                    (
                        l_storage_id,
                        ws,
                        listing.source_id,
                        listing.source_record_id,
                        listing.canonical_url,
                        listing.title,
                        listing.organization,
                        listing.description,
                        json.dumps(listing.locations),
                        listing.work_mode.value if hasattr(listing.work_mode, "value") else str(listing.work_mode),
                        listing.deadline,
                        listing.eligibility_text,
                        listing.min_gpa,
                        json.dumps(listing.eligible_branches),
                        json.dumps(listing.eligible_years),
                        json.dumps(listing.required_skills),
                        json.dumps(listing.preferred_skills),
                        listing.stipend,
                        listing.currency,
                        listing.retrieved_at.isoformat(),
                        listing.content_hash,
                        json.dumps(listing.required_skill_weights),
                    ),
                )

            if approval is not None:
                conn.execute(
                    """
                    INSERT INTO approvals
                    (approval_id, run_id, workspace_id, opportunity_id, action, user_decision, decided_at, edited_fields_json, approval_token)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        f"apr_{uuid.uuid4().hex[:12]}",
                        approval.run_id,
                        ws,
                        approval.opportunity_id,
                        approval.action,
                        approval.user_decision.value,
                        approval.decided_at.isoformat(),
                        json.dumps(approval.edited_fields),
                        approval.approval_token,
                    ),
                )

            conn.execute(
                """
                INSERT INTO tracker_events
                (event_id, workspace_id, opportunity_id, event_type, event_time, user_confirmed, idempotency_key, notes)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    event.event_id,
                    ws,
                    event.opportunity_id,
                    event_type_val,
                    event.event_time.isoformat(),
                    1,
                    event.idempotency_key,
                    event.notes,
                ),
            )
            conn.execute(
                """
                INSERT INTO audit_log (workspace_id, action, actor, timestamp, details)
                VALUES (?, ?, ?, ?, ?)
                """,
                (
                    ws,
                    "RECORD_AUTHORITATIVE_EVENT",
                    "student",
                    datetime.utcnow().isoformat(),
                    json.dumps({
                        "event_id": event.event_id,
                        "type": event_type_val,
                        "opportunity_id": event.opportunity_id,
                        "workspace_id": ws,
                    }),
                ),
            )
        return True

    def get_events(
        self, opportunity_id: str | None = None, workspace_id: str | None = None
    ) -> list[dict[str, Any]]:
        ws = self._ws(workspace_id)
        if opportunity_id:
            return self.backend.fetchall(
                "SELECT * FROM tracker_events WHERE workspace_id = ? AND opportunity_id = ? ORDER BY event_time DESC",
                (ws, opportunity_id),
            )
        return self.backend.fetchall(
            "SELECT * FROM tracker_events WHERE workspace_id = ? ORDER BY event_time DESC",
            (ws,),
        )

    # =========================================================================
    # Profile & Preference Persistence (Workspace-Isolated)
    # =========================================================================

    def save_profile(self, profile: Profile, workspace_id: str | None = None) -> bool:
        """Saves or updates candidate Profile scoped to workspace."""
        ws = self._ws(workspace_id)
        storage_id = profile.profile_id if ws == "default" else f"{ws}::{profile.profile_id}"
        self.backend.execute(
            """
            INSERT INTO profiles
            (profile_id, workspace_id, full_name, email, phone, education_json, skills_json, projects_json, confirmed_facts_json, updated_at, absent_skills_json, experience_json, extraction_metadata_json, confirmed_by_user)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(profile_id) DO UPDATE SET
            workspace_id=excluded.workspace_id,
            full_name=excluded.full_name,
            email=excluded.email,
            phone=excluded.phone,
            education_json=excluded.education_json,
            skills_json=excluded.skills_json,
            absent_skills_json=excluded.absent_skills_json,
            projects_json=excluded.projects_json,
            experience_json=excluded.experience_json,
            extraction_metadata_json=excluded.extraction_metadata_json,
            confirmed_by_user=excluded.confirmed_by_user,
            confirmed_facts_json=excluded.confirmed_facts_json,
            updated_at=excluded.updated_at
            """,
            (
                storage_id,
                ws,
                profile.full_name,
                profile.email,
                profile.phone,
                json.dumps([e.model_dump() for e in profile.education]),
                json.dumps(profile.skills),
                json.dumps([p.model_dump() for p in profile.projects]),
                json.dumps([f.model_dump() for f in profile.confirmed_facts]),
                profile.updated_at.isoformat(),
                json.dumps(profile.absent_skills),
                json.dumps([entry.model_dump() for entry in profile.experience]),
                json.dumps(profile.extraction_metadata),
                int(profile.confirmed_by_user),
            ),
        )
        return True

    def _row_to_profile(self, row: dict[str, Any], ws: str) -> Profile:
        pid = str(row["profile_id"])
        prefix = f"{ws}::"
        if ws != "default" and pid.startswith(prefix):
            pid = pid[len(prefix):]
        return Profile(
            profile_id=pid,
            confirmed_by_user=bool(row.get("confirmed_by_user", 0)),
            full_name=row["full_name"],
            email=row["email"],
            phone=row["phone"],
            education=[Education(**e) for e in json.loads(row["education_json"])],
            skills=json.loads(row["skills_json"]),
            absent_skills=json.loads(row.get("absent_skills_json") or "[]"),
            projects=[Project(**p) for p in json.loads(row["projects_json"])],
            experience=[Experience(**e) for e in json.loads(row.get("experience_json") or "[]")],
            extraction_metadata=json.loads(row.get("extraction_metadata_json") or "{}"),
            confirmed_facts=[EvidenceFact(**f) for f in json.loads(row["confirmed_facts_json"])],
            updated_at=datetime.fromisoformat(row["updated_at"]),
        )

    def get_profile(self, profile_id: str | None = None, workspace_id: str | None = None) -> Profile | None:
        """Retrieves candidate Profile by ID or the active workspace profile."""
        ws = self._ws(workspace_id)
        if profile_id is None:
            row = self.backend.fetchone(
                "SELECT * FROM profiles WHERE workspace_id = ? ORDER BY updated_at DESC LIMIT 1",
                (ws,),
            )
        else:
            storage_id = profile_id if ws == "default" else f"{ws}::{profile_id}"
            row = self.backend.fetchone(
                "SELECT * FROM profiles WHERE workspace_id = ? AND (profile_id = ? OR profile_id = ?)",
                (ws, storage_id, profile_id),
            )
        if not row:
            return None
        return self._row_to_profile(row, ws)

    def save_preference(self, preference: Preference, workspace_id: str | None = None) -> bool:
        """Saves or updates candidate Preference scoped to workspace."""
        ws = self._ws(workspace_id)
        pref_key = f"{ws}::{preference.profile_id}"
        self.backend.execute(
            """
            INSERT INTO preferences
            (pref_key, workspace_id, profile_id, target_roles_json, domains_json, locations_json,
             work_modes_json, min_stipend, constraints_json, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(pref_key) DO UPDATE SET
            target_roles_json=excluded.target_roles_json,
            domains_json=excluded.domains_json,
            locations_json=excluded.locations_json,
            work_modes_json=excluded.work_modes_json,
            min_stipend=excluded.min_stipend,
            constraints_json=excluded.constraints_json,
            updated_at=excluded.updated_at
            """,
            (
                pref_key,
                ws,
                preference.profile_id,
                json.dumps(preference.target_roles),
                json.dumps(preference.domains),
                json.dumps(preference.locations),
                json.dumps([m.value if hasattr(m, "value") else str(m) for m in preference.work_modes]),
                preference.min_stipend,
                json.dumps(preference.constraints),
                datetime.utcnow().isoformat(),
            ),
        )
        return True

    def get_preference(self, profile_id: str | None = None, workspace_id: str | None = None) -> Preference | None:
        """Retrieves candidate Preference for workspace."""
        ws = self._ws(workspace_id)
        if profile_id is None:
            row = self.backend.fetchone(
                "SELECT * FROM preferences WHERE workspace_id = ? ORDER BY updated_at DESC LIMIT 1",
                (ws,),
            )
        else:
            row = self.backend.fetchone(
                "SELECT * FROM preferences WHERE workspace_id = ? AND profile_id = ?",
                (ws, profile_id),
            )
        if not row:
            return None
        return Preference(
            profile_id=row["profile_id"],
            target_roles=json.loads(row["target_roles_json"]),
            domains=json.loads(row["domains_json"]),
            locations=json.loads(row["locations_json"]),
            work_modes=[WorkMode(m) for m in json.loads(row["work_modes_json"])],
            min_stipend=row["min_stipend"],
            constraints=json.loads(row["constraints_json"]),
        )

    # =========================================================================
    # Opportunity Snapshot Persistence
    # =========================================================================

    def save_opportunity(self, listing: Listing, workspace_id: str | None = None) -> bool:
        """Saves or updates an opportunity listing snapshot scoped to workspace."""
        ws = self._ws(workspace_id)
        storage_id = listing.listing_id if ws == "default" else f"{ws}::{listing.listing_id}"
        self.backend.execute(
            """
            INSERT INTO opportunities
            (opportunity_id, workspace_id, source_id, source_record_id, canonical_url, title, organization, description,
             locations_json, work_mode, deadline, eligibility_text, min_gpa, eligible_branches_json,
             eligible_years_json, required_skills_json, preferred_skills_json, stipend, currency, retrieved_at, content_hash, required_skill_weights_json, snapshot_json)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(opportunity_id) DO UPDATE SET
            workspace_id=excluded.workspace_id,
            title=excluded.title,
            organization=excluded.organization,
            description=excluded.description,
            deadline=excluded.deadline,
            work_mode=excluded.work_mode,
            stipend=excluded.stipend,
            required_skill_weights_json=excluded.required_skill_weights_json,
            required_skills_json=excluded.required_skills_json,
            snapshot_json=excluded.snapshot_json,
            retrieved_at=excluded.retrieved_at
            """,
            (
                storage_id,
                ws,
                listing.source_id,
                listing.source_record_id,
                listing.canonical_url,
                listing.title,
                listing.organization,
                listing.description,
                json.dumps(listing.locations),
                listing.work_mode.value if hasattr(listing.work_mode, "value") else str(listing.work_mode),
                listing.deadline,
                listing.eligibility_text,
                listing.min_gpa,
                json.dumps(listing.eligible_branches),
                json.dumps(listing.eligible_years),
                json.dumps(listing.required_skills),
                json.dumps(listing.preferred_skills),
                listing.stipend,
                listing.currency,
                listing.retrieved_at.isoformat(),
                listing.content_hash,
                json.dumps(listing.required_skill_weights),
                listing.model_dump_json(),
            ),
        )
        return True

    def get_opportunity(self, opportunity_id: str, workspace_id: str | None = None) -> Listing | None:
        """Retrieves cached Listing snapshot by ID within workspace."""
        ws = self._ws(workspace_id)
        storage_id = opportunity_id if ws == "default" else f"{ws}::{opportunity_id}"
        row = self.backend.fetchone(
            "SELECT * FROM opportunities WHERE workspace_id = ? AND (opportunity_id = ? OR opportunity_id = ?)",
            (ws, storage_id, opportunity_id),
        )
        if not row:
            return None
        return self._row_to_listing(row, ws)

    def list_opportunities(
        self, source_id: str | None = None, workspace_id: str | None = None
    ) -> list[Listing]:
        """Lists cached opportunities for workspace, optionally filtered by source."""
        ws = self._ws(workspace_id)
        if source_id:
            rows = self.backend.fetchall(
                "SELECT * FROM opportunities WHERE workspace_id = ? AND source_id = ? ORDER BY retrieved_at DESC",
                (ws, source_id),
            )
        else:
            rows = self.backend.fetchall(
                "SELECT * FROM opportunities WHERE workspace_id = ? ORDER BY retrieved_at DESC",
                (ws,),
            )
        return [self._row_to_listing(row, ws) for row in rows]

    def _row_to_listing(self, row: dict[str, Any], ws: str) -> Listing:
        if row.get("snapshot_json"):
            return Listing.model_validate_json(row["snapshot_json"])
        lid = str(row["opportunity_id"])
        prefix = f"{ws}::"
        if ws != "default" and lid.startswith(prefix):
            lid = lid[len(prefix):]
        return Listing(
            listing_id=lid,
            source_id=row["source_id"],
            source_record_id=row["source_record_id"],
            canonical_url=row["canonical_url"],
            title=row["title"],
            organization=row["organization"],
            description=row["description"],
            locations=json.loads(row["locations_json"]),
            work_mode=WorkMode(row["work_mode"]),
            deadline=row["deadline"],
            eligibility_text=row["eligibility_text"],
            min_gpa=row["min_gpa"],
            eligible_branches=json.loads(row["eligible_branches_json"]),
            eligible_years=json.loads(row["eligible_years_json"]),
            required_skills=json.loads(row["required_skills_json"]),
            required_skill_weights=json.loads(row.get("required_skill_weights_json") or "{}"),
            preferred_skills=json.loads(row["preferred_skills_json"]),
            stipend=row["stipend"],
            currency=row["currency"],
            retrieved_at=datetime.fromisoformat(row["retrieved_at"]),
            content_hash=row["content_hash"],
        )

    # =========================================================================
    # Run & Approval Persistence
    # =========================================================================

    def save_run(
        self,
        run_id: str,
        profile_id: str,
        status: str,
        *,
        goal: str = "",
        plan: dict[str, Any] | None = None,
        limits: dict[str, Any] | None = None,
        workspace_id: str | None = None,
    ) -> bool:
        ws = self._ws(workspace_id)
        now = datetime.utcnow().isoformat()
        self.backend.execute(
            """
            INSERT INTO runs
            (run_id, workspace_id, profile_id, goal, plan_json, status, limits_json, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(run_id) DO UPDATE SET
            status=excluded.status,
            plan_json=excluded.plan_json,
            limits_json=excluded.limits_json,
            updated_at=excluded.updated_at
            """,
            (
                run_id,
                ws,
                profile_id,
                goal,
                json.dumps(plan or {}),
                status,
                json.dumps(limits or {}),
                now,
                now,
            ),
        )
        return True

    def get_run(self, run_id: str, workspace_id: str | None = None) -> dict[str, Any] | None:
        ws = self._ws(workspace_id)
        row = self.backend.fetchone(
            "SELECT * FROM runs WHERE run_id = ? AND workspace_id = ?",
            (run_id, ws),
        )
        if not row:
            return None
        return {
            **row,
            "plan": json.loads(row["plan_json"]),
            "limits": json.loads(row["limits_json"]),
        }

    def list_runs(self, workspace_id: str | None = None) -> list[dict[str, Any]]:
        ws = self._ws(workspace_id)
        rows = self.backend.fetchall(
            "SELECT * FROM runs WHERE workspace_id = ? ORDER BY created_at DESC",
            (ws,),
        )
        return [
            {**r, "plan": json.loads(r["plan_json"]), "limits": json.loads(r["limits_json"])}
            for r in rows
        ]

    def delete_run(self, run_id: str, workspace_id: str | None = None) -> bool:
        ws = self._ws(workspace_id)
        count = self.backend.execute(
            "DELETE FROM runs WHERE run_id = ? AND workspace_id = ?",
            (run_id, ws),
        )
        return count > 0

    def save_approval(self, approval: Approval, workspace_id: str | None = None) -> str:
        ws = self._ws(workspace_id)
        approval_id = f"apr_{uuid.uuid4().hex[:12]}"
        self.backend.execute(
            """
            INSERT INTO approvals
            (approval_id, run_id, workspace_id, opportunity_id, action, user_decision, decided_at, edited_fields_json, approval_token)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                approval_id,
                approval.run_id,
                ws,
                approval.opportunity_id,
                approval.action,
                approval.user_decision.value if hasattr(approval.user_decision, "value") else str(approval.user_decision),
                approval.decided_at.isoformat(),
                json.dumps(approval.edited_fields),
                approval.approval_token,
            ),
        )
        return approval_id

    def get_approvals(
        self,
        *,
        run_id: str | None = None,
        opportunity_id: str | None = None,
        workspace_id: str | None = None,
    ) -> list[Approval]:
        ws = self._ws(workspace_id)
        if run_id and opportunity_id:
            rows = self.backend.fetchall(
                "SELECT * FROM approvals WHERE workspace_id = ? AND run_id = ? AND opportunity_id = ? ORDER BY decided_at DESC",
                (ws, run_id, opportunity_id),
            )
        elif opportunity_id:
            rows = self.backend.fetchall(
                "SELECT * FROM approvals WHERE workspace_id = ? AND opportunity_id = ? ORDER BY decided_at DESC",
                (ws, opportunity_id),
            )
        elif run_id:
            rows = self.backend.fetchall(
                "SELECT * FROM approvals WHERE workspace_id = ? AND run_id = ? ORDER BY decided_at DESC",
                (ws, run_id),
            )
        else:
            rows = self.backend.fetchall(
                "SELECT * FROM approvals WHERE workspace_id = ? ORDER BY decided_at DESC",
                (ws,),
            )
        return [
            Approval(
                run_id=r["run_id"],
                opportunity_id=r["opportunity_id"],
                action=r["action"],
                user_decision=UserDecision(r["user_decision"]),
                decided_at=datetime.fromisoformat(r["decided_at"]),
                edited_fields=json.loads(r["edited_fields_json"]),
                approval_token=r["approval_token"],
            )
            for r in rows
        ]

    # =========================================================================
    # Application Draft Persistence
    # =========================================================================

    def save_draft(self, draft: ApplicationDraft, workspace_id: str | None = None) -> bool:
        """Saves generated and claim-verified application draft scoped to workspace."""
        ws = self._ws(workspace_id)
        storage_id = draft.draft_id if ws == "default" else f"{ws}::{draft.draft_id}"
        self.backend.execute(
            """
            INSERT INTO drafts
            (draft_id, workspace_id, opportunity_id, profile_id, version, resume_bullets_json, cover_letter, claims_json, is_fully_grounded, created_at, approved_at, generation_metadata_json)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(draft_id) DO UPDATE SET
            workspace_id=excluded.workspace_id,
            resume_bullets_json=excluded.resume_bullets_json,
            cover_letter=excluded.cover_letter,
            claims_json=excluded.claims_json,
            is_fully_grounded=excluded.is_fully_grounded,
            version=excluded.version,
            approved_at=excluded.approved_at,
            generation_metadata_json=excluded.generation_metadata_json
            """,
            (
                storage_id,
                ws,
                draft.opportunity_id,
                draft.profile_id,
                draft.version,
                json.dumps(draft.tailored_resume_bullets),
                draft.cover_letter,
                json.dumps([c.model_dump() for c in draft.claims]),
                1 if draft.is_fully_grounded else 0,
                draft.created_at.isoformat(),
                draft.approved_at.isoformat() if draft.approved_at else None,
                json.dumps(draft.generation_metadata),
            ),
        )
        return True

    def _row_to_draft(self, row: dict[str, Any], ws: str) -> ApplicationDraft:
        did = str(row["draft_id"])
        prefix = f"{ws}::"
        if ws != "default" and did.startswith(prefix):
            did = did[len(prefix):]
        claims_raw = json.loads(row["claims_json"])
        approved_at_raw = row.get("approved_at")
        return ApplicationDraft(
            draft_id=did,
            opportunity_id=row["opportunity_id"],
            profile_id=row["profile_id"],
            version=int(row["version"]),
            tailored_resume_bullets=json.loads(row["resume_bullets_json"]),
            cover_letter=row["cover_letter"],
            claims=[ClaimAudit(**c) for c in claims_raw],
            is_fully_grounded=bool(row["is_fully_grounded"]),
            generation_metadata=json.loads(row.get("generation_metadata_json") or "{}"),
            unsupported_claim_count=sum(claim["status"] != "supported" for claim in claims_raw),
            created_at=datetime.fromisoformat(row["created_at"]),
            approved_at=datetime.fromisoformat(approved_at_raw) if approved_at_raw else None,
        )

    def get_draft(self, draft_id: str, workspace_id: str | None = None) -> ApplicationDraft | None:
        """Retrieves draft by ID within workspace."""
        ws = self._ws(workspace_id)
        storage_id = draft_id if ws == "default" else f"{ws}::{draft_id}"
        row = self.backend.fetchone(
            "SELECT * FROM drafts WHERE workspace_id = ? AND (draft_id = ? OR draft_id = ?)",
            (ws, storage_id, draft_id),
        )
        if not row:
            return None
        return self._row_to_draft(row, ws)

    def get_draft_for_opportunity(
        self, opportunity_id: str, workspace_id: str | None = None
    ) -> ApplicationDraft | None:
        """Retrieves the latest draft for an opportunity within workspace."""
        ws = self._ws(workspace_id)
        row = self.backend.fetchone(
            "SELECT * FROM drafts WHERE workspace_id = ? AND opportunity_id = ? ORDER BY version DESC, created_at DESC LIMIT 1",
            (ws, opportunity_id),
        )
        if not row:
            return None
        return self._row_to_draft(row, ws)

    def list_drafts(self, workspace_id: str | None = None) -> list[ApplicationDraft]:
        ws = self._ws(workspace_id)
        rows = self.backend.fetchall(
            "SELECT * FROM drafts WHERE workspace_id = ? ORDER BY created_at DESC",
            (ws,),
        )
        return [self._row_to_draft(r, ws) for r in rows]

    # =========================================================================
    # Feedback & User Control
    # =========================================================================

    def save_feedback(
        self,
        opportunity_id: str,
        label: str,
        reason: str | None = None,
        workspace_id: str | None = None,
    ) -> str:
        """Stores candidate ranking feedback (e.g. good_match, irrelevant) scoped to workspace."""
        ws = self._ws(workspace_id)
        fb_id = f"fb_{uuid.uuid4().hex[:8]}"
        self.backend.execute(
            """
            INSERT INTO feedback (feedback_id, workspace_id, opportunity_id, label, reason, created_at)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (fb_id, ws, opportunity_id, label, reason, datetime.utcnow().isoformat()),
        )
        return fb_id

    def get_feedback(self, workspace_id: str | None = None) -> list[dict[str, Any]]:
        """Retrieves persisted candidate feedback records for the workspace chronologically."""
        ws = self._ws(workspace_id)
        return self.backend.fetchall(
            "SELECT * FROM feedback WHERE workspace_id = ? ORDER BY created_at ASC",
            (ws,),
        )

    # =========================================================================
    # DPDP / GDPR Deletion & Data Portability
    # =========================================================================

    def delete_workspace_with_receipt(self, workspace_id: str | None = None) -> dict[str, Any]:
        """
        Erases the target workspace's application-managed relational records,
        including LangGraph checkpoints associated with runs in that workspace.
        Returns a structured deletion receipt including explicit external limits.
        """
        ws = self._ws(workspace_id)
        from tools.workspace_lifecycle import close_workspace, finish_workspace_deletion
        close_workspace(self.backend, ws)
        # Count first, then enqueue writes together: interleaved SELECT/DELETE
        # flushes the Neon HTTP transaction once per table. Closure above rejects
        # late writes; the erasure batch remains workspace-scoped and atomic.
        tables = (
            "tracker_events", "profiles", "preferences", "opportunities", "runs",
            "drafts", "approvals", "feedback", "audit_log",
            "preparation_assessments", "preparation_sessions", "service_quotas",
            "workflow_events", "workflow_jobs",
        )
        has_checkpoints = bool(self.backend.table_columns("lg_checkpoints"))
        threads = (
            "SELECT run_id FROM runs WHERE workspace_id = ? "
            "UNION SELECT ? || ':' || run_id FROM runs WHERE workspace_id = ?"
        )
        thread_params = (ws, ws, ws)
        # Bare legacy checkpoint threads are not workspace-prefixed. Revoke
        # them before counting so a late checkpoint write cannot change the
        # erasure counts between this snapshot and the delete batch.
        self.backend.execute(
            f"INSERT INTO revoked_checkpoint_threads (thread_id) {threads} ON CONFLICT DO NOTHING",
            thread_params,
        )
        counts_sql = " UNION ALL ".join(
            f"SELECT '{table}' AS table_name, COUNT(*) AS total FROM {table} WHERE workspace_id = ?"
            for table in tables
        )
        count_params = (ws,) * len(tables)
        if has_checkpoints:
            counts_sql += (
                " UNION ALL SELECT 'langgraph_checkpoints' AS table_name, COUNT(*) AS total "
                f"FROM lg_checkpoints WHERE thread_id IN ({threads})"
            )
            count_params += thread_params
        deleted_counts = {
            row["table_name"]: int(row["total"])
            for row in self.backend.fetchall(counts_sql, count_params)
        }
        deleted_counts.setdefault("langgraph_checkpoints", 0)

        with self.backend.transaction() as conn:
            if has_checkpoints:
                # Keep run identifiers until every related checkpoint table is
                # erased; delete runs only in the table loop below.
                for table in ("lg_checkpoints", "lg_checkpoint_blobs", "lg_checkpoint_writes"):
                    conn.execute(f"DELETE FROM {table} WHERE thread_id IN ({threads})", thread_params)
            for table in tables:
                conn.execute(f"DELETE FROM {table} WHERE workspace_id = ?", (ws,))

        finish_workspace_deletion(self.backend, ws)

        return {
            "workspace_id": ws,
            "deleted_at": datetime.utcnow().isoformat(),
            "deleted_counts": deleted_counts,
            "limits": (
                "Workspace content records and run checkpoints in this database have been deleted. "
                "Minimal workspace-closure and checkpoint-revocation identifiers are retained to block late writes; "
                "they do not contain profile or application content. Per-instance vector and cache cleanup is handled separately. "
                "Copies already downloaded to your device (PDFs, Markdown/JSON packets, .ics reminders) and "
                "infrastructure provider-managed backups remain subject to device storage and provider retention policies."
            ),
        }

    def delete_all_user_data(self, workspace_id: str | None = None) -> int:
        """
        Erases workspace content while retaining minimal late-write revocation guards.
        Returns count of erased tracker events.
        """
        receipt = self.delete_workspace_with_receipt(workspace_id=workspace_id)
        return receipt["deleted_counts"].get("tracker_events", 0)

    def export_all_user_data(self, workspace_id: str | None = None) -> dict[str, Any]:
        """
        Data portability: Exports all records and deadline reminders for the target workspace.
        """
        ws = self._ws(workspace_id)
        from tools.preparation_store import PreparationService
        PreparationService(self.backend).purge_expired()
        opportunities = self.backend.fetchall("SELECT * FROM opportunities WHERE workspace_id = ?", (ws,))
        from tools.packet import generate_deadline_reminders

        reminders = generate_deadline_reminders(opportunities)
        return {
            "exported_at": datetime.utcnow().isoformat(),
            "workspace_id": ws,
            "tracker_events": self.backend.fetchall("SELECT * FROM tracker_events WHERE workspace_id = ?", (ws,)),
            "profiles": self.backend.fetchall("SELECT * FROM profiles WHERE workspace_id = ?", (ws,)),
            "preferences": self.backend.fetchall("SELECT * FROM preferences WHERE workspace_id = ?", (ws,)),
            "opportunities": opportunities,
            "runs": self.backend.fetchall("SELECT * FROM runs WHERE workspace_id = ?", (ws,)),
            "drafts": self.backend.fetchall("SELECT * FROM drafts WHERE workspace_id = ?", (ws,)),
            "approvals": self.backend.fetchall("SELECT * FROM approvals WHERE workspace_id = ?", (ws,)),
            "feedback": self.backend.fetchall("SELECT * FROM feedback WHERE workspace_id = ?", (ws,)),
            "preparation_sessions": self.backend.fetchall("SELECT * FROM preparation_sessions WHERE workspace_id = ?", (ws,)),
            "preparation_assessments": self.backend.fetchall("SELECT * FROM preparation_assessments WHERE workspace_id = ?", (ws,)),
            "workflow_jobs": self.backend.fetchall("SELECT * FROM workflow_jobs WHERE workspace_id = ?", (ws,)),
            "workflow_events": self.backend.fetchall("SELECT * FROM workflow_events WHERE workspace_id = ?", (ws,)),
            "service_quotas": self.backend.fetchall("SELECT * FROM service_quotas WHERE workspace_id = ?", (ws,)),
            "audit_log": self.backend.fetchall("SELECT * FROM audit_log WHERE workspace_id = ?", (ws,)),
            "deadline_reminders": reminders,
            "export_notice": (
                "Includes the workspace content records and reminders listed in this export. "
                "Minimal workspace-closure and checkpoint-revocation identifiers are operational metadata retained to block late writes. "
                "Local downloaded files and provider-managed database backups are outside application deletion control."
            ),
        }
