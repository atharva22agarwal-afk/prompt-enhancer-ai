"""Provider URL and timeout configuration tests."""

import pytest

from engine.provider import LLMProviderAdapter, SURGERY_TIMEOUT_S, get_configured_providers


def _clear_provider_env(monkeypatch):
    for name in (
        "GEMINI_API_KEY",
        "OPENAI_API_KEY",
        "ANTHROPIC_API_KEY",
        "FREELLMAPI_URL",
        "OLLAMA_BASE_URL",
    ):
        monkeypatch.delenv(name, raising=False)


def test_empty_freellm_and_ollama_urls_disable_providers(monkeypatch):
    _clear_provider_env(monkeypatch)
    monkeypatch.setenv("FREELLMAPI_URL", "")
    monkeypatch.setenv("OLLAMA_BASE_URL", "")

    assert get_configured_providers() == []

    adapter = LLMProviderAdapter()
    assert adapter.freellm_url == ""
    assert adapter.freellm_base == ""
    assert adapter.ollama_base == ""


def test_invalid_provider_url_scheme_is_rejected(monkeypatch):
    _clear_provider_env(monkeypatch)
    monkeypatch.setenv("FREELLMAPI_URL", "ftp://example.com/v1")

    with pytest.raises(ValueError, match="FREELLMAPI_URL"):
        get_configured_providers()


def test_surgery_timeout_defaults_to_twenty_seconds():
    assert SURGERY_TIMEOUT_S == 20.0
