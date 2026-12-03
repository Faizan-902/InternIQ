"""Run the persistent graph worker: python -m backend.worker.

Use the same database, checkpoint storage, model configuration and embedding
weights as the API. Production API instances should set INTERNIQ_INLINE_WORKER=0.
"""

import asyncio
import logging
import signal


async def run_worker(workflow_service, preparation_service):
    """Drain cancellation through the runner so leases and resources are released."""
    from backend.maintenance import run_preparation_retention

    loop = asyncio.get_running_loop()
    current = asyncio.current_task()
    installed = []
    stopping = False

    def stop():
        nonlocal stopping
        if not stopping:
            stopping = True
            logging.getLogger("interniq.worker").info(
                "Worker shutdown requested", extra={"event_code": "worker_shutdown_requested"}
            )
            current.cancel()

    for signum in (signal.SIGINT, signal.SIGTERM):
        try:
            loop.add_signal_handler(signum, stop)
            installed.append(signum)
        except (NotImplementedError, RuntimeError):
            # Non-POSIX event loops retain asyncio's normal interrupt behavior.
            pass
    retention = asyncio.create_task(
        run_preparation_retention(preparation_service, workflow_service)
    )
    try:
        await workflow_service.runner.serve()
    except asyncio.CancelledError:
        if not stopping:
            raise
    finally:
        retention.cancel()
        await asyncio.gather(retention, return_exceptions=True)
        try:
            await workflow_service.close()
        finally:
            try:
                if hasattr(workflow_service.checkpointer, "aclose"):
                    await workflow_service.checkpointer.aclose()
            finally:
                for signum in installed:
                    loop.remove_signal_handler(signum)


def main():
    # Observe worker/maintenance events without enabling noisy HTTP SQL logging.
    for name in ("interniq.worker", "interniq.maintenance"):
        logger = logging.getLogger(name)
        logger.setLevel(logging.INFO)
        if not logger.handlers:
            handler = logging.StreamHandler()
            handler.setFormatter(logging.Formatter("%(levelname)s %(name)s %(message)s"))
            logger.addHandler(handler)
        logger.propagate = False
    # Construct/warm native libraries on the main thread before creating workers.
    from backend.main import preparation_service, workflow_service

    try:
        asyncio.run(run_worker(workflow_service, preparation_service))
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
