# Product specification

## Purpose

CLAWSTACK lets a person or a small team run AI agents on infrastructure they
control: define what an agent may do, run it, stay in the loop for sensitive
actions, and see afterwards exactly what happened.

## Users

- **Developers** building agent features, who want an API and SDK, a reliable
  runtime with limits, and traces for debugging.
- **Operators** self-hosting for a team, who configure providers and accounts
  and need predictable cost and access control.
- **Individuals** running local models through Ollama who want agents with tools
  and memory without paid APIs.

## Principles

1. **Bounded.** No run continues indefinitely. Every limit has a server ceiling.
2. **Enforced in code.** Tool permissions, approvals, ownership and limits are
   checked by the server. Instructions to the model are never the security
   boundary.
3. **Observable.** Every model call, tool call, approval and failure is recorded
   with timing and tokens. Private model reasoning is not exposed; the trace shows
   observable events and the text the model returned.
4. **Honest numbers.** Costs are labeled estimates and are only shown when an
   administrator entered a price. Providers that report no token usage count as
   zero, and the usage page says so.
5. **Local first.** Everything works with local models and without internet
   access, apart from tools that fetch from the internet.

## Behavior

### Accounts

- The first visitor of a new instance creates the administrator. After that,
  only administrators create accounts, unless registration is enabled.
- Administrators manage providers and users. Members create and run agents.
- Agents, conversations, runs, approvals and memories belong to one user and are
  invisible to everyone else, including administrators.

### Agents

- An agent has a name, avatar, description, instructions, personality, goals,
  provider and model, model parameters, enabled tools (each optionally requiring
  approval and with its own configuration), memory settings, limits and an
  optional response schema.
- Templates: personal assistant (calculator, clock, memory), web researcher
  (HTTP fetch with an example allowlist), workspace editor (file tools, writes
  need approval).
- Agents can be duplicated, archived (kept with history, cannot run) or deleted
  (removes history).

### Runs

- A run answers one user message in a conversation. One run per conversation at
  a time.
- The run uses a snapshot of the agent taken when it was queued.
- A run ends as `succeeded`, `failed` (with a reason code), `timed_out` or
  `cancelled`. It may pause as `awaiting_approval`.
- Users can cancel a run at any time before it ends.

### Approvals

- When the model calls a tool that requires approval, the run pauses and the
  owner sees the tool name and exact arguments.
- Approving runs the tool with those arguments. Rejecting returns "The user
  rejected this tool call" plus the optional note to the model, which continues.
- Time spent waiting does not count against the run's time limit.

### Memory

- Memories are facts, preferences, episodes or notes. They are visible to all of
  the owner's agents, or to one agent.
- Agents save memories with the `memory_save` tool. The memory records which run
  created it. Users can add, edit, search and delete memories.
- With automatic recall, matching memories are added to the context before each
  run and the recall is recorded in the trace.

### Knowledge

- A collection belongs to one user and is embedded with one provider and model
  (Ollama or OpenAI-compatible; Anthropic offers no embeddings API).
- Documents are added by upload (PDF, DOCX, Markdown, HTML, text, CSV, JSON, up to
  20 MB by default) or from a public URL, and processed in the background. A
  document that cannot be read fails with a reason; duplicates are rejected.
- Users can browse a document's chunks, search a collection, run an evaluation
  with their own labeled questions, and change chunking or the model (which
  reprocesses everything).
- Agents search only the collections configured on their `knowledge_search` tool,
  and only collections their owner has.
- Answers cite passages. The run shows which citations match retrieved passages
  and flags the rest; it never presents an unretrieved ref as a source.

### Schedules

- A schedule runs one of the user's agents with a fixed message: once, every N
  minutes, on a cron expression in a chosen time zone, or when its webhook URL
  receives a POST.
- Scheduled runs are ordinary runs with the agent's limits, approvals and traces,
  labeled with what started them.
- A schedule that cannot start its run records why; after repeated failures it
  pauses itself. Users can pause, resume, run now and delete schedules.

### Connected AI apps

- Users can connect Claude Desktop, claude.ai, Claude Code, Codex or another MCP
  client to CLAWSTACK with an API token. The app keeps running on the user's own
  plan and can run their agents, search their knowledge and use their memory.
- CLAWSTACK never asks for or stores Claude or ChatGPT logins.

### Providers

- Kinds: Ollama, OpenAI-compatible, Anthropic, and a scripted test provider that
  is clearly labeled as not being a model.
- CLAWSTACK never asks for account passwords or uses browser sessions; providers
  are reached through their APIs only. Consumer chat subscriptions do not include
  API access.

## Out of scope for 0.1

Multi-agent workflows, installable skills, outgoing webhooks and organizations.
See the roadmap.
