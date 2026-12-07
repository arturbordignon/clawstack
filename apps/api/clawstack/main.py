import asyncio
import logging
import time
import uuid
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import APIRouter, FastAPI, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from sqlalchemy import text

from clawstack import __version__
from clawstack.agents.router import router as agents_router
from clawstack.api.deps import CSRF_HEADER
from clawstack.api.errors import register_error_handlers
from clawstack.auth.router import router as auth_router
from clawstack.config.settings import Settings
from clawstack.errors import NotFoundError
from clawstack.executions.router import router as executions_router
from clawstack.knowledge.router import router as knowledge_router
from clawstack.mcp.router import router as mcp_router
from clawstack.memory.router import router as memory_router
from clawstack.providers import service as provider_service
from clawstack.providers.router import router as providers_router
from clawstack.scheduling.router import router as scheduling_router
from clawstack.state import AppState, build_state
from clawstack.tools.router import router as tools_router
from clawstack.worker.worker import Worker

logger = logging.getLogger("clawstack.http")

API_PREFIX = "/api/v1"


def api_router() -> APIRouter:
    router = APIRouter(prefix=API_PREFIX)
    for sub in (
        auth_router,
        providers_router,
        agents_router,
        tools_router,
        memory_router,
        executions_router,
        knowledge_router,
        scheduling_router,
    ):
        router.include_router(sub)
    return router


def create_app(settings: Settings, state: AppState | None = None) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        app_state = state or build_state(settings)
        app.state.clawstack = app_state
        async with app_state.sessions() as session:
            await provider_service.sync_from_config(session, settings.providers)
        stop = asyncio.Event()
        worker_task = None
        if settings.worker.embedded:
            worker_task = asyncio.create_task(Worker(app_state).run(stop))
        try:
            yield
        finally:
            stop.set()
            if worker_task is not None:
                await worker_task
            if state is None:
                await app_state.aclose()

    app = FastAPI(
        title="CLAWSTACK API",
        version=__version__,
        lifespan=lifespan,
        docs_url="/api/docs",
        redoc_url=None,
        openapi_url="/api/openapi.json",
    )
    register_error_handlers(app)
    if settings.server.cors_origins:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=settings.server.cors_origins,
            allow_credentials=True,
            allow_methods=["*"],
            allow_headers=["authorization", "content-type", CSRF_HEADER, "last-event-id"],
        )
    app.middleware("http")(_request_log)
    app.include_router(api_router())
    app.include_router(mcp_router)

    @app.get("/healthz", include_in_schema=False)
    async def healthz() -> dict[str, str]:
        return {"status": "ok", "version": __version__}

    @app.get("/readyz", include_in_schema=False)
    async def readyz(request: Request) -> JSONResponse:
        app_state: AppState = request.app.state.clawstack
        try:
            async with app_state.sessions() as session:
                await session.execute(text("SELECT 1"))
        except Exception as exc:  # noqa: BLE001 (report any database failure as not ready)
            logger.warning("Readiness check failed: %s", exc)
            return JSONResponse({"status": "unavailable"}, status_code=503)
        return JSONResponse({"status": "ready"})

    if settings.server.web_dist_path is not None:
        _mount_web(app, settings.server.web_dist_path)
    return app


async def _request_log(
    request: Request, call_next: Callable[[Request], Awaitable[Response]]
) -> Response:
    request_id = request.headers.get("x-request-id") or uuid.uuid4().hex
    started = time.perf_counter()
    response = await call_next(request)
    response.headers["x-request-id"] = request_id
    if request.url.path not in ("/healthz", "/readyz"):
        logger.info(
            "%s %s %s",
            request.method,
            request.url.path,
            response.status_code,
            extra={
                "request_id": request_id,
                "duration_ms": round((time.perf_counter() - started) * 1000, 1),
                "user_id": str(getattr(request.state, "user_id", "") or ""),
            },
        )
    return response


def _mount_web(app: FastAPI, dist: Path) -> None:
    """Serve the built web UI, falling back to index.html for client-side routes."""
    root = dist.resolve()
    index = root / "index.html"
    if not index.is_file():
        raise RuntimeError(f"server.web_dist_path has no index.html: {root}")

    @app.get("/{path:path}", include_in_schema=False)
    async def web(path: str) -> FileResponse:
        if path.startswith("api/"):
            raise NotFoundError("No such API endpoint")
        candidate = (root / path).resolve()
        if path and candidate.is_relative_to(root) and candidate.is_file():
            return FileResponse(candidate)
        return FileResponse(index)
