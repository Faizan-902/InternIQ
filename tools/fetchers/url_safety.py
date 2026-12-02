"""
URL Safety and Server-Side Request Forgery (SSRF) Defense Module
Owner: Sadiqua Parween (Team HumanBot)
Specification: Technical Report Section 6.5, Table 10, Table 11

Guarantees:
- Enforces HTTPS scheme (allows HTTP only for local fixtures when explicitly enabled).
- Enforces approved-host allowlist restrictions.
- Rejects all IP literals (IPv4, IPv6, IPv4-mapped IPv6, integer/hex/octal encodings).
- Blocks loopback, private (RFC 1918), link-local, multicast, reserved, and cloud metadata IPs.
- Fails closed on DNS resolution errors.
- Binds connections to validated resolved IP addresses (defending against DNS rebinding).
- Enforces streaming byte limits, MIME allowlists, credential stripping, and bounded redirect re-validation.
"""

from __future__ import annotations

import ipaddress
import os
import re
import socket
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from typing import Any
from urllib.parse import urljoin, urlparse

import httpx

from tools.fetchers.errors import ConnectorError, ConnectorErrorKind, classify_http_status

# Blocked IPv4 networks
BLOCKED_IPV4_NETWORKS = [
    ipaddress.ip_network("0.0.0.0/8"),
    ipaddress.ip_network("10.0.0.0/8"),
    ipaddress.ip_network("127.0.0.0/8"),
    ipaddress.ip_network("169.254.0.0/16"),  # Link-local & Cloud Metadata (169.254.169.254)
    ipaddress.ip_network("172.16.0.0/12"),
    ipaddress.ip_network("192.168.0.0/16"),
    ipaddress.ip_network("224.0.0.0/4"),     # Multicast
    ipaddress.ip_network("240.0.0.0/4"),     # Reserved
]

# Blocked IPv6 networks
BLOCKED_IPV6_NETWORKS = [
    ipaddress.ip_network("::/128"),
    ipaddress.ip_network("::1/128"),         # Loopback
    ipaddress.ip_network("fc00::/7"),        # Unique Local Address (ULA)
    ipaddress.ip_network("fe80::/10"),       # Link-local
    ipaddress.ip_network("ff00::/8"),        # Multicast
]

DEFAULT_APPROVED_HOSTS: tuple[str, ...] = (
    "boards.greenhouse.io",
    "job-boards.greenhouse.io",
    "boards-api.greenhouse.io",
    "jobs.lever.co",
    "jobs.eu.lever.co",
    "api.lever.co",
    "api.eu.lever.co",
    "careers.google.com",
    "careers.microsoft.com",
    "amazon.jobs",
    "www.amazon.jobs",
    "www.google.com",
    "careers.adobe.com",
    "careers.salesforce.com",
    "www.atlassian.com",
    "razorpay.com",
    "zerodha.com",
    "careers.swiggy.com",
    "www.flipkartcareers.com",
    "www.nvidia.com",
    "www.ibm.com",
    "ashbyhq.com",
    "jobs.ashbyhq.com",
    "myworkdayjobs.com",
    "smartrecruiters.com",
    "jobs.smartrecruiters.com",
    "wellfound.com",
    "internshala.com",
    "unstop.com",
)

FORBIDDEN_HOSTNAMES = frozenset({
    "localhost",
    "metadata.google.internal",
    "metadata.goog",
    "instance-data",
})

FORBIDDEN_SUFFIXES = (".local", ".localhost", ".internal", ".lan", ".corp", ".home", ".invalid", ".test")

DEFAULT_ALLOWED_MIME_PREFIXES = (
    "text/html",
    "text/plain",
    "application/json",
    "application/xhtml+xml",
)

MAX_STREAM_BYTES = 2 * 1024 * 1024  # 2 MB
MAX_REDIRECT_HOPS = 3


