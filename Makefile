.PHONY: help install dev-db dev-db-down migrate dev-api dev-web format lint typecheck \
	test test-api test-sdk test-e2e web-check check openapi docker-build

DEV_DB := docker compose -f deployments/docker/dev-postgres.yaml

help:
	@grep -E '^[a-z-]+:.*?## ' $(MAKEFILE_LIST) | awk -F':.*?## ' '{printf "  %-14s %s\n", $$1, $$2}'

install: ## Install Python and web dependencies
	uv sync
	pnpm install

dev-db: ## Start PostgreSQL for development on 127.0.0.1:5440
	$(DEV_DB) up -d --wait

dev-db-down: ## Stop the development database (data is kept)
	$(DEV_DB) down

migrate: ## Apply database migrations
	uv run clawstack migrate

dev-api: ## Run the API with the embedded worker
	uv run clawstack serve

dev-web: ## Run the web UI dev server (proxies /api to :8000)
	pnpm --filter @clawstack/web dev

format: ## Format all code
	uv run ruff format .
	uv run ruff check --fix .
	pnpm --filter @clawstack/web format

lint: ## Lint Python and TypeScript
	uv run ruff format --check .
	uv run ruff check .
	pnpm --filter @clawstack/web lint

typecheck: ## Type-check Python and TypeScript
	uv run mypy apps/api packages/python-sdk/src packages/python-sdk/tests tests scripts
	pnpm --filter @clawstack/web typecheck

test-api: ## Server unit and integration tests (needs make dev-db)
	uv run pytest apps/api/tests

test-sdk: ## SDK unit tests
	uv run pytest packages/python-sdk

test-e2e: ## SDK against a real server process (needs make dev-db)
	uv run pytest tests

web-check: ## Web UI unit tests and production build
	pnpm --filter @clawstack/web test
	pnpm --filter @clawstack/web build

test: test-api test-sdk test-e2e ## All Python tests

check: lint typecheck test web-check ## Everything CI runs

openapi: ## Regenerate the OpenAPI schema and web API types
	uv run clawstack openapi > docs/openapi.json
	pnpm --filter @clawstack/web gen:api

docker-build: ## Build the container image
	docker build -f deployments/docker/Dockerfile -t clawstack:dev .
