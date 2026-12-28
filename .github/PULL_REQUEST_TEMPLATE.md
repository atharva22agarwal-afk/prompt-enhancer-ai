## Summary

<!-- What changes and why? -->

## Type

- [ ] Bug fix
- [ ] Security hardening
- [ ] Feature
- [ ] Docs
- [ ] Tests/CI

## Verification

- [ ] `python -m pytest -q`
- [ ] `python -m ruff check .`
- [ ] `cd prompt_local && npm run lint && npm test && npm run build && npm audit --omit=dev`
- [ ] `git diff --check`
- [ ] No `.env.local`, secrets, or personal paths added
- [ ] Docs/`llms.txt`/`.env.example` updated when behavior changes

## Security notes

<!-- Call out auth, body limits, proxy, clipboard, or launcher changes. -->
