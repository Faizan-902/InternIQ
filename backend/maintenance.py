"""Periodic workspace/preparation/usage retention; --once supports scheduled maintenance.

The persistent API also runs this every five minutes. Serverless deployments need
an external scheduler/worker; no process-local timer is claimed durable there.
"""

from __future__ import annotations

import argparse
import asyncio
import logging
import os
from pathlib import Path

from tools.preparation_store import PreparationService

logger = logging.getLogger("interniq.maintenance")


def purge_public_source_cache():
    path = Path(os.getenv("INTERNIQ_SOURCE_CACHE_DB", "data/source_cache.sqlite3"))
    has_pg = bool(os.getenv("INTERNIQ_DATABASE_URL") or os.getenv("DATABASE_URL"))
    if has_pg or path.is_file():
        from tools.fetchers.job_search import QueryCache

        cache = QueryCache(None if has_pg else str(path))
        try:
            cache.purge_expired()
        finally:
            cache.close()


async def run_preparation_retention(service: PreparationService, workflows=None):
    while True:
        try:
            await asyncio.to_thread(service.purge_expired)
            await asyncio.to_thread(purge_public_source_cache)
            if workflows is not None:
                await workflows.purge_expired_workspaces()
                await workflows.purge_expired_jobs()
                removed = await asyncio.to_thread(workflows.memory_manager.purge_closed_vector_scopes)
                if removed:
                    logger.info("Revoked local vector caches removed", extra={
                        "event_code": "revoked_vector_cache_purged", "vectors_removed": removed,
                    })
                if (
                    os.getenv("INTERNIQ_FRONTEND_ORIGIN") or os.getenv("CRON_SECRET")
                ) and workflows.quota.reserve(
                    "__global__", "frontend_retention", 1, window_seconds=300
                ):
                    from tools.frontend_retention import trigger_frontend_retention

                    result = await asyncio.to_thread(trigger_frontend_retention)
                    if result.get("configured") and not result.get("complete"):
                        logger.warning(
                            "Frontend retention requires retry",
                            extra={"event_code": "frontend_retention_deferred"},
                        )
                    elif result.get("configured") and result.get("complete"):
                        logger.info("Frontend retention completed; deleted=%s", result.get("deleted", 0),
                                    extra={"event_code": "frontend_retention_completed"})
        except Exception:  # noqa: BLE001 - no private database/answer details in logs
            logger.warning(
                "Retention maintenance is incomplete; retry scheduled",
                extra={"event_code": "retention_maintenance_failed"},
            )
        await asyncio.sleep(300)


def main():
    parser = argparse.ArgumentParser(
        description="Purge expired workspaces, checkpoints, vectors, preparation and quotas."
    )
    parser.add_argument(
        "--once", action="store_true", help="Run one maintenance pass and exit."
    )
    args = parser.parse_args()
    from backend.workflows import WorkflowService
    from tools.tracker import ApplicationTracker

    tracker = ApplicationTracker(
        db_path=os.getenv(
            "SQLITE_DB_PATH",
            str(Path(__file__).resolve().parents[1] / "interniq_app.db"),
        ),
        database_url=os.getenv("INTERNIQ_DATABASE_URL") or os.getenv("DATABASE_URL"),
    )
    workflows = WorkflowService(tracker)
    service = PreparationService(tracker.backend)

    async def run():
        try:
            if args.once:
                service.purge_expired()
                purge_public_source_cache()
                await workflows.purge_expired_workspaces()
                await workflows.purge_expired_jobs()
                await asyncio.to_thread(workflows.memory_manager.purge_closed_vector_scopes)
            else:
                await run_preparation_retention(service, workflows)
        finally:
            await workflows.close()
            if hasattr(workflows.checkpointer, "aclose"):
                await workflows.checkpointer.aclose()

    asyncio.run(run())


if __name__ == "__main__":
    main()
