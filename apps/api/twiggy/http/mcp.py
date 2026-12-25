"""POST /mcp: Streamable HTTP, stateless. Every request carries its own bearer token."""

from fastapi import APIRouter, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse
from mcp.server.streamable_http_manager import StreamableHTTPSessionManager
from starlette.responses import Response
from starlette.types import Message, Receive, Scope, Send

from ..domain.tokens import user_for_token
from ..errors import TwiggyError
from ..mcp_server import build_server
from .auth import Ctx, bearer

router = APIRouter()


# Assistants that run in a browser come from any address. That is safe: they need a token, and cookies count for nothing here.
CORS = {"Access-Control-Allow-Origin": "*", "Access-Control-Expose-Headers": "mcp-session-id, www-authenticate"}


def _error(status: int, code: int, message: str, headers: dict) -> JSONResponse:
    return JSONResponse({"jsonrpc": "2.0", "error": {"code": code, "message": message}, "id": None}, status, {**CORS, **headers})


class _McpResponse(Response):
    """Hands the raw request to an MCP server that belongs to this one user."""

    def __init__(self, server):
        super().__init__()
        self.server = server

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        manager = StreamableHTTPSessionManager(self.server, json_response=True, stateless=True)

        async def send_with_cors(message: Message) -> None:
            if message["type"] == "http.response.start":
                message["headers"] = [*message.get("headers", []), *((k.lower().encode(), v.encode()) for k, v in CORS.items())]
            await send(message)

        async with manager.run():
            await manager.handle_request(scope, receive, send_with_cors)


@router.post("/mcp", include_in_schema=False)
@router.post("/mcp/", include_in_schema=False)
async def mcp(request: Request, ctx: Ctx):
    challenge = {"WWW-Authenticate": 'Bearer realm="twiggy"'}
    token = bearer(request)
    if not token:
        return _error(401, -32001, "Missing bearer token. Get one from POST /api/eval/token or Settings → Connect an assistant.", challenge)
    try:
        user_id = await run_in_threadpool(user_for_token, ctx.db, token)
    except TwiggyError:
        return _error(401, -32001, "Invalid or revoked token.", challenge)
    # For a client that keeps the conversation's limits itself and sends them all with every call (docs/MCP.md).
    remembers = request.headers.get("x-twiggy-limits") != "per-call"
    return _McpResponse(build_server(ctx, user_id, remembers))


@router.options("/mcp", include_in_schema=False)
@router.options("/mcp/", include_in_schema=False)
def mcp_preflight(request: Request):
    asked = request.headers.get("access-control-request-headers", "authorization, content-type, mcp-protocol-version, mcp-session-id")
    return Response(status_code=204, headers={**CORS, "Access-Control-Allow-Methods": "POST", "Access-Control-Allow-Headers": asked, "Access-Control-Max-Age": "86400"})


@router.api_route("/mcp", methods=["GET", "DELETE"], include_in_schema=False)
@router.api_route("/mcp/", methods=["GET", "DELETE"], include_in_schema=False)
def mcp_other():
    return _error(405, -32000, "Method not allowed: this server is stateless; use POST.", {"Allow": "POST"})