@dataclass(frozen=True)
class ValidatedTarget:
    url: str
    scheme: str
    hostname: str
    port: int
    path_and_query: str
    bound_ip: str
    resolved_ips: tuple[str, ...]

    @property
    def host_header(self) -> str:
        default_port = 443 if self.scheme == "https" else 80
        return self.hostname if self.port == default_port else f"{self.hostname}:{self.port}"


@dataclass(frozen=True)
class SafeHttpResponse:
    status_code: int
    final_url: str
    bound_ip: str
    content_type: str
    body: bytes

    @property
    def text(self) -> str:
        return self.body.decode("utf-8", errors="replace")


def get_approved_hosts() -> tuple[str, ...]:
    """Returns approved hostnames/domain suffixes from environment or default allowlist."""
    configured = os.environ.get("INTERNIQ_APPROVED_HOSTS", "").strip()
    if configured:
        hosts = tuple(h.strip().lower().lstrip(".") for h in configured.split(",") if h.strip())
        if hosts:
            return hosts
    return DEFAULT_APPROVED_HOSTS


def is_ip_blocked(ip_str: str, allow_local_fixtures: bool = False) -> bool:
    """
    Checks if an IP address belongs to loopback, private, link-local,
    multicast, reserved, unspecified, or cloud metadata ranges.
    Also inspects IPv4-mapped IPv6 addresses.
    """
    clean = ip_str.strip().strip("[]").split("%")[0]
    try:
        ip = ipaddress.ip_address(clean)
    except ValueError:
        return True

    if allow_local_fixtures and ip.is_loopback:
        return False

    if ip.version == 4:
        return any(ip in net for net in BLOCKED_IPV4_NETWORKS)

    if ip.ipv4_mapped is not None:
        if allow_local_fixtures and ip.ipv4_mapped.is_loopback:
            return False
        if any(ip.ipv4_mapped in net for net in BLOCKED_IPV4_NETWORKS):
            return True

    return any(ip in net for net in BLOCKED_IPV6_NETWORKS)


def is_ip_literal(hostname: str) -> bool:
    """Returns True for IPv4, IPv6, integer, hex, or octal IP literals."""
    clean = hostname.strip().strip("[]").split("%")[0]
    if not clean:
        return True
    try:
        ipaddress.ip_address(clean)
        return True
    except ValueError:
        pass
    # Decimal integer IP (e.g. 2130706433) or hex IP (e.g. 0x7f000001)
    if re.fullmatch(r"(?:\d+|0x[0-9a-f]+)", clean, re.IGNORECASE):
        return True
    # Dotted octal/hex segments (e.g. 0177.0.0.1 or 0x7f.0.0.1)
    parts = clean.split(".")
    if len(parts) == 4 and all(re.fullmatch(r"(?:0x[0-9a-f]+|0[0-7]*|\d+)", p, re.IGNORECASE) for p in parts):
        return True
    return False


def is_approved_host(
    hostname: str,
    approved_hosts: Iterable[str] | None = None,
    allow_local_fixtures: bool = False,
) -> bool:
    """Checks hostname against approved hosts/suffixes."""
    lowered = hostname.lower().rstrip(".")
    if allow_local_fixtures and lowered in ("localhost", "example.com", "127.0.0.1"):
        return True
    allowlist = tuple(h.lower().lstrip(".") for h in (approved_hosts if approved_hosts is not None else get_approved_hosts()))
    return any(lowered == allowed or lowered.endswith(f".{allowed}") for allowed in allowlist)


