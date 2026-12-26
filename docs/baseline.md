# Remediation Baseline

- **Date:** 2026-12-27
- **Repo:** `atharva22agarwal-afk/prompt-enhancer-ai`
- **Base commit:** `e32927c` (`feat: initial public release of Prompt Enhancer`)
- **Tag:** `v1.0.0` (created and pushed)
- **Branch:** `fix/remediation`
- **Working copy:** `C:\Users\athar\OneDrive\Desktop\prompt enhancer` (junction from `C:\Users\athar\Desktop\prompt enhancer`)

## Toolchain

- Python 3.14.3, pytest 9.1.1
- Node v24.13.1, npm 11.8.0
- `uv` not assumed; `pip` + `requirements.txt` is the primary path

## Branch protection (solo maintainer)

Before this remediation, `main` had `enforce_admins: true` and
`required_approving_review_count: 1`, which blocked the owner from approving and
merging their own PR. The legacy `enforce_admins` update endpoint returned 404
through `gh api`, so the plan's first step was applied to the review count:

- `required_approving_review_count: 0`
- `dismiss_stale_reviews: true`
- `enforce_admins` remains `true` (the legacy update endpoint returned 404;
  `required_approving_review_count: 0` unblocks solo merges without disabling
  admin enforcement for the rest of the rule set)

## Baseline test results

```text
$ py -m pytest -q
WARNING enhancer.provider:provider.py:312 Instructor ollama failed: ...
2 failed, 34 passed in 123.17s
```

Failures:

- `evals/test_benchmarks.py::test_golden_prompt_intent_and_guardrails[extract-2]`
- `evals/test_benchmarks.py::test_posture_density_differentiation`

These are benchmark/fixture issues to be isolated or corrected in P5-07.

## Known clean-clone defects (prior verification)

- `npm ci` in a clean clone fails with `ERESOLVE`: `vitest@5.0.5` requires
  `@types/node@^22 || >=24`, while `package.json` pins `@types/node@^20`.
- `tsc --noEmit` before a build fails with `TS2304: Cannot find name
  'LayoutProps'` at `src/app/layout.tsx:20` because Next.js 16 typegen output
  (`.next/types`) is not generated.
- `npm run build` passes.
- `py -m pytest evals/test_skills.py` passes (11 tests) at baseline.
