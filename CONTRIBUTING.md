# Contributing to Prompt Enhancer

Thank you for your interest in improving **Prompt Enhancer**!

## How Contributions Work
- **Pull Requests Welcome:** Anyone may fork this repository, open an issue, or submit a Pull Request (PR).
- **Maintainer Approval Required:** All changes to `main` require review and approval from the repository maintainer (**Atharva Agarwal**). Work on a feature branch (e.g., `feat/my-improvement`).

## Development Setup

### Prerequisites
- **Python 3.11+**
- **Node.js 22+** and **npm**

### Install Dependencies
```bash
# Core Python engine + dev/test tools
python -m pip install -r requirements.txt -r requirements-dev.txt

# Optional: Windows floating desktop widget dependencies
python -m pip install -r requirements-widget.txt

# Next.js Web Workbench
cd prompt_local
npm ci
```
*(On Windows, you can use `py` instead of `python`.)*

Configure `.env.local` (root) from `.env.example`, and optionally `prompt_local/.env.local` from `prompt_local/.env.example` only if you change the backend URL or enable `ENHANCER_API_TOKEN`. **Never commit `.env.local` or API keys.**

## Required Verification Before Opening a PR
```bash
# Python engine, security, and widget tests
python -m pytest -q
python -m ruff check .

# Next.js typecheck, lint, unit tests, build, and prod audit
cd prompt_local
npm run lint
npm test
npm run build
npm audit --omit=dev
```

If you change API routes, schemas, skills, providers, or dependencies, update `README.md`, `PRD.md`, and `ARCHITECTURE.md` in the same PR.
