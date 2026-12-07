# Roadmap

This lists what exists and what is planned, in rough order. Plans change with
what users need; open an issue to argue for a different order.

## Built (0.1)

- Configuration from TOML and environment, secret store (files, Docker secrets,
  environment, OS keyring), startup validation
- PostgreSQL schema with Alembic migrations
- Users, roles, sessions, API tokens, audit log, login rate limiting
- Providers: Ollama, OpenAI-compatible, Anthropic, scripted test provider;
  encrypted API keys; connection checks; model listing; optional pricing
- Agents: CRUD, templates, duplication, archiving, structured output, limits
- Execution engine: bounded loop, streaming, retries, cancellation, timeouts,
  token budgets, human approval, persistent traces, run snapshots
- PostgreSQL-backed worker with leases; embedded or standalone
- Tools: calculator, current time, workspace files, HTTP fetch with allowlist
  and SSRF protection, memory search and save
- Long-term memory with scoping, provenance, expiry and full-text search
- Knowledge retrieval: collections, ingestion of PDF, DOCX, Markdown, HTML, text,
  CSV, JSON and URLs, three chunking strategies, embeddings through providers,
  pgvector storage, vector and hybrid search, verified citations, retrieval
  evaluation
- Schedules: one-time, interval, cron with time zones, and incoming webhooks
- MCP server so Claude and ChatGPT apps can use agents, knowledge and memory
- REST API, SSE streaming, Python SDK (sync)
- Web UI for all of the above
- Docker image and Compose deployment, CI, browser end-to-end tests

## Next

1. **Task inbox for connected apps.** Schedules that create tasks for the
   user's own Claude Code or Codex to pick up over MCP and report back, so
   scheduled work can run on the user's plan. OAuth for MCP, so claude.ai users
   can connect without pasting a token.
2. **Retrieval at larger scale.** Per-dimension HNSW indexes, an optional
   reranking model, scheduled re-crawling of URL sources.
3. **Vector memory.** Optional embeddings for memory recall, reusing the RAG
   embedding pipeline.
4. **Async Python SDK** and SDK publication on PyPI; image publication on each
   release (the workflow exists).
5. **Multi-agent workflows.** Sequential and parallel steps, a supervisor that
   delegates to specialist agents with a delegation depth limit, shared task
   context, approval steps, and a combined budget and trace.
6. **Skills and plugins.** A manifest format (metadata, version, permissions,
   dependencies), install and disable per instance, and execution of third-party
   code out of process in an isolated sandbox. Community skills will not run
   inside the API or worker process.
7. **More tools.** Web search through configured providers, document processing,
   database access through explicitly configured read-only connectors.
8. **Outgoing webhooks** for run completion and approval requests.
9. **OpenTelemetry export** of execution traces and HTTP spans.
10. **Organizations** (shared agents within a team) on top of per-user ownership.

## Known limitations

- Tools run inside the worker process. Fine for the reviewed built-in tools; not
  acceptable for third-party code (see Skills).
- The login rate limiter is per process. Put a reverse proxy with rate limiting
  in front of internet-facing deployments.
- Each open SSE stream holds a database connection.
- Structured output is checked to be JSON, not validated against the schema.
- Knowledge search scans chunks exactly; very large collections will be slow
  until ANN indexes are added.
- Scanned PDFs without a text layer produce no text (no OCR).
- Small local models follow tool-calling instructions inconsistently.
