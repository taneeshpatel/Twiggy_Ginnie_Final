"""Calls Twiggy's MCP tools on behalf of the agent.

The agent has no shortcut into the backend: it uses the same MCP server and the
same tools as any outside assistant, as the signed-in user.
"""

import json
import time
from collections.abc import AsyncIterator, Callable

from mcp import Client

from ..errors import TwiggyError
from ..util import format_inr
from .state import Event

TOOL_TIMEOUT_S = 10


async def call_tool(mcp: Client, name: str, args: dict | None = None) -> dict:
    """Returns the tool's structured result, or raises the typed error it reported."""
    result = await mcp.call_tool(name, args or {}, read_timeout_seconds=TOOL_TIMEOUT_S)
    if result.is_error:
        text = result.content[0].text if result.content else ""
        try:
            body = json.loads(text)
        except ValueError:
            body = {}
        raise TwiggyError(body.get("error", "VALIDATION"), body.get("message", text or "The tool call failed."), body.get("hint"))
    return result.structured_content or {}


async def order_progress(mcp: Client, order_id: str) -> dict:
    """What the restaurant and the rider are doing. A detail that fails to load must not spoil the answer."""
    try:
        return await call_tool(mcp, "order_progress", {"order_id": order_id})
    except Exception:
        return {}


class ToolRunner:
    """Runs tools and streams a start and an end event for each, which the chat shows as steps."""

    def __init__(self, mcp: Client):
        self.mcp = mcp
        self.count = 0
        self.total_ms = 0

    async def run(self, name: str, args: dict, sink: dict, summary: Callable[[dict], str] | None = None) -> AsyncIterator[Event]:
        """Puts `result` or `error` in `sink`."""
        self.count += 1
        call_id = f"t{self.count}"
        args = {k: v for k, v in args.items() if v is not None}
        yield {"type": "tool-start", "id": call_id, "name": name, "args": args}
        start = time.perf_counter()

        def end(**fields) -> Event:
            ms = round((time.perf_counter() - start) * 1000)
            self.total_ms += ms
            return {"type": "tool-end", "id": call_id, "ms": ms, **fields}

        try:
            result = await call_tool(self.mcp, name, args)
        except TwiggyError as e:
            sink["error"] = e
            yield end(ok=False, summary=e.message, rule=e.code, result=e.body())
        except Exception as e:  # a timeout or a broken connection
            sink["error"] = TwiggyError("INTERNAL", "That didn’t go through.")
            yield end(ok=False, summary="Unexpected error", result={"error": type(e).__name__})
        else:
            sink["result"] = result
            yield end(ok=True, summary=(summary or summarise)(result), result=result)


def summarise(d: dict) -> str:
    """One short line for the step list."""
    if "results" in d:
        return f"{len(d['results'])} restaurants · {sum(len(r['matching_dishes']) for r in d['results'])} dishes"
    if "preview" in d:
        return f"{format_inr(d['preview']['cart']['total_inr'])} · expires in 5 min"
    if "cart" in d:
        return f"cart {format_inr(d['cart']['total_inr'])} · v{d['cart']['cart_version']}" if d["cart"]["items"] else "empty"
    if "order" in d:
        return f"{d['order']['order_id']} · {d['order']['status']}"
    if "orders" in d:
        return f"{len(d['orders'])} orders"
    if "usuals" in d:
        return f"{len(d['usuals'])} past favourites"
    if "dishes" in d:
        return f"{len(d['dishes'])} dishes, {sum(x['allowed_for_you'] for x in d['dishes'])} fit your profile"
    return "ok"
