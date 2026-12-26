<div align="center">

<img src="docs/images/hero-banner.jpg" alt="Prompt Enhancer — Local-First Prompt Intelligence & Skill Injection" width="100%" />

# Prompt Enhancer

**Turn rough ideas into sharp, production-ready prompts—anywhere on Windows or in your browser—with automatic, selective Agent Skill injection.**

![Python](https://img.shields.io/badge/Python-3.11%2B-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-0.115%2B-009688?logo=fastapi&logoColor=white)
![Next.js](https://img.shields.io/badge/Next.js-16.3-000000?logo=next.js&logoColor=white)
![TypeScript](https://img.shields.io/badge/TypeScript-Strict-3178C6?logo=typescript&logoColor=white)
![License](https://img.shields.io/badge/License-MIT-green)

[Features & Benefits](#benefits-why-use-prompt-enhancer) • [Screenshots](#screenshots--workflow) • [Quick Start](#quick-start-zero-struggle-setup) • [Setup for AI Assistants](#for-ai-assistants-one-shot-setup) • [Architecture](ARCHITECTURE.md) • [PRD](PRD.md)

</div>

---

## What Is Prompt Enhancer?

Most people type short, underspecified requests into AI tools (like *"build a REST API"* or *"fix this UI"*) and get generic, incomplete answers back. Stopping to look up prompt templates or remember which slash command (`/plan`, `/multiagent`, `/browser`) fits breaks focus.

**Prompt Enhancer** runs locally on your machine as two connected experiences backed by one intelligence engine:
1. **System-Wide Floating Desktop Widget (`Ctrl + Shift + E`):** Highlight text in any editor, terminal, or browser, press `Ctrl + Shift + E`, and it enhances and pastes the improved prompt right back in place.
2. **Local Web Workbench (`http://localhost:3005`):** Inspect word-by-word prompt diffs, domain/clarity metrics, 1-click dynamic clarifying chips, and searchable skill pills.

---

## Benefits: Why Use Prompt Enhancer?

| Benefit | How It Helps You |
|---|---|
| **Zero Context Switching** | Enhance prompts directly inside VS Code, Cursor, browsers, terminals, or chat apps using `Ctrl + Shift + E`. |
| **Smart Skill & Slash-Command Injection** | Auto-discovers `SKILL.md` files from `~/.gemini` + [`skills.json`](skills.json) using local **BM25 + FastEmbed CPU hybrid search** and injects **0, 1, or up to 3 bare slash commands** (`/plan`, `/multiagent`, `/browser`) **only when required**. |
| **3 Purpose-Built Postures** | Switch between **Architect** (technical rigor & contracts), **Razor** (ultra-concise, low-token), and **Maverick** (creative voice, zero AI clichés). |
| **Prompt Surgery & Transparency** | See exactly what changed (`+injected` / `-pruned`), clarity score, reasoning demand, and engineering rationale in the Web UI. |
| **Zero-Hallucination Guardrails** | Wraps raw input in nonce-delimited XML boundaries (`<pe_…>`) against prompt injection, strips conversational fluff (*"Here is your prompt:"*), and strips any `/command` not in `SkillRegistry`. |
| **Multi-Provider Resilience** | Primary **Google Gemini** (`gemini-3.5-flash-lite`) with automatic cascade to **FreeLLMAPI**, **OpenAI**, **Anthropic**, **Ollama**, and a deterministic offline fallback. |
| **100% Local & Private** | Runs on `127.0.0.1` (`:8000` and `:3005`). Your API keys live only in local `.env.local` files (ignored by `.gitignore`). |

---

## Screenshots & Workflow

### 1. Desktop Floating Widget (`Ctrl + Shift + E`)

<img src="docs/images/widget-workflow.jpg" alt="Desktop Widget 3-Step Workflow" width="100%" />

- **Highlight & Press `Ctrl + Shift + E`**: Automatically copies selection, enhances via FastAPI (`:8000`), and pastes the result back.
- **Click Floating Pill**: Enhances whatever is already on your clipboard.
- **Right-Click Floating Pill**: Switch posture (**Blue = Architect**, **Amber = Razor**, **Purple = Maverick**) or exit cleanly.

### 2. Web Workbench (`http://localhost:3005`)

| Enhanced Result & Skill Pills | Prompt Surgery (Word-Level Diff) |
| :---: | :---: |
| <img src="docs/images/web-ui-result.png" alt="Web UI Enhanced Result" width="100%" /> | <img src="docs/images/web-ui-diff.png" alt="Web UI Diff View" width="100%" /> |

<details>
<summary><strong>Click to view Intent &amp; Metrics Inspector screenshot</strong></summary>

<img src="docs/images/web-ui-metrics.png" alt="Web UI Intent and Metrics" width="100%" />

</details>

---

## Tech Stack

### Python Engine & Desktop Widget (Root)
- **API Server**: FastAPI + Uvicorn (`server.py`, port `8000`)
- **Schemas & Structured Output**: Pydantic v2 (`engine/models.py`) + Instructor (`engine/provider.py`)
- **Hybrid Skill Retrieval**: `rank_bm25` (`BM25Okapi`) + `fastembed` (`BAAI/bge-small-en-v1.5` on ONNX Runtime CPU) merged via Reciprocal Rank Fusion (`engine/skills.py`)
- **Guardrails**: XML input boundary isolation, anti-chatter stream filter, and leading slash-command validation (`engine/guardrails.py`)
- **AI Providers**: `google-genai` (`gemini-3.5-flash-lite` default), `openai` SDK (OpenAI / FreeLLMAPI / Ollama), optional `anthropic`
- **Desktop Widget**: Tkinter, `pyperclip`, `pyautogui`, `keyboard`, `requests` (`widget.py`)
- **Testing**: `pytest` (offline by default); DeepEval is an optional `[evals]` extra for live golden runs

### Next.js Web Dashboard (`prompt_local/`)
- **Framework**: Next.js `16.5.3` (App Router), React `19.2.8`, TypeScript (strict)
- **Styling & Icons**: Tailwind CSS v4 (`@tailwindcss/postcss`), `lucide-react`
- **Streaming Route**: Next.js BFF proxy (`prompt_local/src/app/api/enhance/route.ts` → `engine/provider.py`) with JSON/stream passthrough; the AI SDK was removed so there is one LLM implementation
- **Diffing & Testing**: `diff` (`WordDiffViewer.tsx`), Vitest (`npm test`)

---

## Remediation notes (v2)

This branch fixes the issues found in the audit and closes the operational loopholes around them:

- **Backend**: loopback/Host allowlist with optional bearer auth, explicit 413 for prompts over 4,000 characters, 422 when more than 3 skills are selected, and a health endpoint that reports configured vs. available providers.
- **Provider**: per-request nonce input boundaries (`<pe_…>`), cascade streams that commit each provider's chunks and set `x-provider`/`x-degraded` before the response starts, and default clarifying chips when the model omits them.
- **Widget**: transactional clipboard restore (backup → clear → copy → restore), a threading lock, a 4 px drag threshold, and lazy runtime/PID/logging setup.
- **Web**: single BFF proxy path with relative API calls, a stream-interruption sentinel surfaced by the hook, and `next typegen && tsc --noEmit` inside `npm run lint`.
- **Packaging & tests**: `pyproject.toml` (wheel includes `engine/` and `skills.json`, DeepEval only in the optional `[evals]` extra), `requirements.txt` without the `deepeval`/`click` conflict, `pytest.ini` that marks live-provider tests and skips them by default, and a GitHub Actions matrix on Ubuntu/Windows plus a Web build job.

### Security hardening (v3)

- `selected_skills` is validated as 1–3 normalized slash-command IDs, deduplicated, and filtered against `SkillRegistry`; unknown or malformed IDs return `422`. Prompt length is bounded in Pydantic and the API returns `413` over 4,000 characters (and `64 KB` at the HTTP layer).
- `SKILL.md` discovery skips symlinks/outside-root files, enforces a 64 KB per-file cap, and strips control characters/neutralizes brackets in names and descriptions.
- The BFF enforces loopback/IPv6 hosts, allowed origins and `Sec-Fetch-Site`, JSON content type (`415`), a 16 KB body cap (`413`), an upstream 40s timeout, `Cache-Control: no-store`, bounded per-client rate limiting, and allowlisted `/api/skills` query params.
- FastAPI adds request-body limiting, security headers, `x-request-id`, `X-Accel-Buffering: no` on streams, a safe 500 envelope, and non-ASCII-safe bearer comparison. Non-streaming responses include `degraded`.
- Next.js 16.5.3 and sharp 0.35.6 are upgraded; production `npm audit` is clean. Next headers include CSP, Permissions-Policy, COOP/CORP, and HSTS only when `ENABLE_HSTS=true`. Dev/start bind loopback.
- CI uses pinned Action SHAs, Python 3.11–3.14, `ruff` syntax/undefined gates, `npm audit --omit=dev`, and an explicit tracked pip-audit exception for the unfixed Pillow 13.0.0 advisory.

---

## Quick Start (Zero-Struggle Setup)

### Prerequisites
- **Windows 10 / 11** *(for `widget.py` global hotkey and `.bat` scripts; FastAPI + Next.js also run on macOS/Linux)*
- **Python 3.11+** ([python.org](https://www.python.org/downloads/)) — make sure `py` / `python` is in PATH
- **Node.js 20+** ([nodejs.org](https://nodejs.org/))
- **A Gemini API Key** (free tier works): get one at [Google AI Studio](https://aistudio.google.com/apikey) *(or configure OpenAI / Anthropic / local Ollama)*

### Step 1: Install Dependencies
Open PowerShell or Command Prompt inside the project root:

```powershell
# 1. Install Python packages (FastAPI, Instructor, Gemini SDK, BM25, FastEmbed, Widget)
py -m pip install -r requirements.txt

# 2. Install Web UI packages
cd prompt_local
npm install
cd ..
```

> **Note on FastEmbed:** On the first skill-matching query, `fastembed` downloads the lightweight `BAAI/bge-small-en-v1.5` ONNX model for CPU semantic matching. If you are offline or want BM25-only mode, set `FASTEMBED_DISABLED=1` in `.env.local`.

### Step 2: Configure Environment Variables
Copy the example env files to `.env.local`:

```powershell
copy .env.example .env.local
copy prompt_local\.env.example prompt_local\.env.local
```

Open **both** `.env.local` and `prompt_local/.env.local` and paste your API key:

```ini
API_PORT=8000
WEB_PORT=3005
DEFAULT_PROVIDER=gemini

GEMINI_API_KEY=your_gemini_api_key_here
ENHANCER_TEMPERATURE=0.4
```

*(Never commit `.env.local`—it is automatically ignored by [`.gitignore`](.gitignore).)*

### Step 3: Run the App

**One-Click on Windows:**
- Double-click **`START ENHANCER.bat`** (or run `START ENHANCER.bat` from terminal).
  - Starts **FastAPI Engine** at `http://127.0.0.1:8000`
  - Starts **Next.js Web UI** at `http://localhost:3005`
  - Launches **Floating Desktop Widget** (`Ctrl + Shift + E`)
- Double-click **`STOP ENHANCER.bat`** to shut down all Prompt Enhancer processes cleanly.

**Manual Startup (Any OS):**
```powershell
# Terminal 1 — FastAPI Engine
py -m uvicorn server:app --host 127.0.0.1 --port 8000

# Terminal 2 — Next.js Web UI
cd prompt_local
npm run dev

# Terminal 3 — Desktop Widget (Windows)
py widget.py
```

---

## For AI Assistants (One-Shot Setup)

If a user gives you this repository link and asks you to set it up or run it, read [`llms.txt`](llms.txt) for the full machine-readable manifest. Quick summary:
1. Run `py -m pip install -r requirements.txt` and `cd prompt_local && npm install`.
2. Create `.env.local` and `prompt_local/.env.local` from `.env.example` / `prompt_local/.env.example` and ask the user for `GEMINI_API_KEY`.
3. Start services (`START ENHANCER.bat` on Windows, or `uvicorn` + `npm run dev` on macOS/Linux).
4. Verify `GET http://127.0.0.1:8000/api/health` returns `200 OK` and `http://localhost:3005` returns `200 OK`.
5. Run verification tests: `py -m pytest -q` (offline; live benchmarks are skipped), `py -m pytest -q -m network` (live golden runs when keys are configured), `py widget_test.py`, and `cd prompt_local && npm run lint && npm test`.

---

## Project Structure

```text
prompt enhancer/
├── server.py                  # FastAPI server (:8000): /health, /api/health, /v1/models, /api/skills, /api/enhance
├── widget.py                  # Always-on-top Tkinter floating pill & Ctrl+Shift+E hotkey automation
├── widget_test.py             # Unit tests for widget clipboard backup/restore & hotkey logic
├── skills.json                # Configurable core slash commands & trigger descriptions
├── engine/
│   ├── models.py              # Pydantic contracts (EnhanceRequest, SurgeryResponse, DynamicChip, IntentDiagnosis)
│   ├── provider.py            # Multi-provider cascade (Gemini, FreeLLMAPI, OpenAI, Anthropic, Ollama) + offline fallback
│   ├── skills.py              # SkillRegistry: ~/.gemini discovery + rank_bm25 & fastembed RRF hybrid matching
│   └── guardrails.py          # XML boundary tags, anti-chatter filter, & slash-command validator
├── evals/
│   ├── test_skills.py         # Tests for SkillRegistry, multi-skill selectivity, guardrails, & API endpoints
│   └── test_benchmarks.py     # 15 golden benchmark scenarios across 5 domains & 3 postures
├── prompt_local/              # Next.js 16 + React 19 + Tailwind v4 Web Workbench (:3005)
│   ├── postcss.config.mjs     # Tailwind v4 PostCSS plugin configuration
│   └── src/                   # Components (SkillChipsBar, WordDiffViewer, MetricsCard), hooks, & /api/enhance fallback
├── docs/images/               # Repository hero banner, widget workflow diagram, and Web UI screenshots
├── START ENHANCER.bat         # One-click Windows launcher
├── STOP ENHANCER.bat          # One-click Windows shutdown script
├── llms.txt                   # AI-assistant setup & reference manifest
├── PRD.md                     # Product Requirements Document & I/O contracts
├── ARCHITECTURE.md            # System architecture diagram & module map
├── AGENTS.md                  # Engineering & living-documentation sync rules
├── CONTRIBUTING.md            # Fork / PR workflow & test requirements
└── LICENSE                    # MIT License (Copyright (c) 2026 Atharva Agarwal)
```

---

## Verification & Testing

```powershell
# 1. Offline Python tests (live benchmarks are skipped by default)
py -m pytest -q

# 2. Live benchmark suite (requires provider credentials; 17 tests)
py -m pytest -q -m network

# 3. Desktop widget clipboard & hotkey unit tests
py widget_test.py

# 4. Next.js lint/typecheck, Vitest suite, and production build
cd prompt_local
npm run lint
npm test
npm run build
```

---

## Troubleshooting

- **Widget pastes a generic template instead of smart AI output:** Check that `GEMINI_API_KEY` is set in `.env.local` and restart via `STOP ENHANCER.bat` → `START ENHANCER.bat`. Visit `http://127.0.0.1:8000/api/health` and confirm `"gemini"` appears in `"providers"`.
- **`Ctrl + Shift + E` doesn't copy text in an Admin window:** Run `START ENHANCER.bat` with matching privileges if you are highlighting text inside an elevated (Administrator) window.
- **No `~/.gemini` skills found:** Totally fine—`SkillRegistry` still loads all core slash commands from [`skills.json`](skills.json) automatically.
- **Widget logs:** Check `%LOCALAPPDATA%\PromptEnhancer\widget.log` for runtime diagnostics.

---

## Current Known Limitations (Honest Status)

1. **`1.5s` timeout on OpenAI-compatible providers:** `engine/provider.py` sets `timeout=1.5` for `freellmapi`, `openai`, and `ollama`, which is tight for slower models.
2. **Offline provider reporting quirk:** `enhance_fast_sync` in `engine/provider.py` checks `self.gemini_key or self.freellm_url` instead of tracking whether the offline fallback actually ran.
3. **Dual system prompts:** `server.py` / `engine/provider.py` and `prompt_local/src/app/api/enhance/route.ts` maintain separate system prompts.
4. **Optional `anthropic` package:** `anthropic` is imported dynamically in `engine/provider.py` if `ANTHROPIC_API_KEY` is set, without being pinned in `requirements.txt`.
5. **DeepEval placeholder:** `evals/test_benchmarks.py` constructs `LLMTestCase` objects without running a DeepEval scoring metric yet.

---

## Contributing & License

- **Contributing:** Fork the repository, create a feature branch, pass all verification checks, and open a Pull Request. All merges into `main` require review and approval by the maintainer. See [`CONTRIBUTING.md`](CONTRIBUTING.md).
- **License:** Released under the **MIT License** — Copyright (c) 2026 **Atharva Agarwal**. See [`LICENSE`](LICENSE).
