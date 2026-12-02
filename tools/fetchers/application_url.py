"""Syntax-only gate for source-returned application references, never URL synthesis.

This is not DNS/freshness/employer validation. Server fetches must still use the
allowlist, resolved-IP pinning and redirect controls in url_safety.py.
"""

import re
from urllib.parse import urlparse


def is_public_https_reference(value) -> bool:
    if (
        not isinstance(value, str)
        or len(value) > 4000
        or any(ord(char) < 33 for char in value)
    ):
        return False
    try:
        parsed = urlparse(value)
        host = (parsed.hostname or "").lower().rstrip(".")
        return bool(
            parsed.scheme == "https"
            and parsed.port in (None, 443)
            and not parsed.username
            and not parsed.password
            and "." in host
            and not re.fullmatch(r"[\d.]+", host)
            and ":" not in host
            and not host.endswith(
                (".localhost", ".local", ".internal", ".test", ".invalid")
            )
        )
    except (ValueError, TypeError):
        return False
