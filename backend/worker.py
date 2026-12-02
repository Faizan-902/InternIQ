"""Run the persistent graph worker: python -m backend.worker.

Use the same database, checkpoint storage, model configuration and embedding
weights as the API. Production API instances should set INTERNIQ_INLINE_WORKER=0.
"""

import asyncio


def main():
    # Construct/warm native libraries on the main thread before creating workers.
    from backend.main import workflow_service

    async def run():
        from backend.main import preparation_service
        from backend.maintenance import run_preparation_retention

        retention = asyncio.create_task(
            run_preparation_retention(preparation_service, workflow_service)
        )
        try:
            await workflow_service.runner.serve()
        finally:
            retention.cancel()
            await asyncio.gather(retention, return_exceptions=True)
            await workflow_service.close()
            if hasattr(workflow_service.checkpointer, "aclose"):
                await workflow_service.checkpointer.aclose()

    try:
        asyncio.run(run())
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
