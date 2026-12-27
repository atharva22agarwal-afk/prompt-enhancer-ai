"""Local-only access control for the Prompt Enhancer API.

The service is designed to run on 127.0.0.1. This module enforces that
assumption for browser and non-browser clients, and optionally adds a bearer
token when ``ENHANCER_API_TOKEN`` is configured.
"""

from __future__ import annotations

import hmac
import ipaddress
import os
from urllib.parse import urlsplit

from fastapi import HTTPException, Request

ALLOWED_HOSTS = {"127.0.0.1", "localhost", "::1"}
ALLOWED_ORIGINS = {
    "http://localhost:3005",
    "http://127.0.0.1:3005",
    "http://[::1]:3005",
}
TEST_HOST = "testserver"


def _is_testing() -> bool:
    """Allow the framework's TestClient host only inside an active test."""
    return bool(os.environ.get("PYTEST_CURRENT_TEST")) or os.environ.get("ENHANCER_TESTING") == "1"


def _allowed_hosts() -> set[str]:
    hosts = set(ALLOWED_HOSTS)
    if _is_testing():
        hosts.add(TEST_HOST)
    return hosts


def _host_from_header(header_value: str) -> str:
    """Parse a Host header, including bracketed IPv6 literals."""
    try:
        return (urlsplit(f"//{header_value}").hostname or "").lower()
    except ValueError:
        return ""


def _client_is_loopback(request: Request) -> bool:
    client = request.client.host if request.client else ""
    try:
        return ipaddress.ip_address(client).is_loopback
    except ValueError:
        return False


async def local_only(request: Request) -> None:
    """Reject non-loopback hosts and cross-origin browser requests.

    Host is always checked. Origin is checked only when the browser sends one,
    so CLI/curl clients and the desktop widget are not blocked. The CORS
    middleware handles preflight before this dependency runs.
    """
    host = _host_from_header(request.headers.get("host") or "")
    if host not in _allowed_hosts():
        raise HTTPException(status_code=403, detail="Forbidden")

    if not _is_testing() and not _client_is_loopback(request):
        raise HTTPException(status_code=403, detail="Forbidden")

    origin = request.headers.get("origin")
    if origin and origin not in ALLOWED_ORIGINS:
        raise HTTPException(status_code=403, detail="Forbidden")

    token = os.environ.get("ENHANCER_API_TOKEN", "").strip()
    if token:
        auth = request.headers.get("authorization", "")
        expected = f"Bearer {token}".encode("utf-8")
        if not hmac.compare_digest(auth.encode("utf-8"), expected):
            raise HTTPException(status_code=401, detail="Unauthorized")
