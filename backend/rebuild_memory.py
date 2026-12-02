"""Maintenance CLI: python -m backend.rebuild_memory (stop the API/worker first)."""

import json
import os
from pathlib import Path

from tools.memory_maintenance import rebuild_listing_memory
from tools.tracker import ApplicationTracker


def main():
    default_db = Path(__file__).resolve().parents[1] / "interniq_app.db"
    tracker = ApplicationTracker(
        db_path=os.getenv("SQLITE_DB_PATH", str(default_db)),
        database_url=os.getenv("INTERNIQ_DATABASE_URL") or os.getenv("DATABASE_URL"),
    )
    print(json.dumps(rebuild_listing_memory(tracker, f"{tracker.db_path}.faiss.bin")))


if __name__ == "__main__":
    main()
