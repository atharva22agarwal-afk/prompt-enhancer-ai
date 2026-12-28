# Changelog

## Unreleased

- Harden request-body limits with streaming reads on FastAPI and the Next.js BFF.
- Skip disabled FreeLLMAPI/Ollama providers and enforce a per-request total budget.
- Add bounded enhancement concurrency and clearer 503 behavior.
- Make FreeLLMAPI launching opt-in and avoid inheriting `ENHANCER_API_TOKEN`.
- Track API/Web/FreeLLMAPI/widget PIDs for exact, verified shutdown.
- Prevent the widget hotkey from wiping non-text clipboard data; poll clipboard/modifiers instead of blind sleeps.
- Rewrite `llms.txt`, sync `.env.example`, and add OSS governance files.
- Add CI pip-audit coverage for widget/dev dependencies and `pip check`.
