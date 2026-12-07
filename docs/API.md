# REST API

Base path: `/api/v1`. The OpenAPI schema is generated from the server code and
committed as [`openapi.json`](openapi.json); a running server also serves it at
`/api/openapi.json` with interactive docs at `/api/docs`.

## Versioning

The version is in the path. Within `v1`, changes are additive: new endpoints,
new optional request fields, new response fields. Clients must ignore response
fields they do not know (the Python SDK does). Removing or renaming a field, or
changing its meaning, requires `v2` and is recorded in `CHANGELOG.md`. Until
1.0.0, breaking changes may still happen in minor releases and are called out
in the changelog.

## Authentication

| Client | Credential |
| --- | --- |
| Scripts, SDK, other services | `Authorization: Bearer cs_...` with a personal API token |
| Web UI | `clawstack_session` cookie (HttpOnly, SameSite=Strict) from `/auth/login` |

Cookie-authenticated requests that change state must also send the header
`X-Clawstack-Client` (any value). Browsers only attach custom headers to
cross-origin requests after a CORS preflight, which blocks cross-site request
forgery. Bearer-token requests do not need it.

Roles: `admin` manages providers and users; `member` uses providers and owns
agents. Resources are visible only to their owner; another user's resource
returns 404, not 403, so existence is not revealed.

## Errors

Every error uses one envelope:

```json
{"error": {"code": "invalid_request", "message": "Unknown tool 'shell'", "details": {}}}
```

| Status | `code` | Meaning |
| --- | --- | --- |
| 401 | `unauthenticated` | Missing, invalid, expired or revoked credentials |
| 403 | `permission_denied` | Authenticated but not allowed (role, missing CSRF header) |
| 404 | `not_found` | Does not exist or is not yours |
| 409 | `conflict` | State conflict: duplicate name, run already active, approval already decided |
| 422 | `validation_error` | Request body or query failed validation; `details` lists fields |
| 422 | `invalid_request` | Valid shape, invalid meaning (unknown tool, limit above ceiling) |
| 429 | `limit_exceeded` | Too many login attempts, active runs, schedules or webhook calls |
| 503 | `service_unavailable` | A dependency is unavailable (for example an undecryptable key) |

## Endpoints

### Auth and users

| Method and path | Description |
| --- | --- |
| `GET /auth/setup` | `{needs_setup, registration_open}`; no auth |
| `POST /auth/setup` | Create the first administrator; only while no user exists |
| `POST /auth/register` | Create a member account when `auth.allow_registration` is on |
| `POST /auth/login` | Start a session (sets the cookie, returns the user) |
| `POST /auth/logout` | End the current session |
| `GET /auth/me` | The current user |
| `POST /auth/password` | Change password; signs out other sessions |
| `GET, POST /auth/tokens` | List or create API tokens; the token value is returned only once |
| `DELETE /auth/tokens/{id}` | Revoke a token |
| `GET, POST /users`, `PATCH /users/{id}` | Admin: list, create, change role or deactivate |

### Providers

| Method and path | Description |
| --- | --- |
| `GET /providers` | All providers (any user); API keys are never returned, only `has_api_key` |
| `POST /providers` | Admin: add (`kind`: `ollama`, `openai_compatible`, `anthropic`, `scripted`) |
| `PATCH /providers/{id}` | Admin: change URL, key (empty string removes it), enabled, pricing |
| `DELETE /providers/{id}` | Admin: remove (not for providers from the config file) |
| `POST /providers/{id}/check` | Admin: contact the provider and record the result |
| `GET /providers/{id}/models` | Models the provider reports |

Pricing is optional, per model, in USD per million tokens:
`{"pricing": {"gpt-4.1": {"input_per_million": "2", "output_per_million": "8"}}}`.
Cost estimates are computed only for runs whose model has a price.

### Agents and tools

| Method and path | Description |
| --- | --- |
| `GET /agents?include_archived=false` | Your agents |
| `POST /agents` | Create; see the body below |
| `GET, PATCH, DELETE /agents/{id}` | Read, update (partial), delete with history |
| `POST /agents/{id}/duplicate` | Copy an agent |
| `GET /agent-templates`, `POST /agents/from-template` | Built-in templates |
| `GET /tools` | Tool catalog with input, output and config schemas |

```json
{
  "name": "Researcher",
  "provider_id": "…",
  "model": "qwen2.5:1.5b",
  "instructions": "Answer from the allowed sites and cite URLs.",
  "goals": ["Be accurate"],
  "model_params": {"temperature": 0.2, "max_output_tokens": 1024},
  "tools": [
    {"name": "http_fetch", "config": {"allowed_domains": ["*.python.org"]}},
    {"name": "file_write", "require_approval": true}
  ],
  "memory": {"auto_recall": true, "recall_limit": 5},
  "limits": {"max_iterations": 8, "timeout_seconds": 120, "max_tool_calls": 20,
             "max_total_tokens": 50000},
  "response_schema": null
}
```

