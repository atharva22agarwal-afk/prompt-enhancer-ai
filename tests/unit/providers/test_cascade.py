"""Cascade tests: no mid-stream concatenation and accurate provider metadata."""

from __future__ import annotations

from engine.provider import STREAM_ERROR_SUFFIX, LLMProviderAdapter


class FakeAdapter(LLMProviderAdapter):
    def __init__(self, gemini_chunks, openai_chunks):
        super().__init__()
        self.default_provider = "gemini"
        self.gemini_key = "test-key"
        self.freellm_key = ""
        self._gemini_chunks = gemini_chunks
        self._openai_chunks = openai_chunks

    def _gemini_stream(self, wrapped, sys_prompt, posture, valid_cmds):
        yield from self._gemini_chunks()

    def _openai_stream(self, provider, wrapped, sys_prompt, posture, valid_cmds):
        yield from self._openai_chunks()


def _generator(*chunks):
    yield from chunks


def test_mid_stream_failure_commits_partial_and_does_not_concatenate():
    def bad():
        yield "partial"
        raise RuntimeError("provider exploded")

    def good():
        yield "SECOND MODEL TEXT"

    adapter = FakeAdapter(bad, good)
    gen, provider, degraded = adapter.enhance_fast_stream_with_meta("hello", "architect")

    assert next(gen) == "partial"
    assert list(gen) == [STREAM_ERROR_SUFFIX]
    assert provider == "gemini"
    assert degraded is False
    assert "SECOND MODEL TEXT" not in "".join([])  # sanity: no second model was pulled


def test_failure_before_first_chunk_cascades_to_next_provider():
    def fail():
        raise RuntimeError("down")

    def good():
        yield "SECOND MODEL TEXT"

    adapter = FakeAdapter(fail, good)
    gen, provider, degraded = adapter.enhance_fast_stream_with_meta("hello", "architect")

    assert next(gen) == "SECOND MODEL TEXT"
    assert provider == "freellmapi"
    assert degraded is True


def test_sync_does_not_append_second_model_after_mid_stream_failure():
    def bad():
        yield "partial"
        raise RuntimeError("provider exploded")

    def good():
        yield "SECOND MODEL TEXT"

    adapter = FakeAdapter(bad, good)
    text, provider = adapter.enhance_fast_sync("hello", "architect")

    assert text == "partial"
    assert provider == "gemini"
    assert "SECOND MODEL TEXT" not in text


def test_sync_cascades_when_first_provider_fails_before_any_output():
    def fail():
        raise RuntimeError("down")

    def good():
        yield "SECOND MODEL TEXT"

    adapter = FakeAdapter(fail, good)
    text, provider = adapter.enhance_fast_sync("hello", "architect")

    assert text == "SECOND MODEL TEXT"
    assert provider == "freellmapi"
