"""Local-only access control for the Prompt Enhancer API.

The service is designed to run on 127.0.0.1. This module enforces that
assumption for browser and non-browser clients, and optionally adds a bearer
token when ``ENHANCER_API_TOKEN`` is configured.
"""

from __future__ import annotations

import hmac
import os

from fastapi import HTTPException, Request

ALLOWED_HOSTS = {"127.0.0.1", "localhost"}
ALLOWED_ORIGINS = {"http://localhost:3005", "http://127.0.0.1:3005"}
TEST_HOST = "testserver"


def _is_testing() -> bool:
    """Allow the framework's TestClient host only inside an active test."""
    return bool(os.environ.get("PYTEST_CURRENT_TEST")) or os.environ.get("ENHANCER_TESTING") == "1"


def _allowed_hosts() -> set[str]:
    hosts = set(ALLOWED_HOSTS)
    if _is_testing():
        hosts.add(TEST_HOST)
    return hosts


async def local_only(request: Request) -> None:
    """Reject non-loopback hosts and cross-origin browser requests.

    Host is always checked. Origin is checked only when the browser sends one,
    so CLI/curl clients and the desktop widget are not blocked. The CORS
    middleware handles preflight before this dependency runs.
    """
    host = (request.headers.get("host") or "").split(":")[0].lower()
    if host not in _allowed_hosts():
        raise HTTPException(status_code=403, detail="Forbidden")

    origin = request.headers.get("origin")
    if origin and origin not in ALLOWED_ORIGINS:
        raise HTTPException(status_code=403, detail="Forbidden")

    token = os.environ.get("ENHANCER_API_TOKEN", "").strip()
    if token:
        auth = request.headers.get("authorization", "")
        if not hmac.compare_digest(auth, f"Bearer {token}"):
            raise HTTPException(status_code=401, detail="Unauthorized")