def resolve_and_validate_url(
    url: str,
    *,
    allow_local_fixtures: bool = False,
    approved_hosts: Iterable[str] | None = None,
    allow_any_public_https: bool = False,
    resolve_fn: Callable[[str, int], list[Any]] | None = None,
) -> tuple[ValidatedTarget | None, str | None]:
    """
    Validates URL scheme, credentials, ports, literal-IP rejection, approved-host policy,
    and fail-closed DNS resolution. Returns (ValidatedTarget, None) or (None, error_reason).
    """
    if not url or not isinstance(url, str):
        return None, "Empty or invalid URL provided."

    url = url.strip()
    try:
        parsed = urlparse(url)
    except Exception as e:
        return None, f"Malformed URL: {e!s}"

    scheme = parsed.scheme.lower()
    allowed_schemes = ("https",) if not allow_local_fixtures else ("https", "http")
    if scheme not in allowed_schemes:
        return None, f"Unsupported scheme '{parsed.scheme}'. Only HTTPS is permitted for live sources."

    if parsed.username or parsed.password:
        return None, "Embedded URL credentials are forbidden."

    hostname = (parsed.hostname or "").strip().lower().rstrip(".")
    if not hostname:
        return None, "URL is missing a valid hostname."

    if is_ip_literal(hostname):
        if allow_local_fixtures and hostname in ("127.0.0.1", "::1"):
            pass
        else:
            return None, f"Literal IP address '{hostname}' is forbidden."

    if not allow_local_fixtures:
        if hostname in FORBIDDEN_HOSTNAMES or any(hostname.endswith(sfx) for sfx in FORBIDDEN_SUFFIXES):
            return None, f"Access to internal hostname '{hostname}' is forbidden."

    if not allow_any_public_https and not is_approved_host(
        hostname, approved_hosts=approved_hosts, allow_local_fixtures=allow_local_fixtures
    ):
        return None, f"Hostname '{hostname}' is not in the approved host allowlist."

    port = parsed.port
    default_port = 443 if scheme == "https" else 80
    target_port = port if port is not None else default_port
    if port is not None and not allow_local_fixtures and port not in (443,):
        return None, f"Unsupported port '{port}'. Only standard HTTPS port 443 is allowed."

    # Fail-closed DNS resolution check
    if allow_local_fixtures and hostname in ("localhost", "127.0.0.1", "::1"):
        resolved_ips = ("127.0.0.1",)
    else:
        resolver = resolve_fn or (lambda h, p: socket.getaddrinfo(h, p, type=socket.SOCK_STREAM))
        try:
            addr_info = resolver(hostname, target_port)
        except OSError as exc:
            return None, f"DNS resolution failed for '{hostname}'; failing closed ({exc!s})."

        ips: list[str] = []
        for entry in addr_info:
            sockaddr = entry[4] if isinstance(entry, tuple) and len(entry) >= 5 else entry
            resolved_ip = sockaddr[0] if isinstance(sockaddr, tuple) else str(sockaddr)
            if is_ip_blocked(resolved_ip, allow_local_fixtures=allow_local_fixtures):
                return None, f"Hostname '{hostname}' resolves to blocked IP address '{resolved_ip}'."
            if resolved_ip not in ips:
                ips.append(resolved_ip)

        if not ips:
            return None, f"DNS resolution returned no usable addresses for '{hostname}'; failing closed."
        resolved_ips = tuple(ips)

    path = parsed.path or "/"
    path_and_query = f"{path}?{parsed.query}" if parsed.query else path

    return (
        ValidatedTarget(
            url=url,
            scheme=scheme,
            hostname=hostname,
            port=target_port,
            path_and_query=path_and_query,
            bound_ip=resolved_ips[0],
            resolved_ips=resolved_ips,
        ),
        None,
    )


def validate_safe_url(
    url: str,
    allow_local_fixtures: bool = False,
    approved_hosts: Iterable[str] | None = None,
    allow_any_public_https: bool = False,
    resolve_fn: Callable[[str, int], list[Any]] | None = None,
) -> tuple[bool, str | None]:
    """
    Validates a URL against strict SSRF and safe connector requirements.

    Returns:
        (is_safe, error_reason)
    """
    target, err = resolve_and_validate_url(
        url,
        allow_local_fixtures=allow_local_fixtures,
        approved_hosts=approved_hosts,
        allow_any_public_https=allow_any_public_https,
        resolve_fn=resolve_fn,
    )
    return (target is not None), err


