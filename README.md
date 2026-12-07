# CLAWSTACK

CLAWSTACK is a self-hosted runtime for AI agents. You define agents (instructions,
model, tools, memory and limits), run them from a web UI, the REST API or the
Python SDK, approve sensitive tool calls, and inspect every model and tool call
afterwards.

It runs on your own hardware with local models through Ollama, or with any
OpenAI-compatible endpoint or the Anthropic API. You can also keep using your
Claude or ChatGPT plan: connect Claude Desktop, claude.ai, Claude Code or Codex
to CLAWSTACK over MCP and they can use your agents, documents and memory.

![Execution trace with a model call, an approval wait and a tool call](docs/images/execution-trace.png)

> **Status: early development (0.1.0).** The runtime, tools, memory, approvals,
> knowledge retrieval, schedules, SDK and web UI described below work and are
> tested. Multi-agent teams and installable skills are not built yet; see the
> [roadmap](docs/ROADMAP.md). Expect breaking changes before 1.0.

## What it does

- **Agents** with instructions, personality, goals, a model, enabled tools,
  per-tool approval, memory settings, structured output and resource limits.
  Templates, duplication and archiving included.
- **Bounded execution.** Every run has a maximum number of model calls, tool
  calls, tokens and active seconds. Limits are enforced by the server, with
  server-wide ceilings an agent cannot exceed.
- **Human approval.** Tools marked as needing approval pause the run until the
  owner approves or rejects the call. Rejections are reported to the model.
- **Tools** with typed input and output schemas: calculator, current time, file
  read/write/list inside a per-agent workspace, HTTP fetch with a domain
  allowlist and SSRF protection, and memory search/save. Permissions are checked
  in code, never delegated to the prompt.
- **Long-term memory** per user, optionally scoped to one agent, with provenance,
  expiry and full-text search. Agents can recall it automatically.
- **Knowledge retrieval (RAG).** Upload PDF, DOCX, Markdown, HTML, text, CSV and
  JSON files or add web pages to a collection. They are chunked (three
  strategies), embedded with a model you choose and stored in PostgreSQL with
  pgvector. Agents search with the `knowledge_search` tool; citations in answers
  are checked against the passages actually retrieved, and anything else is
  flagged as unverified. A built-in evaluation reports recall@k and MRR.
- **Schedules and webhooks.** Run an agent once at a set time, every N minutes,
  on a cron expression in any time zone, or when an external system posts to a
  secret webhook URL. Scheduled runs keep all limits, approvals and traces.
- **Traces.** Each run records an ordered trace of model calls, tool calls,
  retries, approvals and errors, with token counts and durations. The web UI shows
  it as a timeline; the API streams it live over Server-Sent Events.
- **Providers:** Ollama, OpenAI-compatible servers (OpenAI, vLLM, LM Studio,
  llama.cpp, OpenRouter), and Anthropic. API keys are encrypted at rest.
- **Multi-user** with administrator and member roles. Agents, conversations,
  runs and memories are private to their owner.

## Quick start with Docker

Requirements: Docker with Compose, and `openssl` for generating secrets.

```sh
git clone https://github.com/arturbordignon/clawstack.git
cd clawstack
./scripts/init-docker-secrets.sh
docker compose --profile ollama up -d
```

This starts PostgreSQL (with pgvector), the API with the web UI, a worker, and
Ollama. A one-off container pulls the chat model `qwen2.5:1.5b` (about 1 GB) and
the embedding model `nomic-embed-text` (about 270 MB). Choose others with
`CLAWSTACK_OLLAMA_MODEL` and `CLAWSTACK_OLLAMA_EMBED_MODEL`.
Leave out `--profile ollama` if you will use a remote provider.

Open http://127.0.0.1:8000, create the administrator account, then:

1. **Settings, Model providers:** the `ollama` provider is preconfigured. Press
   *Check connection* once the model has downloaded.
2. **Agents, New agent:** pick *Personal assistant*, provider `ollama` and the
   model you pulled.
3. **Chat:** ask it something that needs the calculator or the clock.
4. **Knowledge:** create a collection with provider `ollama` and model
   `nomic-embed-text`, upload documents, then give an agent the
   `knowledge_search` tool and pick the collection.

