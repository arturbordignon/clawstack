# Architecture

This document describes how CLAWSTACK is built today and why. It is updated
with the code; if they disagree, the code wins and this file has a bug.

## Components

| Component | Location | Role |
| --- | --- | --- |
| API server | `apps/api/clawstack` | FastAPI app: auth, REST API, SSE streams, serves the built web UI |
| Worker | `apps/api/clawstack/worker` | Claims queued executions and runs the agent loop |
| Web UI | `apps/web` | React single-page app talking to `/api/v1` |
| Python SDK | `packages/python-sdk` | Typed client for the public API |
| Database | PostgreSQL 15+ with pgvector | All state: definitions, queue, traces, memory, documents and embeddings, audit log |

The worker is a module of the server package, not a separate app: it shares
the domain code and runs either inside the API process (`worker.embedded = true`,
the default for development) or as `clawstack worker` (the Docker setup). Both
modes use the same queue, so you can mix them and scale workers horizontally.

## Server layout

The server is organized by domain. Each domain owns its models, schemas,
service functions and router; there are no shared "utils" or "helpers" modules.

```
clawstack/
  config/         settings (TOML + env), secret store
  database/       SQLAlchemy base, session factory, Alembic migrations, model registry
  auth/           users, sessions, API tokens, roles, rate limiting
  audit/          append-only audit events
  providers/      provider records, encrypted credentials, one adapter per vendor API
  agents/         agent definitions, templates, limit resolution
  tools/          tool interface, registry, built-in tools
  memory/         long-term memory, its service and memory tools
  knowledge/      collections, extraction, chunking, ingestion, retrieval, evaluation, knowledge_search
  scheduling/     schedules, cron parser, webhook triggers
  mcp/            MCP server (JSON-RPC over Streamable HTTP) and the tools it offers
  chat/           conversations and messages
  executions/     execution records, trace events, approvals, SSE, usage
  runtime/        the bounded agent loop, context building, trace writer
  worker/         queue claiming, leases, cancellation, housekeeping
  observability/  structured logging and redaction
  api/            request dependencies (auth, sessions) and error mapping
  main.py         app factory; cli.py: the `clawstack` command
```

Services raise domain errors (`clawstack/errors.py`); `api/errors.py` maps them
to HTTP responses with a stable error envelope. Services take an `AsyncSession`
and commit explicitly.

## Execution model

An **agent** is a definition. An **execution** is one run of it. When a run is
queued the server stores a snapshot of the agent (instructions, model, tools,
limits, pricing) on the execution, so later edits do not change runs in flight
and every run records exactly what it used.

```
queued ──claim──▶ running ──▶ succeeded | failed | timed_out | cancelled
                    │  ▲
     approval needed│  │all approvals decided (re-queued)
                    ▼  │
              awaiting_approval
```

### The loop

`runtime/engine.py` advances a claimed execution:

1. Load the conversation and, if enabled, recall matching memories.
2. If the last assistant message has tool calls without results, handle them:
   - a tool not enabled for the agent gets an error result (`tool_denied` event);
   - a tool that needs approval creates an `Approval` row and pauses the run;
   - otherwise the tool runs with its timeout, and the result is appended.
3. Otherwise call the model (streaming), append its message, record a
   `model_call` event, and stop if it produced no tool calls.
4. Repeat until a final answer or a limit.

Step 2 is also how a paused run resumes: after approval it is queued again and
the next claim picks up the unanswered calls. Fresh and resumed runs share one
code path.

Limits, all enforced in the loop: model calls (`max_iterations`), tool calls,
total tokens, and active wall-clock time (time spent waiting for approval does
not count). The server configuration caps what an agent may request.

Transient provider errors (HTTP 429, 5xx, connection errors) are retried up to
three attempts with backoff, but only before any text has streamed, so the
user never sees duplicated output.

### Queue, leases and cancellation

Executions are the queue. A worker claims one with
`UPDATE ... WHERE id = (SELECT ... FOR UPDATE SKIP LOCKED)` and sets a lease.
While running it renews the lease every third of its length. If a worker dies,
another worker's housekeeping marks its runs `failed` with `worker_lost` once
the lease expires.

**Delivery semantics: at most once per run segment.** Runs are not retried
automatically after a crash because a tool may already have had side effects.