def build_pinned_request_args(target: ValidatedTarget) -> tuple[str, dict[str, str], dict[str, Any]]:
    """
    Returns (bound_url, host_headers, extensions) so the HTTP client connects
    directly to the validated resolved IP while preserving Host header and TLS SNI.
    """
    ip_obj = ipaddress.ip_address(target.bound_ip.split("%")[0])
    host_literal = f"[{ip_obj}]" if ip_obj.version == 6 else str(ip_obj)
    bound_url = f"{target.scheme}://{host_literal}:{target.port}{target.path_and_query}"
    headers = {"Host": target.host_header}
    extensions: dict[str, Any] = {"sni_hostname": target.hostname} if target.scheme == "https" else {}
    return bound_url, headers, extensions


def _sanitize_headers(headers: dict[str, str] | None) -> dict[str, str]:
    clean: dict[str, str] = {}
    for k, v in (headers or {}).items():
        if k.lower() in {"authorization", "cookie", "proxy-authorization"}:
            continue
        clean[k] = v
    return clean


def safe_stream_get_typed(
    url: str,
    *,
    source_id: str = "user_url",
    client: httpx.Client | None = None,
    allow_local_fixtures: bool = False,
    approved_hosts: Iterable[str] | None = None,
    allow_any_public_https: bool = False,
    resolve_fn: Callable[[str, int], list[Any]] | None = None,
    timeout: float = 8.0,
    max_bytes: int = MAX_STREAM_BYTES,
    max_redirects: int = MAX_REDIRECT_HOPS,
    headers: dict[str, str] | None = None,
    allowed_mime_prefixes: tuple[str, ...] = DEFAULT_ALLOWED_MIME_PREFIXES,
) -> SafeHttpResponse:
    """
    Performs a safe, streaming HTTP GET raising typed ConnectorError on failure.
    """
    current_url = url
    req_headers = _sanitize_headers(headers)

    for hop in range(max_redirects + 1):
        validated, err = resolve_and_validate_url(
            current_url,
            allow_local_fixtures=allow_local_fixtures,
            approved_hosts=approved_hosts,
            allow_any_public_https=allow_any_public_https,
            resolve_fn=resolve_fn,
        )
        if validated is None:
            prefix = "Redirect destination rejected" if hop > 0 else "URL rejected by security controls"
            raise ConnectorError(
                ConnectorErrorKind.ACCESS_DENIED,
                f"{prefix}: {err}",
                source_id=source_id,
                retryable=False,
            )

        try:
            owns_client = client is None
            http_client = client or httpx.Client(timeout=timeout, follow_redirects=False)
            try:
                if owns_client:
                    request_url, pinned_headers, extensions = build_pinned_request_args(validated)
                    merged_headers = {**req_headers, **pinned_headers}
                else:
                    request_url = current_url
                    merged_headers = dict(req_headers)
                    extensions = {}

                with http_client.stream(
                    "GET",
                    request_url,
                    headers=merged_headers,
                    timeout=timeout,
                    follow_redirects=False,
                    extensions=extensions or None,
                ) as response:
                    if response.status_code in (301, 302, 303, 307, 308):
                        location = response.headers.get("Location")
                        if not location:
                            raise ConnectorError(
                                ConnectorErrorKind.MALFORMED_RESPONSE,
                                "Redirect response missing Location header.",
                                source_id=source_id,
                                status_code=response.status_code,
                                retryable=False,
                            )
                        if hop >= max_redirects:
                            raise ConnectorError(
                                ConnectorErrorKind.ACCESS_DENIED,
                                f"Exceeded maximum redirect limit ({max_redirects}).",
                                source_id=source_id,
                                status_code=response.status_code,
                                retryable=False,
                            )
                        current_url = urljoin(current_url, location.strip())
                        req_headers = _sanitize_headers(req_headers)
                        continue

                    if response.status_code >= 400:
                        kind, retryable = classify_http_status(response.status_code)
                        retry_after = None
                        raw_ra = response.headers.get("Retry-After")
                        if raw_ra:
                            try:
                                retry_after = float(raw_ra)
                            except ValueError:
                                retry_after = None
                        raise ConnectorError(
                            kind,
                            f"HTTP error {response.status_code} while fetching URL.",
                            source_id=source_id,
                            status_code=response.status_code,
                            retryable=retryable,
                            retry_after_seconds=retry_after,
                        )

                    content_length = response.headers.get("Content-Length")
                    if content_length:
                        try:
                            if int(content_length) > max_bytes:
                                raise ConnectorError(
                                    ConnectorErrorKind.MALFORMED_RESPONSE,
                                    f"Response Content-Length exceeds maximum allowed size ({max_bytes} bytes).",
                                    source_id=source_id,
                                    retryable=False,
                                )
                        except ValueError:
                            pass

                    content_type = (response.headers.get("Content-Type") or "").split(";")[0].strip().lower()
                    if content_type and allowed_mime_prefixes and not any(
                        content_type.startswith(prefix) for prefix in allowed_mime_prefixes
                    ):
                        raise ConnectorError(
                            ConnectorErrorKind.MALFORMED_RESPONSE,
                            f"Unsupported MIME type '{content_type}'.",
                            source_id=source_id,
                            retryable=False,
                        )

                    chunks: list[bytes] = []
                    total_bytes = 0
                    for chunk in response.iter_bytes():
                        total_bytes += len(chunk)
                        if total_bytes > max_bytes:
                            raise ConnectorError(
                                ConnectorErrorKind.MALFORMED_RESPONSE,
                                f"Response body exceeds maximum allowed size ({max_bytes} bytes).",
                                source_id=source_id,
                                retryable=False,
                            )
                        chunks.append(chunk)

                    return SafeHttpResponse(
                        status_code=response.status_code,
                        final_url=validated.url,
                        bound_ip=validated.bound_ip,
                        content_type=content_type,
                        body=b"".join(chunks),
                    )
            finally:
                if owns_client:
                    http_client.close()
        except ConnectorError:
            raise
        except httpx.TimeoutException as exc:
            raise ConnectorError(
                ConnectorErrorKind.TIMEOUT,
                f"Request timed out after {timeout}s.",
                source_id=source_id,
                retryable=True,
            ) from exc
        except httpx.TransportError as exc:
            raise ConnectorError(
                ConnectorErrorKind.UPSTREAM_ERROR,
                f"Transport error while fetching URL: {exc!s}",
                source_id=source_id,
                retryable=True,
            ) from exc
        except Exception as exc:
            raise ConnectorError(
                ConnectorErrorKind.UPSTREAM_ERROR,
                f"Failed to fetch listing from URL: {exc!s}",
                source_id=source_id,
                retryable=False,
            ) from exc

    raise ConnectorError(
        ConnectorErrorKind.ACCESS_DENIED,
        f"Exceeded maximum redirect limit ({max_redirects}).",
        source_id=source_id,
        retryable=False,
    )


def safe_stream_get(
    url: str,
    *,
    client: httpx.Client | None = None,
    allow_local_fixtures: bool = False,
    approved_hosts: Iterable[str] | None = None,
    resolve_fn: Callable[[str, int], list[Any]] | None = None,
    timeout: float = 8.0,
    max_bytes: int = MAX_STREAM_BYTES,
    max_redirects: int = MAX_REDIRECT_HOPS,
    headers: dict[str, str] | None = None,
    allowed_mime_prefixes: tuple[str, ...] = DEFAULT_ALLOWED_MIME_PREFIXES,
) -> tuple[SafeHttpResponse | None, str | None]:
    """
    Safe streaming HTTP GET returning (SafeHttpResponse, None) or (None, error_message).
    """
    try:
        resp = safe_stream_get_typed(
            url,
            client=client,
            allow_local_fixtures=allow_local_fixtures,
            approved_hosts=approved_hosts,
            resolve_fn=resolve_fn,
            timeout=timeout,
            max_bytes=max_bytes,
            max_redirects=max_redirects,
            headers=headers,
            allowed_mime_prefixes=allowed_mime_prefixes,
        )
        return resp, None
    except ConnectorError as exc:
        return None, exc.message
