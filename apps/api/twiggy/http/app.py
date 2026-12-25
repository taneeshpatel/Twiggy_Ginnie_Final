import asyncio
import logging
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.exc import DataError, OperationalError
from starlette.exceptions import HTTPException
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from ..agent.graph import Genie
from ..agent.models import model_chain
from ..agent.saver import DatabaseSaver
from ..check import summary
from ..config import API_VERSION, Config, load_config
from ..domain.context import Context, build_context
from ..errors import TwiggyError
from . import account, admin, chat, commerce, google, groups, mcp, partner, personal, rider
from ..domain.kitchen import close_for_the_night
from .auth import Ctx, RateLimit

log = logging.getLogger("twiggy")
MAX_BODY = 256 * 1024


class EdgeMiddleware:
    """Security headers, and a cap on request size. Plain ASGI, so streams pass through untouched."""

    HEADERS = [
        (b"x-content-type-options", b"nosniff"),
        (b"x-frame-options", b"DENY"),
        (b"referrer-policy", b"no-referrer"),
        (b"strict-transport-security", b"max-age=31536000; includeSubDomains"),
    ]

    def __init__(self, app: ASGIApp):
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        length = dict(scope["headers"]).get(b"content-length", b"0")
        # A recording is larger than anything else, and its own endpoint limits it.
        if not length.isdigit() or int(length) > MAX_BODY and scope["path"] != "/api/voice":
            response = JSONResponse({"error": "VALIDATION", "message": "Request too large."}, 413)
            return await response(scope, receive, send)

        async def send_with_headers(message: Message) -> None:
            if message["type"] == "http.response.start":
                message["headers"] = [*message.get("headers", []), *self.HEADERS]
            await send(message)

        await self.app(scope, receive, send_with_headers)


async def _simulate(ctx: Context) -> None:
    """Takes the order steps that are due, once a second, while there are any. Closes restaurants at their closing time."""
    while True:
        await asyncio.sleep(1)
        try:
            if ctx.fulfilment.moving:
                await run_in_threadpool(ctx.fulfilment.tick)
            await run_in_threadpool(close_for_the_night, ctx)
        except Exception:
            log.exception("simulator tick failed")


def create_app(config: Config | None = None, ctx: Context | None = None) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI):
        app.state.ctx = ctx or await run_in_threadpool(build_context, config or load_config())
        app.state.models = model_chain(app.state.ctx.config)
        app.state.genie = Genie(DatabaseSaver(app.state.ctx.db))
        for line in summary(app.state.ctx.config):
            log.info(line)
        simulator = asyncio.create_task(_simulate(app.state.ctx))
        yield
        simulator.cancel()
        if ctx is None:
            app.state.ctx.db.close()

    # The list of every endpoint helps while developing. Online it would only help someone looking for a way in.
    hidden = {"docs_url": None, "redoc_url": None, "openapi_url": None} if (config or (ctx.config if ctx else load_config())).production else {}
    app = FastAPI(
        title="Twiggy", version="1.0.0", description="Commerce API, MCP server (POST /mcp) and Genie agent.", lifespan=lifespan,
        max_body_size=MAX_BODY, **hidden,
    )
    app.add_middleware(EdgeMiddleware)

    @app.api_route("/healthz", methods=["GET", "HEAD"], tags=["health"])  # uptime monitors ask with HEAD
    def healthz():
        return {"ok": True, "api": API_VERSION}

    @app.get("/readyz", tags=["health"], dependencies=[Depends(RateLimit(30))])
    def readyz(ctx: Ctx):
        with ctx.db.read() as s:
            s.execute(text("SELECT 1"))
        return {"ok": True, "restaurants": len(ctx.catalog.restaurants), "dishes": len(ctx.catalog.dishes)}

    for module in (account, google, commerce, personal, groups, partner, rider, admin, chat, mcp):
        app.include_router(module.router)

    @app.exception_handler(TwiggyError)
    def on_twiggy_error(_request: Request, e: TwiggyError):
        return JSONResponse(e.body(), e.status)

    @app.exception_handler(RequestValidationError)
    def on_invalid(_request: Request, e: RequestValidationError):
        issues = [{"path": ".".join(str(p) for p in i["loc"][1:]), "message": i["msg"]} for i in e.errors()]
        return JSONResponse({"error": "VALIDATION", "message": "Invalid request.", "issues": issues}, 400)

    @app.exception_handler(HTTPException)
    def on_http_error(_request: Request, e: HTTPException):
        if e.status_code == 404:
            return JSONResponse({"error": "NOT_FOUND", "message": "No such endpoint."}, 404)
        return JSONResponse({"error": "HTTP_ERROR", "message": str(e.detail)}, e.status_code, headers=e.headers)

    @app.exception_handler(DataError)
    def on_bad_data(_request: Request, e: DataError):
        """Text the database can't store, such as a zero byte."""
        log.warning("database refused a value: %s", e.orig)
        return JSONResponse({"error": "VALIDATION", "message": "Invalid request."}, 400)

    @app.exception_handler(OperationalError)
    def on_database_down(_request: Request, e: OperationalError):
        log.error("database: %s", e.orig)
        return JSONResponse({"error": "UNAVAILABLE", "message": "Twiggy can’t reach its database right now. Please try again in a moment."}, 503)

    @app.exception_handler(Exception)
    def on_crash(_request: Request, _e: Exception):
        return JSONResponse({"error": "INTERNAL", "message": "Something went wrong."}, 500)

    return app
