# Changelog

All notable changes are recorded here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and the project uses
[Semantic Versioning](https://semver.org/). Before 1.0.0, minor versions may
include breaking changes; they are listed under "Changed" or "Removed".

## [Unreleased]

### Added

- Knowledge collections: upload PDF, DOCX, Markdown, HTML, text, CSV and JSON
  files or add web pages; background ingestion with three chunking strategies;
  embeddings through Ollama or OpenAI-compatible providers; storage with
  pgvector; vector and hybrid search; a retrieval evaluation endpoint.
- `knowledge_search` tool. Citations in answers are checked against retrieved
  passages and stored on the execution with any unverified refs.
- Embeddings in the provider abstraction.
- Knowledge pages in the web UI and knowledge methods in the Python SDK.
- Runs whose final model response is empty fail with `empty_response`.
- Schedules: one-time, interval, cron (five fields, IANA time zones, daylight
  saving aware) and webhook triggers, with a Schedules page and SDK methods.
- Executions record what triggered them (`trigger`).
- MCP server at `/mcp`: Claude Desktop, claude.ai, Claude Code, Codex and other
  MCP clients can run agents, search knowledge and use memory with an API token,
  on the user's own Claude or ChatGPT plan. An "AI apps" settings tab generates
  the setup for each client.

### Changed

- PostgreSQL images are now `pgvector/pgvector:pg17`. An existing data volume
  from `postgres:17` works, but PostgreSQL may warn about a collation version
  mismatch; run `ALTER DATABASE <name> REFRESH COLLATION VERSION` for each
  database.

### Fixed

- The foreign key from `messages.execution_id` to `executions` was never created
  by the initial migration. The knowledge migration adds it.
- Chat showed a finished model call's text twice for a moment.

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
