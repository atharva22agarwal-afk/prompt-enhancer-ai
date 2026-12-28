# Security Policy

## Supported Versions

Latest `main` and the most recent tagged release are supported. Older releases may not receive security fixes.

## Reporting a Vulnerability

Please do not open a public issue for a security report.

- Use GitHub's **Private Vulnerability Reporting** if enabled for this repository.
- Or contact the maintainer through the repository's private channel.

Include:
- affected version/commit and platform;
- reproduction steps or a minimal PoC;
- impact and blast radius;
- whether any secret, token, or clipboard data was exposed.

Do not include real API keys, tokens, or user clipboard contents. Redact them before sharing.

## Scope

This is a local-first tool. Relevant surfaces include the FastAPI engine, the Next.js BFF, the Tkinter widget, Windows launchers, and the bundled test/eval suites. Reports about local-only misuse by a user with their own machine are out of scope unless they affect default multi-user or remote-upstream configurations.

## Safe Harbor

We will acknowledge good-faith reports, investigate, and coordinate a fix and disclosure. Please give us a reasonable chance to remediate before public disclosure.