Small local models call tools less reliably than large hosted ones. In our
tests a 0.5B model often answered without searching; use a 7B or larger model,
or a hosted one, for agents that depend on retrieval. For a fully
deterministic check that needs no model at all, add a provider of type
*Scripted (test model)*: it echoes messages and runs tools when you type
`/tool calculator {"expression": "6*7"}`. It exists for tests and demos and is
not a language model.

## Use it from your Claude or ChatGPT app

CLAWSTACK is an MCP server at `/mcp`. Connect it to the app you already pay for,
and that app's model can run your CLAWSTACK agents, search your knowledge
collections (with citable refs) and read and write your memory. Usage counts
against your own plan; CLAWSTACK never handles your Claude or ChatGPT login.

In the web UI open *Settings, AI apps*, create a token, and copy the setup for
your client. For Claude Code it is one command:

```sh
claude mcp add --transport http clawstack https://clawstack.example.com/mcp \
  --header "Authorization: Bearer cs_..."
```

Claude Desktop and claude.ai add it as a custom connector (sign-in method "API
key", sent as `Authorization: Bearer`); they connect from Anthropic's servers, so
the instance must be reachable over public HTTPS. Codex reads it from
`~/.codex/config.toml` with `bearer_token_env_var`. Details: [docs/API.md](docs/API.md#mcp-server).

![Connecting an AI app](docs/images/connect-ai-apps.png)

## Use it from Python

```sh
pip install ./packages/python-sdk   # not yet published to PyPI
```

```python
from clawstack_sdk import Client

with Client("http://127.0.0.1:8000", token="cs_...") as client:
    provider = client.providers.list()[0]
    agent = client.agents.create(
        name="Calculator helper",
        provider_id=provider.id,
        model="qwen2.5:1.5b",
        instructions="Use the calculator for arithmetic.",
        tools=[{"name": "calculator"}],
        limits={"max_iterations": 5, "max_total_tokens": 20000},
    )
    run = client.agents.run(agent.id, "What is 17 * 23?")
    for event in client.executions.stream(run.id):
        if event.type == "delta":
            print(event.data["text"], end="", flush=True)
    print(client.executions.get(run.id).status)
```

Create a token under *Settings, API tokens*. The REST API is documented in
[docs/API.md](docs/API.md) and served interactively at `/api/docs`.

## Screenshots

| Chat with an approval request | Agent configuration |
| --- | --- |
| ![Chat](docs/images/chat-approval.png) | ![Agent editor](docs/images/agent-editor.png) |
| **Knowledge collection** | **Executions** |
| ![Knowledge](docs/images/knowledge-documents.png) | ![Executions](docs/images/executions.png) |

## How it fits together

```
 browser / SDK ──HTTP+SSE──▶ API (FastAPI) ──▶ PostgreSQL ◀── worker(s)
                                  │          queue, traces,      │
                                  │          LISTEN/NOTIFY       ├──▶ model providers
                                  └── serves the web UI          └──▶ tools (sandboxed to workspace/allowlist)
```

The API queues runs in PostgreSQL. Workers claim them with `SKIP LOCKED`, run the
bounded agent loop, and write the trace. Live text streams to clients through
PostgreSQL notifications. No Redis or message broker is needed. Details are in
[docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

## Documentation

| Document | Contents |
| --- | --- |
| [docs/CONFIGURATION.md](docs/CONFIGURATION.md) | Config file, environment overrides, secrets |
| [docs/API.md](docs/API.md) | REST API, streaming, errors, versioning |
| [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) | Components, execution model, data model, decisions |
| [docs/DEVELOPMENT.md](docs/DEVELOPMENT.md) | Running from source, tests, migrations |
| [docs/PRODUCT_SPEC.md](docs/PRODUCT_SPEC.md) | Scope, users and behavior of each feature |
| [docs/ROADMAP.md](docs/ROADMAP.md) | What is built and what comes next |
| [SECURITY.md](SECURITY.md) | Threat model and how to report vulnerabilities |
| [CONTRIBUTING.md](CONTRIBUTING.md) | How to propose and submit changes |

## License

[Apache License 2.0](LICENSE).
