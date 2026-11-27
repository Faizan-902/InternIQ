"""New evidence/provenance fields survive storage and existing-database migration."""

import sqlite3

from tools.docgen import generate_application_draft
from tools.schemas import Listing, Profile
from tools.tracker import ApplicationTracker


def test_new_evidence_fields_survive_reopen_and_update(tmp_path):
    filename = tmp_path / "evidence.db"
    tracker = ApplicationTracker(str(filename))
    profile = Profile(
        profile_id="p",
        full_name="Student",
        email="",
        skills=["Python"],
        absent_skills=["Rust"],
    )
    listing = Listing(
        listing_id="l",
        source_id="fixture",
        source_record_id="1",
        canonical_url="",
        title="Intern",
        organization="Example",
        description="",
        required_skills=["Python"],
        required_skill_weights={"Python": 3},
    )
    draft = generate_application_draft(listing, profile)
    draft.generation_metadata = {
        "backend": "model",
        "model_digest": "x",
        "fallback": False,
    }
    assert (
        tracker.save_profile(profile)
        and tracker.save_opportunity(listing)
        and tracker.save_draft(draft)
    )
    fresh = ApplicationTracker(str(filename))
    assert fresh.get_profile("p").absent_skills == ["Rust"]
    assert fresh.get_opportunity("l").required_skill_weights == {"Python": 3}
    assert (
        fresh.get_draft(draft.draft_id).generation_metadata == draft.generation_metadata
    )
    listing.required_skill_weights = {"Python": 2}
    draft.version = 2
    assert fresh.save_opportunity(listing) and fresh.save_draft(draft)
    assert fresh.get_opportunity("l").required_skill_weights == {"Python": 2}
    assert fresh.get_draft(draft.draft_id).version == 2


def test_migration_keeps_legacy_profile(tmp_path):
    filename = tmp_path / "legacy.db"
    with sqlite3.connect(filename) as connection:
        connection.execute(
            "CREATE TABLE profiles (profile_id TEXT PRIMARY KEY, full_name TEXT NOT NULL, email TEXT NOT NULL, phone TEXT, education_json TEXT NOT NULL, skills_json TEXT NOT NULL, projects_json TEXT NOT NULL, confirmed_facts_json TEXT NOT NULL, updated_at TEXT NOT NULL)"
        )
        connection.execute(
            "INSERT INTO profiles VALUES ('old','Student','','','[]','[\"Python\"]','[]','[]','2026-11-27T00:00:00')"
        )
    tracker = ApplicationTracker(str(filename))
    assert tracker.get_profile("old").skills == ["Python"]
    assert tracker.get_profile("old").absent_skills == []
    ApplicationTracker(str(filename))  # Migration is idempotent.
