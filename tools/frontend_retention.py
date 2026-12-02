"""Optional persistent-worker trigger for the frontend's bounded cleanup route.

The origin is operator configuration and must match an existing CORS allowlist
entry. No URL, credential or response body is taken from a student request.
"""

import json
import os
from urllib.parse import urlparse

import httpx

from tools.runtime import production_mode


def trigger_frontend_retention(*, client=None):
    origin = os.getenv("INTERNIQ_FRONTEND_ORIGIN", "").rstrip("/")
    secret = os.getenv("CRON_SECRET", "")
    if not origin and not secret:
        return {"configured": False}
    parsed = urlparse(origin)
    local = not production_mode() and parsed.hostname in {"localhost", "127.0.0.1"}
    allowed = {
        value.strip().rstrip("/")
        for value in os.getenv("INTERNIQ_ALLOWED_ORIGINS", "").split(",")
    }
    if (
        not 32 <= len(secret) <= 256
        or origin not in allowed
        or parsed.scheme != "https"
        and not (local and parsed.scheme == "http")
        or parsed.username
        or parsed.password
        or parsed.query
        or parsed.fragment
        or parsed.path not in {"", "/"}
    ):
        raise ValueError("Frontend retention origin/secret is not configured securely")
    owns = client is None
    transport = client or httpx.Client(timeout=30, follow_redirects=False)
    try:
        with transport.stream(
            "GET",
            origin + "/api/internal/retention",
            headers={"Authorization": "Bearer " + secret},
            follow_redirects=False,
        ) as response:
            body = b""
            for chunk in response.iter_bytes():
                body += chunk
                if len(body) > 4096:
                    raise ValueError("Frontend retention response exceeds limit")
            if response.status_code not in {200, 503}:
                raise ValueError("Frontend retention service is unavailable")
            payload = json.loads(body)
            if not isinstance(payload, dict):
                raise TypeError("Invalid frontend retention response")
            if not all(
                type(payload.get(key)) is int and 0 <= payload[key] <= 20
                for key in ("scanned", "deleted", "failed", "deferred")
            ):
                raise ValueError("Invalid frontend retention counts")
            if (
                payload["deleted"] + payload["failed"] + payload["deferred"]
                != payload["scanned"]
            ):
                raise ValueError("Inconsistent frontend retention counts")
            complete = (
                response.status_code == 200
                and not payload["failed"]
                and not payload["deferred"]
                and payload.get("hasMore", False) is False
            )
            return {
                "configured": True,
                "complete": bool(complete),
                **{
                    key: payload[key]
                    for key in ("scanned", "deleted", "failed", "deferred")
                },
            }
    finally:
        if owns:
            transport.close()
