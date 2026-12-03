"""Start the real local website, API and worker using private project configuration.

No dependency installation, database migration, deployment or browser launch.
The website uses the existing configured Neon workspace database; the local
engine uses a separate SQLite store. --check performs no network/database calls.
"""

from __future__ import annotations

import argparse
import json
import os
import secrets
import shutil
import signal
import socket
import subprocess
import time
from pathlib import Path

from dotenv import dotenv_values

ROOT = Path(__file__).resolve().parents[1]
PROVIDER_PREFIXES = ("LLM_", "GEMINI_", "OPENAI_", "GROQ_", "OPENROUTER_", "AI_GATEWAY_", "HF_TOKEN")


def configuration(root, inherited, *, api_port, web_port, service_key):
    """Keep model credentials on Python and override stale remote engine URLs."""
    private = {key: value for key, value in dotenv_values(root / ".env").items() if value}
    frontend_settings = {}
    for file in (root / ".env.local", root / "web/.env.local"):
        frontend_settings.update({key: value for key, value in dotenv_values(file).items() if value})
    origin = f"http://127.0.0.1:{web_port}"
    backend_url = f"http://127.0.0.1:{api_port}"
    common = {**inherited, "ENV": "development", "INTERNIQ_INLINE_WORKER": "0",
              "INTERNIQ_BACKEND_API_KEY": service_key, "INTERNIQ_BACKEND_URL": backend_url,
              "INTERNIQ_ENGINE_URL": backend_url + "/verification", "INTERNIQ_ENGINE_SECRET": service_key}
    engine = {**common, **private, "DATABASE_URL": "", "INTERNIQ_DATABASE_URL": "",
              "SQLITE_DB_PATH": str(root / ".local-runtime/engine.sqlite3"),
              "INTERNIQ_SOURCE_CACHE_DB": str(root / ".local-runtime/source-cache.sqlite3"),
              "INTERNIQ_ALLOWED_ORIGINS": origin, "INTERNIQ_FRONTEND_ORIGIN": "", "CRON_SECRET": "",
              "INTERNIQ_BACKEND_API_KEY": service_key,
              "INTERNIQ_INLINE_WORKER": "0", "ENV": "development",
              "LLM_MAX_OUTPUT_TOKENS": private.get("LLM_MAX_OUTPUT_TOKENS", "2400"),
              "LLM_TIMEOUT_SECONDS": private.get("LLM_TIMEOUT_SECONDS", "30")}
    # Hosted providers must fail closed rather than silently use offline drafting.
    engine["INTERNIQ_RUNTIME_MODE"] = "production" if private.get("LLM_PROVIDER") not in {None, "deterministic", "none", "mock", "ollama"} else "development"
    frontend = {**inherited, **frontend_settings, **common, "NODE_ENV": "development"}
    frontend["DATABASE_URL"] = inherited.get("DATABASE_URL") or private.get("DATABASE_URL") or frontend_settings.get("DATABASE_URL", "")
    frontend = {key: value for key, value in frontend.items() if not key.startswith(PROVIDER_PREFIXES)}
    return engine, frontend


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--node-binary", default=shutil.which("node"))
    parser.add_argument("--api-port", type=int, default=8000)
    parser.add_argument("--web-port", type=int, default=5174)
    args = parser.parse_args()
    engine, frontend = configuration(ROOT, dict(os.environ), api_port=args.api_port,
                                      web_port=args.web_port, service_key=secrets.token_urlsafe(48))
    python = ROOT / ".venv/bin/python"
    next_cli = ROOT / "web/node_modules/next/dist/bin/next"
    node22 = False
    if args.node_binary:
        version = subprocess.run([args.node_binary, "--version"], check=False, capture_output=True, text=True, timeout=10)
        node22 = version.returncode == 0 and version.stdout.startswith("v22.")
    checks = {"private_env_present": (ROOT / ".env").is_file(), "python_environment_present": python.is_file(),
              "node_22": node22, "frontend_dependencies_present": next_cli.is_file(),
              "frontend_database_configured": bool(frontend.get("DATABASE_URL")),
              "provider_selected": bool(engine.get("LLM_PROVIDER")),
              "scoped_employer_feeds_configured": bool(engine.get("INTERNIQ_GREENHOUSE_BOARDS") or engine.get("INTERNIQ_LEVER_SITES"))}
    print(json.dumps({"checks": checks, "scope": "Configuration only; no credentials, connectivity or deployment assertion"}), flush=True)
    if not all(checks.values()):
        print("Complete the missing configuration. Use Node 22; see docs/production-agent/LOCAL_START.md.")
        return 1
    if args.check:
        return 0
    if args.api_port == args.web_port or not all(1024 <= port <= 65535 for port in (args.api_port, args.web_port)):
        raise SystemExit("Choose different unprivileged API and website ports")
    for port in (args.api_port, args.web_port):
        with socket.socket() as probe:
            try:
                probe.bind(("127.0.0.1", port))
            except OSError:
                raise SystemExit(f"Local port {port} is already in use; choose another port") from None
    runtime = ROOT / ".local-runtime"
    runtime.mkdir(mode=0o700, exist_ok=True)
    runtime.chmod(0o700)
    children = []
    stopping = False

    def stop(*_):
        nonlocal stopping
        stopping = True

    for signum in (signal.SIGINT, signal.SIGTERM):
        signal.signal(signum, stop)
    try:
        commands = [("API", [str(python), "-m", "uvicorn", "backend.main:app", "--host", "127.0.0.1", "--port", str(args.api_port)], engine),
                    ("worker", [str(python), "-m", "backend.worker"], engine),
                    ("website", [args.node_binary, str(next_cli), "dev", str(ROOT / "web"), "--hostname", "127.0.0.1", "--port", str(args.web_port)], frontend)]
        for name, command, environment in commands:
            children.append((name, subprocess.Popen(command, cwd=ROOT, env=environment, start_new_session=True)))
        print(f"Starting http://127.0.0.1:{args.web_port}/app/profile — Ctrl+C stops these three processes.", flush=True)
        while not stopping:
            if any(child.poll() is not None for _, child in children):
                print("A local service exited; stopping its companion services.", flush=True)
                return 1
            time.sleep(0.25)
    finally:
        for _, child in reversed(children):
            try:
                os.killpg(child.pid, signal.SIGTERM)
            except ProcessLookupError:
                pass
        deadline = time.monotonic() + 30
        for _, child in reversed(children):
            try:
                child.wait(timeout=max(0.1, deadline - time.monotonic()))
            except subprocess.TimeoutExpired:
                try:
                    os.killpg(child.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
                child.wait(timeout=5)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
