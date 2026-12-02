"""Explicit execution policy shared by production model and graph boundaries."""

import os


def production_mode() -> bool:
    return any(
        os.getenv(key, "").lower() == "production"
        for key in ("INTERNIQ_RUNTIME_MODE", "ENV", "VERCEL_ENV")
    )


def configured_provider() -> str:
    return (
        os.getenv("LLM_PROVIDER", "vercel" if production_mode() else "deterministic")
        .strip()
        .lower()
    )
