"""Real POSIX signals must traverse asynchronous worker cleanup."""

import os
import signal
import subprocess
import sys
from pathlib import Path

import pytest


@pytest.mark.skipif(os.name != "posix", reason="POSIX worker deployment contract")
@pytest.mark.parametrize("signum", [signal.SIGTERM, signal.SIGINT])
def test_worker_signal_closes_owned_resources(tmp_path, signum):
    receipt = tmp_path / "shutdown.txt"
    program = r'''
import asyncio, sys
from pathlib import Path
from types import SimpleNamespace
import backend.maintenance
from backend.worker import run_worker
receipt = Path(sys.argv[1])
def record(value):
    with receipt.open('a') as stream:
        stream.write(value + '\n')
async def retention(*args):
    try:
        await asyncio.Event().wait()
    finally:
        record('retention_closed')
async def serve():
    try:
        print('ready', flush=True)
        await asyncio.Event().wait()
    finally:
        record('runner_released')
async def close(): record('service_closed')
async def aclose(): record('checkpointer_closed')
backend.maintenance.run_preparation_retention = retention
service = SimpleNamespace(runner=SimpleNamespace(serve=serve), close=close,
                          checkpointer=SimpleNamespace(aclose=aclose))
asyncio.run(run_worker(service, object()))
'''
    process = subprocess.Popen(
        [sys.executable, "-c", program, str(receipt)],
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
        cwd=Path(__file__).resolve().parents[2],
    )
    try:
        # select bounds the startup wait without leaving an orphan on regression.
        import select

        assert select.select([process.stdout], [], [], 10)[0], "Worker startup timed out"
        assert process.stdout.readline().strip() == "ready"
        # The signal is delivered to the real child event loop, not this test process.
        process.send_signal(signum)
        stdout, stderr = process.communicate(timeout=10)
        assert process.returncode == 0, (stdout, stderr)
        lines = receipt.read_text().splitlines()
        assert lines[0] == "runner_released"
        assert lines[-2:] == ["service_closed", "checkpointer_closed"]
    finally:
        if process.poll() is None:
            process.kill()
            process.communicate(timeout=5)