Archive with `PATCH {"status": "archived"}` to keep history; `DELETE` removes the
agent with its conversations, runs and agent-specific memories.

### Runs

| Method and path | Description |
| --- | --- |
| `POST /agents/{id}/runs` | Queue a run: `{"input": "...", "conversation_id": null}`. Returns 202 with the execution |
| `GET /conversations?agent_id=`, `POST /conversations` | List or create conversations |
| `GET, DELETE /conversations/{id}` | Read or delete a conversation |
| `GET /conversations/{id}/messages` | Message history, including tool calls and results |
| `POST /conversations/{id}/messages` | Add a user message and queue a run (202) |
| `GET /executions?agent_id=&status=&limit=&offset=` | Your runs, newest first |
| `GET /executions/{id}` | One run, including the agent snapshot it used |
| `GET /executions/{id}/events?after_seq=0` | The trace |
| `GET /executions/{id}/stream` | Live trace and text over SSE (below) |
| `POST /executions/{id}/cancel` | Cancel a queued, running or paused run |
| `GET /approvals?status=pending&execution_id=` | Your approval requests |
| `POST /approvals/{id}` | Decide: `{"approve": true, "note": "optional"}` |
| `GET /usage?days=30` | Runs, tokens and cost estimates by day, agent and model |

A conversation runs one execution at a time; starting another returns 409.

Execution statuses: `queued`, `running`, `awaiting_approval`, `succeeded`,
`failed`, `cancelled`, `timed_out`. Failure codes in `error_code` include
`max_iterations`, `max_tool_calls`, `budget_exceeded`, `timeout`,
`provider_error`, `provider_unavailable`, `empty_response`, `invalid_structured_output`,
`worker_lost`, `interrupted` and `internal_error`.

### Knowledge

| Method and path | Description |
| --- | --- |
| `GET, POST /collections` | List or create collections: `{"name", "embedding_provider_id", "embedding_model", "chunking", "retrieval_mode"}` |
| `GET, PATCH, DELETE /collections/{id}` | Read, update or delete. Changing the embedding model or chunking reprocesses every document |
| `GET /collections/{id}/documents` | Documents with `status` (`pending`, `processing`, `ready`, `failed`) and `error` |
| `POST /collections/{id}/documents?filename=` | Upload a file as the raw request body (202). The filename extension selects the format |
| `POST /collections/{id}/documents/from-url` | Fetch a public page or file: `{"url": "https://..."}` (202) |
| `GET, DELETE /documents/{id}` | Read or delete a document |
| `POST /documents/{id}/reprocess` | Extract, chunk and embed again |
| `GET /documents/{id}/chunks` | Chunks with character offsets and `location` (`page`, `heading`) |
| `POST /collections/{id}/search` | `{"query", "limit": 5, "mode": "hybrid"\|"vector"}`; hits carry a citation `ref` |
| `POST /collections/{id}/evaluate` | `{"cases": [{"query", "expected": ["text"]}], "limit"}`; returns `recall_at_k`, `mrr` and per-case ranks |

Uploads are capped at `knowledge.max_upload_bytes` (20 MB by default). Supported
formats: `.txt`, `.md`, `.html`, `.csv`, `.json`, `.pdf`, `.docx`.

```sh
curl -X POST "$URL/api/v1/collections/$ID/documents?filename=handbook.pdf" \
  -H "Authorization: Bearer $TOKEN" -H "Content-Type: application/pdf" \
  --data-binary @handbook.pdf
```

`chunking`: `{"strategy": "recursive" | "markdown" | "fixed", "chunk_size": 1000,
"chunk_overlap": 150}`, sizes in characters. Search scores are cosine
similarities in vector mode and Reciprocal Rank Fusion scores in hybrid mode;
compare them only within one result list.

#### Citations

An agent with `knowledge_search` cites passages as `[c:0123abcd45]`. When the run
succeeds, `GET /executions/{id}` includes:

```json
{"citations": {"sources": [{"ref": "c:0123abcd45", "document": "Leave policy",
  "document_id": "...", "chunk_id": "...", "location": {"heading": "..."}, "text": "..."}],
  "unverified": [], "retrieved": 5}}
```

`sources` are refs that `knowledge_search` returned in the conversation;
`unverified` are refs in the answer that it did not return. The trace has a
`citations` event with the same content.

### Schedules

| Method and path | Description |
| --- | --- |
| `GET, POST /schedules` | List or create; see the body below |
| `GET, PATCH, DELETE /schedules/{id}` | Read, update (pause with `{"enabled": false}`), delete |
| `POST /schedules/{id}/run` | Start a run now (202); `trigger.type` is `manual` |
| `POST /schedules/{id}/webhook-token` | Replace a webhook schedule's secret URL |
| `GET /executions?schedule_id=` | Runs a schedule started |
| `POST /hooks/{token}` | Start a webhook schedule's run. No other authentication; the token is the secret. Returns `{"execution_id"}` (202) |

