# Changelog

All notable changes are recorded here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and the project uses
[Semantic Versioning](https://semver.org/). Before 1.0.0, minor versions may
include breaking changes; they are listed under "Changed" or "Removed".

## [Unreleased]

## [0.1.0] - 2026-12-07

First development release.

### Added

- Server package with TOML configuration, environment overrides and a secret
  store for files, Docker secrets, environment variables and the OS keyring.
- PostgreSQL schema and Alembic migrations.
- Accounts with administrator and member roles, sessions, personal API tokens,
  audit log and login rate limiting.
- Providers for Ollama, OpenAI-compatible endpoints and Anthropic, plus a
  deterministic scripted provider for tests. API keys are encrypted at rest.
- Agents with templates, duplication, archiving, structured output, per-tool
  approval, memory settings and server-enforced limits.
- Bounded execution engine with streaming, retries, cancellation, timeouts,
  token budgets, human approval and persistent traces.
- PostgreSQL-backed worker with leases, usable embedded or standalone.
- Tools: calculator, current time, workspace file read/write/list, HTTP fetch
  with domain allowlist and SSRF protection, memory search and save.
- Long-term memory with agent scoping, provenance, expiry and full-text search.
- REST API under `/api/v1` with Server-Sent Events for live runs.
- Python SDK (`clawstack-sdk`).
- Web UI for setup, agents, chat, executions, approvals, memory, tools, usage
  and settings.
- Docker image and Docker Compose deployment with an optional Ollama profile.
- CI with unit, integration, SDK end-to-end and browser end-to-end tests.

[Unreleased]: https://github.com/arturbordignon/clawstack/compare/v0.1.0...HEAD
[0.1.0]: https://github.com/arturbordignon/clawstack/releases/tag/v0.1.0
