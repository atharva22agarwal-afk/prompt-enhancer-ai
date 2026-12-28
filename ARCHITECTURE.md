# Architecture — Prompt Enhancer

## High-Level System Flow

```mermaid
flowchart LR
    subgraph Clients
        W["widget.py (Tkinter + Ctrl+Shift+E)"]
        UI["Next.js Web UI (:3005)"]
    end

    subgraph FastAPI["FastAPI Engine (:8000)"]
        API["server.py (/api/enhance, /api/skills, /api/health)"]
        SR["engine/skills.py (SkillRegistry + skills.json + ~/.gemini)"]
        GR["engine/guardrails.py (XML Boundary + Anti-Chatter)"]
        PR["engine/provider.py (LLMProviderAdapter)"]
    end

    subgraph NextFallback["Next.js Fallback (:3005)"]
        NAPI["/api/enhance (route.ts + ratelimit.ts)"]
    end

    subgraph Providers["Upstream LLM Providers"]
        GEM["Google Gemini (gemini-3.5-flash-lite)"]
        FL["FreeLLMAPI (:3001)"]
        OAI["OpenAI / Anthropic / Ollama (:11434)"]
        OFF["Offline Deterministic Fallback"]
    end

    W -->|"POST mode=fast"| API
    UI -->|"GET /api/skills"| API
    UI -->|"POST mode=surgery"| API
    UI -.->|"Fallback if :8000 unreachable"| NAPI

    API --> SR
    API --> PR
    PR --> GR
    PR --> GEM --> FL --> OAI --> OFF
    NAPI --> GEM --> FL
```

---

## Component Responsibilities

| File | Responsibility |
|---|---|
| [`server.py`](server.py) | FastAPI app setup, CORS, `/health`, `/api/health`, `/v1/models`, `/api/skills`, `/api/enhance` routing (`fast` sync, `fast` stream, `surgery`). |
| [`engine/models.py`](engine/models.py) | Strict Pydantic schemas: `EnhanceRequest`, `DynamicChip`, `IntentDiagnosis`, `SurgeryResponse`. |
| [`engine/skills.py`](engine/skills.py) | Parses `skills.json` and `~/.gemini/**/SKILL.md` into `SkillInfo`; runs hybrid `BM25Okapi` + `fastembed` RRF ranking (`select_relevant`, `auto_match_skills` with non-redundant token deduplication), and `build_prompt_context`. |
| [`engine/guardrails.py`](engine/guardrails.py) | `wrap_input_boundary`, `strip_anti_chatter`, `validate_leading_skills` (zero-hallucination slash-command filter), and `AntiChatterStreamFilter` for streaming tokens. |
| [`engine/security.py`](engine/security.py) | Loopback/Host/Origin policy, optional bearer auth, and local-only dependency guards. |
| [`engine/provider.py`](engine/provider.py) | Multi-provider cascade (`gemini`, `freellmapi`, `openai`, `anthropic`, `ollama`) using `google-genai`, `instructor`, and `openai`, plus `_offline_fast_enhance` / `_offline_surgery_response`. |
| [`widget.py`](widget.py) | Transparent always-on-top Tkinter circle (`WS_EX_NOACTIVATE`), global `Ctrl+Shift+E` hotkey, clipboard copy/paste automation, posture persistence (`%LOCALAPPDATA%\PromptEnhancer\config.json`). |
| [`prompt_local/src/hooks/usePromptEnhancer.ts`](prompt_local/src/hooks/usePromptEnhancer.ts) | Client state, `localStorage` history, skill fetching/selection, and the single `/api/enhance` BFF call (streaming or JSON) to FastAPI `:8000`. |
| [`prompt_local/src/components/SkillChipsBar.tsx`](prompt_local/src/components/SkillChipsBar.tsx) | Core skill pills + searchable drawer for all discovered `~/.gemini` skills. |
| [`prompt_local/src/app/api/enhance/route.ts`](prompt_local/src/app/api/enhance/route.ts) | Next.js BFF proxy that forwards `/api/enhance` (JSON or stream) to the Python engine, copies provider/degraded headers, enforces loopback/IPv6 hosts, allowed origins/`Sec-Fetch-Site`, JSON content type, a 64 KB bounded body, 40s upstream timeout, `Cache-Control: no-store`, and rate limiting (`ratelimit.ts`). |
| [`prompt_local/postcss.config.mjs`](prompt_local/postcss.config.mjs) | Tailwind CSS v4 PostCSS plugin configuration for the Web Workbench UI. |
| [`llms.txt`](llms.txt) | Machine-readable setup and verification manifest for AI coding assistants. |
