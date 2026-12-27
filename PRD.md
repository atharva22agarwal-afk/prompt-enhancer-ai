# Product Requirements Document (PRD) — Prompt Enhancer

**Status:** Active (Local Desktop + Web v1.x)  
**Canonical Scope:** Root Python FastAPI Engine (`server.py`, `engine/`), Desktop Widget (`widget.py`), and Next.js Web UI (`prompt_local/`).

---

## 1. Motive & Problem Statement

### The Problem
1. **Underspecified Prompts:** Users frequently write short, ambiguous requests (e.g., *"make a dashboard"*) that cause LLMs to guess requirements, miss edge cases, or produce generic boilerplate.
2. **Workflow Friction:** Copying text into a separate prompt-engineering web app, waiting for a rewrite, and copying it back breaks concentration across editors, terminals, and browsers.
3. **Skill Under-Utilization:** Users have dozens or hundreds of specialized Agent Skills and Slash Commands (`/plan`, `/multiagent`, `/frontend-design`, `/browser`, `/goal`, etc.), but forget which ones exist or when to combine them.

### The Goal
Provide an ultra-fast, local-first **Prompt Intelligence Engine** that:
- Sharpens raw prompts **without answering them** and **without distorting user intent**.
- Works **in-place across Windows** (`widget.py` + `Ctrl+Shift+E`) and **interactively in the browser** (`prompt_local/`).
- Automatically discovers local skills and injects **0, 1, or multiple (up to 3) bare slash commands** strictly when the task demands them.

### Non-Goals
- Does **not** execute or answer the user's task itself.
- Does **not** act as a multi-tenant cloud SaaS (designed strictly for `127.0.0.1` / `localhost`).

---

## 2. Target Users & Core Flows

### Persona A: In-Flow Desktop User (`widget.py`)
- **Trigger:** Highlights text anywhere on Windows and presses `Ctrl+Shift+E` (or clicks the floating button for clipboard text).
- **Flow:** Auto-copy (`Ctrl+C`) → `POST http://127.0.0.1:8000/api/enhance` (`mode="fast"`) → replace selection (`Ctrl+V`) → restore clipboard on failure.

### Persona B: Web Workbench User (`prompt_local` on `:3005`)
- **Trigger:** Opens `http://localhost:3005`, writes/pastes a prompt, optionally toggles skills in `SkillChipsBar`, selects a posture, and clicks **Enhance**.
- **Flow:** Calls FastAPI `:8000` in `mode="surgery"` (returning `SurgeryResponse` with diff/metrics/chips), or falls back to Next.js `POST /api/enhance` (`stream: true`).

---

## 3. Functional Requirements

### FR-1: Three Enhancement Postures
| Posture | Intent | Behavior |
|---|---|---|
| `architect` (default) | Technical rigor, systems, code | Enforces strict types, error handling, I/O contracts, edge cases, structured sections. |
| `razor` | Concise, high-density, low-token | Strips conversational fat; targets minimal token count with direct instructions. |
| `maverick` | Creative, narrative, voice | Prioritizes pacing, natural human voice, avoids clichés and rigid corporate templates. |

### FR-2: Two Execution Modes
- **`fast` mode:** Low-latency plain text or streaming text (`StreamingResponse` or `{ result, enhanced_prompt, provider, posture }`).
- **`surgery` mode:** Structured JSON validated against `SurgeryResponse` via `instructor`:
  - `enhanced_prompt`: Clean, ready-to-use prompt with zero chatter.
  - `clarifying_chips`: Up to 3 contextual 1-click refinements (`DynamicChip`).
  - `intent`: `domain`, `reasoning_demand`, `clarity_score` (`0.0–1.0`).
  - `pruned_filler`, `injected_clauses`, `rationale`, `applied_skills`.

### FR-3: Skill & Slash-Command Discovery & Multi-Skill Selectivity
- **Sources:** Merge configurable [`skills.json`](skills.json) (higher precedence, written with clear trigger conditions) with auto-discovered `SKILL.md` files under `~/.gemini/skills`, `~/.gemini/antigravity/builtin/skills`, and `~/.gemini/config/plugins/*/skills` (excluding `disabled_skills`, `swarm_monitor`, `swarm_pane`), capturing up to 500 characters of description.
- **Hybrid Retrieval:** Rank candidate skills using `rank_bm25` (`BM25Okapi`) + `fastembed` (`BAAI/bge-small-en-v1.5` ONNX CPU embeddings) combined via Reciprocal Rank Fusion (RRF), gracefully falling back to BM25-only if FastEmbed is unavailable or `FASTEMBED_DISABLED=1`.
- **Cardinality Rule (Strict):**
  - **0 skills:** Simple, factual, or self-contained prompts receive **no** slash commands.
  - **1 skill:** Single-domain prompts receive 1 bare slash command.
  - **Multiple skills (2–3 max):** Only when the prompt genuinely spans multiple distinct workflows (e.g., `/plan /multiagent /browser`). Never stack redundant/synonymous skills for the same capability.
