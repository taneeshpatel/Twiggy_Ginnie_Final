"""A stand-in for Gemini and Groq: a real HTTP server that streams OpenAI-style chunks from a script."""

import json
import re
from collections.abc import Callable
from dataclasses import dataclass, field

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, StreamingResponse


@dataclass
class Call:
    name: str
    args: dict | str = field(default_factory=dict)
    signature: str | None = None  # Gemini 3 attaches one to the first call of a step


@dataclass
class Fail:
    status: int
    message: str = "boom"
    headers: dict = field(default_factory=dict)
    body: object = None


@dataclass
class Hang:
    """Accepts the request and then never says anything."""


Step = str | Call | list[Call] | Fail | Hang
# Gets the messages so far and how many times this model was called before.
Script = Callable[[list[dict], int], Step]


class FakeModels:
    def __init__(self):
        self.scripts: dict[str, Script] = {}
        self.requests: dict[str, list[dict]] = {}
        self.app = FastAPI()
        self.app.post("/chat/completions")(self._answer)

    def on(self, model: str, script: Script | Step) -> None:
        self.scripts[model] = script if callable(script) else lambda _messages, _n: script
        self.requests[model] = []

    async def _answer(self, request: Request):
        body = await request.json()
        seen = self.requests[body["model"]]
        step = self.scripts[body["model"]](body["messages"], len(seen))
        seen.append(body)
        if isinstance(step, Fail):
            return JSONResponse(step.body or {"error": {"message": step.message, "code": step.status}}, step.status, step.headers)
        return StreamingResponse(self._stream(step, len(seen)), media_type="text/event-stream")

    async def _stream(self, step: Step, n: int):
        def chunk(delta: dict, finish: str | None = None, **more) -> str:
            data = {"id": "x", "object": "chat.completion.chunk", "created": 0, "model": "m", "choices": [{"index": 0, "delta": delta, "finish_reason": finish}]}
            return f"data: {json.dumps({**data, **more})}\n\n"

        if isinstance(step, Hang):
            import asyncio

            await asyncio.sleep(30)
        if isinstance(step, str):
            for word in re.findall(r"\S+\s*", step):
                yield chunk({"role": "assistant", "content": word})
        else:
            for i, call in enumerate(step if isinstance(step, list) else [step]):
                args = call.args if isinstance(call.args, str) else json.dumps(call.args)
                part = {"index": i, "id": f"call_{n}_{i}", "type": "function", "function": {"name": call.name, "arguments": args[:5]}}
                if call.signature:
                    part["extra_content"] = {"google": {"thought_signature": call.signature}}
                yield chunk({"tool_calls": [part]})
                yield chunk({"tool_calls": [{"index": i, "function": {"arguments": args[5:]}}]})
        yield chunk({}, "stop", usage={"prompt_tokens": 100, "completion_tokens": 20, "total_tokens": 120})
        yield "data: [DONE]\n\n"


def last_result(messages: list[dict]) -> dict:
    """What the most recent tool call returned to the model."""
    return json.loads(next(m["content"] for m in reversed(messages) if m["role"] == "tool"))


def orders(query: str, quantity: int = 1, **more) -> Script:
    """A plausible model: it orders in one call, and reads the answer only when nothing was added."""

    def script(messages: list[dict], _n: int) -> Step:
        if messages[-1]["role"] != "tool":
            return Call("order_food", {"items": [{"query": query, "quantity": quantity}], **more})
        return "Nothing fits. Something else?"

    return script