```json
{"agent_id": "...", "name": "Weekday digest", "input": "Summarize yesterday's tickets.",
 "kind": "cron", "cron": "0 9 * * mon-fri", "timezone": "Europe/Berlin",
 "conversation_mode": "new"}
```

| `kind` | Needs | Behavior |
| --- | --- | --- |
| `once` | `run_at` (future) | Runs once, then disables itself |
| `interval` | `interval_seconds` (at least `scheduling.min_interval_seconds`) | First run at `run_at` or one interval from now |
| `cron` | `cron`, optional `timezone` | Five-field cron evaluated in the time zone |
| `webhook` | nothing | Runs on `POST /hooks/{token}`; `webhook_path` is returned once on creation |

`conversation_mode` is `new` (a fresh conversation per run) or `continue` (one
shared conversation). A webhook request body (up to 64 KB) is appended to the
schedule's `input`, introduced as untrusted data. If a run cannot start (archived
agent, conversation busy, too many active runs) the schedule records
`last_error`; after `scheduling.disable_after_failures` consecutive failures it
disables itself. Each run's `trigger` field says what started it.

### Memories

| Method and path | Description |
| --- | --- |
| `GET /memories?q=&agent_id=&kind=&limit=` | Search (full text) or list your memories |
| `POST /memories` | `{"content", "kind": "fact|preference|episode|note", "agent_id", "expires_at"}` |
| `PATCH, DELETE /memories/{id}` | Edit or delete |

With `agent_id`, results include memories shared with all your agents plus that
agent's own.

## MCP server

`POST /mcp` implements the [Model Context Protocol](https://modelcontextprotocol.io)
over Streamable HTTP, so MCP clients (Claude Desktop, claude.ai custom
connectors, Claude Code, Codex and others) can use CLAWSTACK. The client's own
model decides when to call the tools and runs on the user's own plan.

- **Authentication:** a CLAWSTACK API token in `Authorization: Bearer cs_...`.
  Missing or invalid tokens get 401 with `WWW-Authenticate: Bearer`.
- **Transport:** stateless. Each POST carries one JSON-RPC message and receives
  one JSON response; notifications get 202. `GET /mcp` returns 405 because the
  server never pushes messages. Requests with an `Origin` header from another
  site are refused (DNS rebinding protection).
- **Protocol:** the `initialize` handshake, revisions `2024-11-05` through
  `2025-11-25`. Clients that first probe `server/discover` receive -32601 and
  fall back to the handshake. Only the `tools` capability is offered.

| Tool | What it does |
| --- | --- |
| `list_agents` | The user's active agents |
| `run_agent` | Runs an agent by name or id (optionally continuing a conversation) and waits up to `wait_seconds` (default 60) for its answer. The run uses the agent's own provider, tools, limits and approvals, and is recorded with `trigger.type = "mcp"` |
| `get_run` | Status and answer of a run |
| `list_collections` | The user's knowledge collections |
| `search_knowledge` | Searches all or named collections; results carry citation refs |
| `search_memory`, `save_memory` | Read and add long-term memory (saved with `source.type = "mcp"`) |

There is no tool to decide approvals: a run that needs approval reports
`awaiting_approval`, and the user decides in the web UI. Every tool is scoped to
the token's owner.

Setup examples (replace the URL and token):

```sh
# Claude Code
claude mcp add --transport http clawstack https://clawstack.example.com/mcp \
  --header "Authorization: Bearer cs_..."
```

```toml
# Codex: ~/.codex/config.toml, with CLAWSTACK_TOKEN set in the environment
[mcp_servers.clawstack]
url = "https://clawstack.example.com/mcp"
bearer_token_env_var = "CLAWSTACK_TOKEN"
```

Claude Desktop and claude.ai: add a custom connector with the URL, choose the
"API key" sign-in method and send it as "Authorization: Bearer". These connect
from Anthropic's servers and need a public HTTPS address on port 443.

## Streaming

`GET /executions/{id}/stream` returns `text/event-stream`:

```
id: 3
event: model_call
data: {"seq": 3, "type": "model_call", "payload": {...}, "created_at": "..."}

event: delta
data: {"iteration": 2, "text": "The answer is"}

event: end
data: {}
```

- Trace events carry their `seq` as the SSE `id`. Reconnect with
  `Last-Event-ID` (or `?after_seq=`) to resume without gaps.
- `delta` events are streamed model text. They are not stored or replayed; the
  final text is in the `model_call` event and the conversation messages.
- The stream ends with `end` when the run finishes or pauses for approval.

Trace event types: `execution_queued`, `execution_started`, `memory_recall`,
`model_call`, `model_retry`, `tool_call`, `tool_result`, `tool_denied`,
`approval_requested`, `approval_decided`, `execution_paused`, `citations`,
`execution_finished`. Tool arguments and results in events are previews (up to
2,000 characters) with sensitive keys redacted; the full tool output is in the
conversation messages.

## Health

`GET /healthz` reports the process is up. `GET /readyz` also checks the
database and returns 503 when it is unreachable. Neither requires auth.
