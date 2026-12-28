"""Contract and access-control tests for the FastAPI engine."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

import server


@pytest.fixture()
def client(monkeypatch):
    monkeypatch.delenv("ENHANCER_API_TOKEN", raising=False)

    def _sync(**_kwargs):
        return ("enhanced prompt", "offline-deterministic", True)

    def _stream(*_args, **_kwargs):
        def gen():
            yield "hello"
        return gen(), "offline-deterministic", True

    monkeypatch.setattr(server.adapter, "enhance_fast_sync", _sync)
    monkeypatch.setattr(server.adapter, "enhance_fast_stream_with_meta", _stream)
    return TestClient(server.app)


def test_non_loopback_host_is_forbidden(client):
    resp = client.post(
        "/api/enhance",
        json={"prompt": "hello"},
        headers={"host": "evil.example"},
    )
    assert resp.status_code in {400, 403}


def test_cross_origin_request_is_forbidden(client):
    resp = client.post(
        "/api/enhance",
        json={"prompt": "hello"},
        headers={"Origin": "https://evil.example"},
    )
    assert resp.status_code == 403


def test_allowed_origin_is_permitted(client):
    resp = client.post(
        "/api/enhance",
        json={"prompt": "hello"},
        headers={"Origin": "http://localhost:3005"},
    )
    assert resp.status_code == 200
    assert resp.json()["result"] == "enhanced prompt"


def test_cors_preflight_from_evil_origin_has_no_allow_origin(client):
    resp = client.options(
        "/api/enhance",
        headers={
            "Origin": "https://evil.example",
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "content-type",
        },
    )
    assert resp.headers.get("access-control-allow-origin") is None


def test_optional_bearer_token_is_required_when_configured(client, monkeypatch):
    monkeypatch.setenv("ENHANCER_API_TOKEN", "test-token")
    missing = client.post(
        "/api/enhance",
        json={"prompt": "hello"},
        headers={"Origin": "http://localhost:3005"},
    )
    assert missing.status_code == 401

    with_token = client.post(
        "/api/enhance",
        json={"prompt": "hello"},
        headers={
            "Origin": "http://localhost:3005",
            "Authorization": "Bearer test-token",
        },
    )
    assert with_token.status_code == 200


def test_prompt_over_4000_chars_returns_413(client):
    resp = client.post("/api/enhance", json={"prompt": "a" * 4001})
    assert resp.status_code == 413


def test_empty_prompt_returns_400(client):
    resp = client.post("/api/enhance", json={"prompt": "   "})
    assert resp.status_code == 400


def test_wrong_prompt_type_returns_422(client):
    resp = client.post("/api/enhance", json={"prompt": 123})
    assert resp.status_code == 422


def test_more_than_three_selected_skills_returns_422(client):
    resp = client.post(
        "/api/enhance",
        json={"prompt": "hello", "selected_skills": [f"/s{i}" for i in range(4)]},
    )
    assert resp.status_code == 422


def test_unknown_selected_skill_returns_422(client):
    resp = client.post(
        "/api/enhance",
        json={"prompt": "hello", "selected_skills": ["/not-a-real-skill"]},
    )
    assert resp.status_code == 422
    assert "Unknown selected skill" in resp.json()["detail"]


def test_invalid_selected_skill_id_returns_422(client):
    resp = client.post(
        "/api/enhance",
        json={"prompt": "hello", "selected_skills": ["/bad skill"]},
    )
    assert resp.status_code == 422


def test_health_reports_configured_and_available_providers(client):
    resp = client.get("/api/health")
    assert resp.status_code == 200
    body = resp.json()
    assert "configured_providers" in body
    assert "available_providers" in body
    assert "last_provider" in body
    assert body["status"] == "ok"


def test_stream_response_has_actual_provider_headers(client):
    resp = client.post("/api/enhance", json={"prompt": "hello", "stream": True})
    assert resp.status_code == 200
    assert resp.headers["x-provider"] == "offline-deterministic"
    assert resp.headers["x-degraded"] == "true"
    assert resp.text == "hello"


def test_models_endpoint_returns_200_and_list(client):
    resp = client.get("/v1/models")
    assert resp.status_code == 200
    assert isinstance(resp.json()["data"], list)
    assert resp.json()["data"]


def test_ipv6_loopback_host_is_allowed(client):
    resp = client.post(
        "/api/enhance",
        json={"prompt": "hello"},
        headers={"host": "[::1]:8000"},
    )
    assert resp.status_code == 200


def test_security_headers_and_request_id_are_present(client):
    resp = client.get("/api/health")
    assert resp.status_code == 200
    assert resp.headers["x-content-type-options"] == "nosniff"
    assert resp.headers["x-frame-options"] == "DENY"
    assert resp.headers["referrer-policy"] == "no-referrer"
    assert resp.headers["cache-control"] == "no-store"
    assert resp.headers["x-request-id"]


def test_oversized_body_returns_413(client):
    resp = client.post("/api/enhance", json={"prompt": "a" * 70000})
    assert resp.status_code == 413


def test_invalid_content_length_returns_400(client):
    resp = client.post(
        "/api/enhance",
        content="{}",
        headers={"content-length": "not-a-number"},
    )
    assert resp.status_code == 400


def test_non_ascii_bearer_returns_401_not_500(client, monkeypatch):
    monkeypatch.setenv("ENHANCER_API_TOKEN", "secrét")
    resp = client.post(
        "/api/enhance",
        json={"prompt": "hello"},
        headers={"Authorization": "Bearer wrong"},
    )
    assert resp.status_code == 401


def test_non_streaming_response_includes_degraded(client):
    resp = client.post("/api/enhance", json={"prompt": "hello"})
    assert resp.status_code == 200
    assert resp.json()["degraded"] is True
