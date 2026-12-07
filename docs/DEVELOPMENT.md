# Development

## Requirements

- Python 3.12 or newer and [uv](https://docs.astral.sh/uv/)
- Node.js 22 or newer and pnpm 10 (`corepack enable`)
- Docker, for the development database (or any PostgreSQL 15+ with the
  [pgvector](https://github.com/pgvector/pgvector) extension available)

## First run

```sh
make install          # uv sync + pnpm install
make dev-db           # PostgreSQL 17 with pgvector on 127.0.0.1:5440
cat > clawstack.toml <<'TOML'
[database]
url = "postgresql+psycopg://clawstack:clawstack-dev@127.0.0.1:5440/clawstack"
TOML
make migrate
make dev-api          # http://127.0.0.1:8000, with the embedded worker
make dev-web          # http://127.0.0.1:5173, proxies /api to :8000
```

`clawstack.toml` is ignored by git. The development database password is fixed
and only listens on localhost; never reuse it elsewhere.

Open http://127.0.0.1:5173 and create the administrator. Add a *Scripted* provider
to try everything without a model, or point an Ollama provider at a local Ollama.

## Repository layout

```
apps/api/            server package (clawstack): API, runtime, worker, migrations
apps/api/tests/      unit and integration tests for the server
apps/web/            React web UI; e2e/ holds the Playwright tests
packages/python-sdk/ Python client (clawstack-sdk)
tests/integration/   SDK against a real server and worker process
deployments/docker/  Dockerfile, Compose config, dev database
docs/                documentation and the committed OpenAPI schema
scripts/             helper scripts
```

## Checks

`make check` runs what CI runs. Individual targets:

| Target | What it runs |
| --- | --- |
| `make lint` | ruff format check, ruff, ESLint, Prettier |
| `make typecheck` | mypy (strict) and `tsc -b` |
| `make test-api` | server unit and integration tests (needs `make dev-db`) |
| `make test-sdk` | SDK unit tests |
| `make test-e2e` | SDK against `clawstack serve` and `clawstack worker` subprocesses |
| `make web-check` | Vitest and the production build |
| `pnpm --filter @clawstack/web test:e2e` | Playwright browser tests (starts its own servers) |

Integration tests use the database in `CLAWSTACK_TEST_DATABASE_URL` (default:
`clawstack_test` on the development server). They drop and recreate it at the
start of a session. Warnings are errors in every pytest run.

Browser tests need Chromium once: `pnpm --filter @clawstack/web exec playwright
install chromium`. Set `CLAWSTACK_SCREENSHOTS=1` to refresh `docs/images/`.

## Database migrations

Models live with their domain (`agents/models.py` and so on) and are collected in
`database/registry.py`. After changing a model:

```sh
uv run alembic -c apps/api/alembic.ini revision --autogenerate -m "describe the change"
```

Review the generated file: autogenerate misses some changes (renames, server
defaults, data migrations). Check both `upgrade` and `downgrade`:

```sh
uv run alembic -c apps/api/alembic.ini upgrade head
uv run alembic -c apps/api/alembic.ini downgrade -1
uv run alembic -c apps/api/alembic.ini upgrade head
```

## API changes

The web UI's API types are generated from the server's OpenAPI schema. After
changing request or response models:

```sh
make openapi   # writes docs/openapi.json and apps/web/src/lib/api/schema.d.ts
```

CI fails if either file is stale.

## Adding a tool

1. Create a module under `apps/api/clawstack/tools/builtin/` with Pydantic input,
   output and (if the tool needs per-agent settings) config models, and a
   `Tool` subclass that sets `name`, `description`, `risk` and `timeout_seconds`.
2. Raise `ToolError` for expected failures; the message goes back to the model.
   Let unexpected exceptions propagate; they fail the run and are logged.
3. Register it in `tools/registry.py:default_registry`.
4. Add unit tests, including the failure and permission cases.

Tools receive a `ToolContext` scoped to one execution and owner. They must not
read data belonging to other users, and anything they fetch from outside is
untrusted input.

## Adding a provider

Subclass `ChatProvider` in `apps/api/clawstack/providers/`, translate the
neutral `ChatRequest` to the vendor API, emit `TextDelta`, `ToolCallReady`,
`Usage` and `Finish` events, and map HTTP errors with `error_from_response`.
Add the kind to `ProviderKind` (with a migration, since the column has a check
constraint), the factory and the UI. Test it with `httpx.MockTransport` against
recorded responses, including errors and tool calls.
