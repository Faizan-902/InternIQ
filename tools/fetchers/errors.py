"""
Typed Connector Errors and Bounded Recovery Utilities
Owner: Sadiqua Parween (Team HumanBot)
Specification: Technical Report Section 5.3, Section 6.1, Table 10, Appendix C

Distinguishes:
- empty_feed (HTTP 200 with 0 listings — valid, not retried)
- timeout (transient — retried up to bounded limit)
- rate_limited (HTTP 429 — transient — retried with bounded backoff)
- access_denied (HTTP 401/403 or policy/SSRF denial — permanent, never retried)
- not_found (HTTP 404 — permanent, never retried)
- malformed_response (invalid JSON, unexpected shape, oversized, unsupported MIME — never retried)
- upstream_error (HTTP 5xx or transient transport error — retried up to bounded limit)
"""

from __future__ import annotations

import time
from collections.abc import Callable
from datetime import datetime
from enum import Enum
from typing import Literal, TypeVar

from pydantic import BaseModel, Field

from tools.schemas import Listing

T = TypeVar("T")


class ConnectorErrorKind(str, Enum):
    EMPTY_FEED = "empty_feed"
    TIMEOUT = "timeout"
    RATE_LIMITED = "rate_limited"
    ACCESS_DENIED = "access_denied"
    NOT_FOUND = "not_found"
    MALFORMED_RESPONSE = "malformed_response"
    UPSTREAM_ERROR = "upstream_error"


TRANSIENT_ERROR_KINDS = frozenset({
    ConnectorErrorKind.TIMEOUT,
    ConnectorErrorKind.RATE_LIMITED,
    ConnectorErrorKind.UPSTREAM_ERROR,
})

NON_RETRYABLE_ERROR_KINDS = frozenset({
    ConnectorErrorKind.EMPTY_FEED,
    ConnectorErrorKind.ACCESS_DENIED,
    ConnectorErrorKind.NOT_FOUND,
    ConnectorErrorKind.MALFORMED_RESPONSE,
})


class ConnectorError(Exception):
    """Typed connector failure carrying retryability and attempt metadata."""

    def __init__(
        self,
        kind: ConnectorErrorKind,
        message: str,
        *,
        source_id: str = "",
        status_code: int | None = None,
        retryable: bool | None = None,
        attempts: int = 1,
        retry_after_seconds: float | None = None,
    ):
        super().__init__(message)
        self.kind = kind
        self.message = message
        self.source_id = source_id
        self.status_code = status_code
        self.retryable = (kind in TRANSIENT_ERROR_KINDS) if retryable is None else retryable
        self.attempts = attempts
        self.retry_after_seconds = retry_after_seconds


class ConnectorResult(BaseModel):
    """Structured outcome from any discovery connector or URL importer."""

    source_id: str
    target_identifier: str | None = None
    status: Literal["ok", "empty", "error"]
    listings: list[Listing] = Field(default_factory=list)
    error_kind: ConnectorErrorKind | None = None
    error_message: str | None = None
    status_code: int | None = None
    attempts: int = 1
    retryable: bool = False
    retrieved_at: datetime = Field(default_factory=datetime.utcnow)


def classify_http_status(status_code: int) -> tuple[ConnectorErrorKind, bool]:
    """Maps an HTTP status code to (ConnectorErrorKind, retryable)."""
    if status_code == 429:
        return ConnectorErrorKind.RATE_LIMITED, True
    if status_code in (401, 403):
        return ConnectorErrorKind.ACCESS_DENIED, False
    if status_code == 404:
        return ConnectorErrorKind.NOT_FOUND, False
    if status_code >= 500:
        return ConnectorErrorKind.UPSTREAM_ERROR, True
    return ConnectorErrorKind.MALFORMED_RESPONSE, False


def run_with_bounded_retry(
    operation: Callable[[], T],
    *,
    max_retries: int = 2,
    backoff_base: float = 0.25,
    sleep_fn: Callable[[float], None] = time.sleep,
) -> tuple[T, int]:
    """
    Executes `operation()` with bounded exponential backoff ONLY when a
    retryable ConnectorError is raised. Non-retryable failures fail immediately.
    Returns (result, attempts_used).
    """
    attempts = 0
    while True:
        attempts += 1
        try:
            return operation(), attempts
        except ConnectorError as exc:
            exc.attempts = attempts
            if not exc.retryable or attempts > max_retries:
                raise
            delay = min(backoff_base * (2 ** (attempts - 1)), 2.0)
            if exc.retry_after_seconds is not None and exc.retry_after_seconds >= 0:
                delay = min(exc.retry_after_seconds, 2.0)
            sleep_fn(delay)
