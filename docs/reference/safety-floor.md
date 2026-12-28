<!-- Written from the code by `python -m factory.docs write`, run in `engine/`. Do not edit this page: change the code, then run that command. -->

# The safety floor

A change that touches any of these paths waits for your approval, whatever its ticket says. [The safety model](../concepts/safety.md) says why.

| Kind of change | Paths |
| --- | --- |
| Pipelines and checks | `.github/**`, `.gitlab-ci.yml`, `bitbucket-pipelines.yml`, `.circleci/**`, `**/Makefile`, `**/justfile` |
| How the code is deployed | `deploy/**`, `infra/**`, `**/Dockerfile*`, `**/docker-compose*.y*ml`, `**/compose*.y*ml`, `**/*.tf` |
| Dependencies | `**/package.json`, `**/package-lock.json`, `**/pnpm-lock.yaml`, `**/yarn.lock`, `**/pyproject.toml`, `**/uv.lock`, `**/requirements*.txt`, `**/Pipfile*`, `**/go.mod`, `**/go.sum`, `**/Cargo.toml`, `**/Cargo.lock`, `**/Gemfile*`, `**/*.gradle*`, `**/Package.swift`, `**/Package.resolved` |
| AI prompts and model settings | `**/prompts/**`, `**/*.prompt`, `**/*.prompt.*` |
| Secrets and config | `**/.env*`, `**/*.env`, `**/secrets/**`, `**/*.pem`, `**/*.key` |
| Instructions for agents | `**/AGENTS.md`, `**/CLAUDE.md`, `.claude/**`, `.codex/**` |
| Files a repository keeps for the factory | `.factory/**` |
| Weaker tests (a test file was deleted) | A file that the change deletes and that matches one of: `**/test_*.py`, `**/*_test.*`, `**/*.test.*`, `**/*.spec.*`, `tests/**`, `**/tests/**`, `**/__tests__/**` |
| This project's own floor | The patterns you added for the ticket's project in the Console |
| This repository's setup script | The one path you chose as the setup script of the ticket's repository |

In a pattern, `*` is anything but a slash, `**` is anything, slashes included, and `?` is one character.