Cancellation sets `cancel_requested` and sends a notification on the
`clawstack_cancel` channel; the worker running that execution cancels its task
and records `cancelled`. The lease heartbeat also checks the flag, in case the
notification was missed.

### Streaming

Two kinds of live data leave a run:

- **Trace events** are rows in `execution_events` with a per-execution `seq`.
  After inserting one, the worker sends `NOTIFY exec_<id>` with the sequence
  number. The database is the source of truth.
- **Text deltas** are ephemeral. They are batched (about every 100 ms or 200
  characters) and sent only as notifications.

The SSE endpoint `LISTEN`s on the execution's channel, replays persisted events
after the client's cursor (`Last-Event-ID`), then forwards deltas and loads new
events as they are announced. It also polls every two seconds, so a missed
notification costs latency, not correctness.

Each open stream holds one PostgreSQL connection. That is fine for the expected
scale of a self-hosted instance; a shared listener would be the next step if it
becomes a bottleneck.

## Providers

`providers/base.py` defines provider-neutral messages, tool specs and stream
events. Each adapter (Ollama `/api/chat`, OpenAI `/chat/completions`, Anthropic
`/v1/messages`) translates to one vendor format, assembles streamed tool-call
fragments into complete calls, and reports token usage. Adapters use `httpx`
directly rather than vendor SDKs: three small, tested translation layers are
easier to audit than three large dependencies.

Structured output: the JSON Schema goes to Ollama as `format` and to
OpenAI-compatible servers as `response_format`. Anthropic receives it as a
system instruction. In every case the engine fails the run if the final answer
is not valid JSON; it does not validate against the schema.

The `scripted` provider is a deterministic stand-in for tests and offline demos.

## Tools

A tool declares Pydantic input and output models (their JSON Schemas are sent to
the model and published at `/api/v1/tools`), an optional per-agent configuration
model, a risk level and a timeout. The registry validates arguments, enforces
the timeout, serializes the result and truncates it at 50,000 characters.

Tools run inside the worker process. That is acceptable for the built-in tools,
which are part of the codebase and reviewed. Third-party executable extensions
will not run in-process; see the roadmap.

## MCP server

CLAWSTACK can be used from Claude and ChatGPT apps through MCP instead of the
other way round. Consumer plans do not include API access, and third parties may
not offer claude.ai login to reuse a subscription. MCP is the supported way for
those apps to use outside tools: the app runs the model on the user's plan and
calls CLAWSTACK as a connector.

`mcp/protocol.py` is a small JSON-RPC handler (about 150 lines) rather than the
official SDK, which would add a dozen dependencies to the server. It is
stateless, so any API process can answer any request, and it only offers tools.
The official SDK is a development dependency: an end-to-end test connects its
client to a running server to check interoperability.

The tools (`mcp/tools.py`) call the same services as the REST API, scoped to the
token's owner. Running an agent goes through `start_execution`, so limits,
approvals and traces apply. Approvals are deliberately not exposed: the calling
model must not be able to approve its own actions.

## Schedules

Schedules live in the `schedules` table with a precomputed `next_run_at`. On
every loop the worker claims due schedules with `SKIP LOCKED`, advances
`next_run_at` in the same transaction, commits, and only then starts the runs
through the normal `start_execution` path. Each occurrence therefore starts at
most one run, even with several workers, and a crash between claim and start
skips that occurrence instead of repeating it. Occurrences missed while no
worker ran collapse into one run; the schedule then continues from the current
time.

Cron expressions are parsed by `scheduling/cron.py` (about 100 lines) instead of
a library, which would add `python-dateutil` and `pytz`. It evaluates the
expression in the schedule's IANA time zone with `zoneinfo`; a local time that a
daylight saving change skips does not fire, and a repeated one fires once.

Webhook schedules store only the SHA-256 hash of their token, like API tokens.
The request body is appended to the schedule's message as untrusted data.

## Knowledge retrieval

```
upload / URL ──▶ documents (pending) ──worker──▶ extract ──▶ chunk ──▶ embed ──▶ chunks (ready)
                                                                        │
 knowledge_search / search API ──▶ embed query ──▶ cosine scan ┐        │
                                       full-text rank (hybrid) ┴─ RRF ──┘
```

