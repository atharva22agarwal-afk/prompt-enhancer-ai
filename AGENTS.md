---
description: Workspace rules for Prompt Enhancer — keep README.md, PRD.md, ARCHITECTURE.md, and tests synchronized with every code change.
---

# Prompt Enhancer — Workspace Engineering & Documentation Rules

## 1. Living Documentation Sync Rule (Mandatory)
Whenever you modify code, configuration, dependencies, prompts, or behavior in this repository, you **must** update the affected canonical documentation files **in the same task** before finishing:

| What Changed | Required Doc Updates |
|---|---|
| New/changed API routes, request/response schemas (`engine/models.py`, `server.py`, `route.ts`), ports, or `.env.example` vars | Update `PRD.md` (Section 4 I/O Contracts) and `README.md` |
| Skill discovery, `skills.json`, multi-skill selection rules, or postures (`engine/skills.py`, `engine/provider.py`) | Update `PRD.md` (Section 3 Functional Requirements) and `README.md` |
| Providers, models, fallback cascade, or widget behavior (`widget.py`, `engine/provider.py`) | Update `ARCHITECTURE.md` and `README.md` |
| New/removed packages (`requirements.txt`, `prompt_local/package.json`) or startup scripts (`START/STOP ENHANCER.bat`) | Update `README.md` (Tech Stack & Setup) |
| Any known limitation fixed OR any new limitation/workaround introduced | Update `README.md` ("Current Known Limitations") and `PRD.md` ("Planned Improvements") |

## 2. Truthfulness & Documentation Integrity
- **Never document unimplemented features as working.** Only state file paths, symbol names, ports, model IDs, and test outputs directly observed in the current files and command output.
- **Keep known gaps honest:** If a fallback, timeout, or partial implementation exists, document it accurately in `README.md` and `PRD.md`.
- **Slash-command formatting invariant:** Injected skills/slash commands in enhanced prompts must remain bare, space-separated commands on the first line (e.g., `/plan /multiagent`), never wrapped in parentheses.

## 3. Verification Before Completion
After any behavioral code change:
1. Run Python tests: `py -m pytest evals/test_skills.py -v`
2. Run Next.js checks (when `prompt_local/` is touched): `cd prompt_local && npm run lint && npm test`
3. Restart local services (`STOP ENHANCER.bat` then `START ENHANCER.bat`) if a live FastAPI/widget change needs to take effect immediately.
