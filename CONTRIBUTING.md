# Contributing to Prompt Enhancer

Thank you for your interest in improving **Prompt Enhancer**!

## How Contributions Work
- **Pull Requests Welcome:** Anyone may fork this repository, open an issue, or submit a Pull Request (PR) suggesting improvements.
- **Maintainer Approval Required:** All changes to the `main` branch require explicit review and approval from the repository maintainer (**Atharva Agarwal**). Protect your fork by working on a feature branch (e.g., `feat/my-improvement`).

## Development Setup
1. Install Python dependencies (`Python 3.11+`):
   ```powershell
   py -m pip install -r requirements.txt
   ```
2. Install Web UI dependencies (`Node.js 20+`):
   ```powershell
   cd prompt_local
   npm install
   ```
3. Configure `.env.local` and `prompt_local/.env.local` from `.env.example` (never commit `.env.local` or API keys).

## Required Verification Before Opening a PR
Run all automated checks and confirm they pass:
```powershell
# Python engine & skill tests
py -m pytest evals/test_skills.py -v
py widget_test.py

# Next.js typecheck & unit tests
cd prompt_local
npm run lint
npm test
```

If you change API routes, schemas, skills, providers, or dependencies, please update `README.md`, `PRD.md`, and `ARCHITECTURE.md` in the same PR.