- **Ingestion** runs in the worker, claimed from `documents` with the same
  `SKIP LOCKED` pattern as executions. Uploaded bytes are kept in
  `document_blobs`, so documents can be reprocessed when chunking or the
  embedding model changes. Extraction runs in a thread (PDF parsing is CPU-bound)
  and writes normalized text; chunk offsets index into it, and PDF chunks record
  their page.
- **Chunking** strategies: `recursive` (paragraphs, then lines, sentences and
  words), `markdown` (headings first, recording the heading path; DOCX headings
  are converted to Markdown during extraction) and `fixed`.
- **Embeddings** come from the provider abstraction (`embed`). The first embedding
  fixes the collection's dimension count; a model that returns another size fails
  the document instead of mixing vector spaces.
- **Search** is an exact cosine scan over the chunks of the requested collections.
  The `chunks.embedding` column has no fixed dimension so collections can use
  different models, which rules out a single ANN index. For the collection sizes
  a self-hosted instance holds (up to roughly a hundred thousand chunks per query)
  an exact scan is fast enough and has perfect recall. Per-dimension HNSW indexes
  are the planned step when that stops being true.
- **Hybrid mode** adds a full-text ranking over the same chunks and fuses both
  lists with Reciprocal Rank Fusion (k = 60). It helps most with exact terms such
  as names, codes and numbers.
- **Citations.** Search results carry a ref derived from the chunk id. After the
  final answer the engine extracts `[c:...]` refs and resolves them against
  `knowledge_search` results present in the conversation. Unknown refs are kept
  as `unverified` instead of being shown as sources.
- **Evaluation.** `POST /collections/{id}/evaluate` measures recall@k and MRR for
  labeled queries. `apps/api/tests/fixtures/knowledge` holds a small corpus with
  14 cases; with the deterministic test embedder hybrid search reaches recall@3
  1.0 and MRR 0.89, vector search 0.93 and 0.82, and the test fails below those
  baselines. With `nomic-embed-text` on Ollama both modes reach 1.0 on this set.

## Data model

| Table | Purpose |
| --- | --- |
| `users`, `auth_tokens` | Accounts; session and API tokens stored as SHA-256 hashes |
| `audit_events` | Security-relevant actions with actor, target and redacted details |
| `providers` | Model endpoints; API keys Fernet-encrypted or referenced as secrets |
| `agents` | Definitions; structured fields (tools, limits, memory) as JSONB validated by Pydantic |
| `conversations`, `messages` | Provider-neutral message history, ordered by `seq` |
| `executions` | Runs: status, snapshot, counters, lease, timing, cost estimate |
| `execution_events` | Ordered trace per execution |
| `approvals` | Human decisions on tool calls, unique per execution and tool call |
| `memories` | Long-term memory with a generated `tsvector` and GIN index |
| `collections`, `documents`, `document_blobs` | Knowledge collections, document metadata and text, uploaded bytes |
| `chunks` | Chunk text, offsets, location, embedding (`vector`) and a generated `tsvector` |
| `schedules` | Timing, next and last run, failure count, hashed webhook token |

Every user-owned table has an `owner_id`, and every query in the services
filters by it. Administrators manage providers and users but cannot read other
users' agents, runs or memories.

## Decisions and tradeoffs

- **PostgreSQL as queue and pub/sub.** One stateful dependency instead of
  PostgreSQL plus Redis plus a broker. `SKIP LOCKED` and `LISTEN/NOTIFY` cover
  the throughput a self-hosted agent runtime needs. Revisit if queue latency or
  connection count becomes a measured problem.
- **JSONB for agent configuration.** Tools, limits and memory settings change
  shape as features grow; Pydantic validates them at the API boundary and the
  snapshot keeps runs reproducible. Columns are used for anything queried.
- **Snapshots over foreign keys for runs.** An execution keeps working and stays
  explainable after its agent is edited.
- **Full-text search for memory.** It needs no embedding model and works offline.
  Knowledge collections use pgvector; memory may adopt it later.
- **pgvector in the same database.** Embeddings live next to the documents and
  permissions they belong to, so ownership checks and deletes stay in one
  transaction and there is no second store to back up.
- **No vendor SDKs.** See Providers.
- **One container for UI and API.** The web UI is a static bundle served by the API;
  one container serves both.
