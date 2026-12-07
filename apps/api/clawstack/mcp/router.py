"""``/mcp``: the Streamable HTTP endpoint for MCP clients.

Authenticate with a CLAWSTACK API token: ``Authorization: Bearer cs_...``.
"""

import json
from urllib.parse import urlsplit

from fastapi import APIRouter, Request, Response
from fastapi.responses import JSONResponse

from clawstack.api.deps import DbSession, State, bearer_token
from clawstack.auth import service as auth_service
from clawstack.errors import AuthenticationError
from clawstack.mcp.protocol import PARSE_ERROR, McpServer, error_response
from clawstack.mcp.tools import McpContext, default_tools

router = APIRouter(tags=["mcp"])
server = McpServer(default_tools())


def _origin_allowed(request: Request, allowed: list[str]) -> bool:
    """Reject browser requests from other sites (DNS rebinding protection)."""
    origin = request.headers.get("origin")
    if not origin:
        return True
    host = request.headers.get("host", "")
    return urlsplit(origin).netloc == host or origin in allowed


@router.post("/mcp", include_in_schema=False)
async def mcp_endpoint(request: Request, state: State, session: DbSession) -> Response:
    if not _origin_allowed(request, state.settings.server.cors_origins):
        return JSONResponse({"error": "origin not allowed"}, status_code=403)
    token = bearer_token(request)
    unauthorized = JSONResponse(
        error_response(None, -32001, "Send a CLAWSTACK API token as Authorization: Bearer"),
        status_code=401,
        headers={"WWW-Authenticate": 'Bearer realm="clawstack"'},
    )
    if not token:
        return unauthorized
    try:
        user, _ = await auth_service.authenticate(session, token)
    except AuthenticationError:
        return unauthorized
    await session.close()
    try:
        message = json.loads(await request.body())
    except ValueError:
        return JSONResponse(error_response(None, PARSE_ERROR, "Invalid JSON"), status_code=400)
    reply = await server.handle(message, McpContext(state=state, user=user))
    if reply is None:
        return Response(status_code=202)
    return JSONResponse(reply)


@router.get("/mcp", include_in_schema=False)
@router.delete("/mcp", include_in_schema=False)
async def mcp_no_stream() -> Response:
    """This server never pushes messages, so there is no event stream to open."""
    return Response(status_code=405, headers={"Allow": "POST"})