- **Formatting Rule:** Injected commands MUST be bare, space-separated slash commands at the very start of the enhanced prompt (e.g., `/plan /multiagent`), **never** wrapped in parentheses like `(/plan)` so downstream chat UIs trigger them natively.
- **Manual Override:** Any `selected_skills` passed in `EnhanceRequest` MUST be included.

### FR-4: Guardrails & Security
- Wrap raw user input in per-request nonce-delimited `<pe_…>…</pe_…>` XML boundary tags (`wrap_input_boundary_with_nonce`) so user text cannot spoof a fixed `<user_input>` block; this prevents prompt injection inside user text from hijacking the enhancer.
- Strip conversational preambles/postambles (`strip_anti_chatter`, `AntiChatterStreamFilter`).
- Validate leading slash commands on enhanced prompts (`validate_leading_skills`): unwraps accidental parentheses, strips any hallucinated `/command` not present in `SkillRegistry`, and caps auto-injected commands at 3.
- Next.js `/api/enhance` restricts `Host` to `localhost` / `127.0.0.1` and enforces an in-memory sliding-window rate limit (`20` requests per `60s` per IP in `ratelimit.ts`).
- The FastAPI server rejects prompts longer than 4,000 characters with `413`, rejects explicit skill lists longer than 3 with `422`, and requires loopback/allowed `Host` headers (or `ENHANCER_TESTING=1`) with optional bearer auth. Unknown selected skill IDs also return `422`; the HTTP layer caps request bodies at 64 KB and adds security headers, `x-request-id`, and a safe 500 envelope.

### FR-5: Multi-Provider Cascade & Graceful Degradation
- Python backend (`engine/provider.py`) cascades in priority order starting from `DEFAULT_PROVIDER`: `gemini` → `freellmapi` → `openai` → `anthropic` → `ollama` → deterministic offline template.
- Next.js backend (`route.ts`) cascades Gemini models (`gemini-flash-lite-latest`, `gemini-3.5-flash-lite`, `gemini-3.1-flash-lite-preview`, `gemini-3.5-flash`) → FreeLLMAPI (`127.0.0.1:3001`).

---

## 4. Deterministic Input / Output Contracts

### `POST /api/enhance` (FastAPI `:8000`)
- **Input (`EnhanceRequest`):**
  - `prompt`: `string` (required, trimmed non-empty, `1 <= len <= 4000`)
  - `posture`: `"architect" | "razor" | "maverick"` (default `"architect"`)
  - `mode`: `"fast" | "surgery"` (default `"fast"`)
  - `stream`: `boolean` (default `false`)
  - `selected_skills`: `string[]` (default `[]`)
- **Edge Cases / Error Responses:**
  - Empty/whitespace `prompt` → `400 Bad Request` (`"Missing prompt"`)
  - `len(prompt) > 4000` → `413 Payload Too Large`
  - Malformed JSON / wrong types → `422 Unprocessable Entity` (FastAPI/Pydantic)

### `GET /api/skills` (FastAPI `:8000`)
- **Query params:** `q` (optional filter string), `reload` (`boolean`, forces re-scan of `skills.json` + `~/.gemini`).
- **Output:** `{ "skills": SkillInfo[], "total": number }`.

### `GET /api/health`, `GET /health`, and `GET /v1/models` (FastAPI `:8000`)
- **Health Output:** `{ "status": "ok", "service": "prompt-enhancer-engine", "port": number, "configured_providers": string[], "available_providers": string[], "last_provider": string, "last_degraded": boolean, "skills_count": number }`.
- **Models Output (`/v1/models`):** OpenAI-compatible `{ "object": "list", "data": [{ "id": string, "object": "model", "owned_by": "prompt-enhancer-engine" }] }` for local port-8000 model scanners.

---

## 5. Quality Gates & Roadmap

### Current Verification Gates
- `python -m pytest -q` (Unit, integration security, skill registry, guardrails, cascade, and widget tests; live network benchmarks skipped by default)
- `python -m ruff check .` (Targeted syntax/undefined-name lint gate)
- `cd prompt_local && npm run lint && npm test && npm run build && npm audit --omit=dev` (Typegen, strict TypeScript, ESLint, Vitest BFF + hook tests, production build, and prod dependency audit)

### Planned Improvements (Backlog)
1. **Cross-Platform Desktop Widget:** macOS/Linux tray/floating-widget equivalent alongside the existing Windows Tkinter widget.
2. **Skill Precision Eval Matrix:** Expand `evals/` with 30+ labeled `(prompt -> expected_skills)` test cases including negative (`0 skills`) cases.
3. **Pillow Security Tracking:** Remove the explicit `--ignore-vuln CVE-2026-137940` exception in `.github/workflows/ci.yml` once an upstream fixed release ships.
