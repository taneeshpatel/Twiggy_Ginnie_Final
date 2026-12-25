"""The AI models Genie can use, and one streamed call to one of them.

Gemini and Groq both speak OpenAI's chat-completions format, so one client
serves them both.
"""

import asyncio
import json
import re
import time
from collections.abc import AsyncIterator, Mapping
from dataclasses import dataclass, field
from typing import Literal

import openai
from openai import AsyncOpenAI

from ..config import Config, split_list

Provider = Literal["Gemini", "Groq"]

# The setting that names each provider's models.
MODELS_SETTING = {"Gemini": "GENIE_MODEL", "Groq": "GROQ_MODELS"}

# The most one reply may take, thinking included. An order takes about 100, so this only stops a model that rambles.
MAX_REPLY_TOKENS = {"Gemini": 2048, "Groq": 1024}

# Gemini 3 signs its tool calls and wants the signature back. Google documents this value for calls another model made.
FOREIGN_SIGNATURE = {"google": {"thought_signature": "skip_thought_signature_validator"}}


# When a provider doesn't say how long to wait: its limits per minute, and how often to look again after its limit per day.
REST_MINUTE_S, REST_DAY_S = 60, 3600
# How long a model that stayed silent is tried after the others, so that not every message waits for it again.
SLOW_S = 300
# When one model of a provider is overloaded or silent, its others usually are too. All of them go behind the next provider for this long.
OVERLOADED_S = 120


@dataclass
class Model:
    """One model, and whether it is resting because its limit was reached. Shared by all chats, so only the first one finds out."""

    id: str
    provider: Provider
    client: AsyncOpenAI
    rest_until: float = 0  # on the clock of time.monotonic()
    rest_reason: str = ""
    # Requests this model takes in a minute, once it has said so, and how many it would take right now.
    per_minute: int | None = None
    room: float = 0
    room_at: float = 0
    slow_until: float = 0

    def rest_left(self) -> float:
        return max(0.0, self.rest_until - time.monotonic())

    def is_slow(self) -> bool:
        return self.slow_until > time.monotonic()

    def rest(self, e: Exception) -> None:
        wait = retry_after(e)
        if is_day_limit(e) and self.provider == "Gemini":
            wait = REST_DAY_S  # Google suggests a few seconds here too, but the day's limit only ends at midnight in California
        elif wait is None:
            wait = REST_DAY_S if is_day_limit(e) else REST_MINUTE_S
        self.rest_until, self.rest_reason = time.monotonic() + wait + 0.2, describe_error(e, self)  # providers round down

        if found := re.search(r"per minute \(rpm\): limit (\d+)", _detail(e)):
            self.per_minute, self.room, self.room_at = int(found[1]), 0, time.monotonic()

    def pace(self, reply: "Reply") -> None:
        """Rests after an answer until the next request of this size fits, instead of sending one that is refused."""
        now, wait = time.monotonic(), 0.0
        if self.per_minute:
            self.room = min(self.per_minute, self.room + (now - self.room_at) * self.per_minute / 60) - 1
            self.room_at = now
            wait = (1 - self.room) * 60 / self.per_minute
        try:
            limit, left = (float(reply.headers[f"x-ratelimit-{name}-tokens"]) for name in ("limit", "remaining"))
            wait = max(wait, (reply.input_tokens * 1.3 - left) * 60 / limit)  # Groq counts a request as somewhat more than its input
        except (KeyError, ValueError, ZeroDivisionError):
            pass  # Google doesn't send these
        if wait > 0:
            self.rest_until, self.rest_reason = now + min(wait, REST_MINUTE_S) + 0.2, f"{self.provider} quota or rate limit reached"

    def used_up_for_today(self) -> bool:
        return "today" in self.rest_reason


@dataclass
class ToolCall:
    id: str
    name: str = ""
    arguments: str = ""
    extra_content: dict | None = None

    def args(self) -> dict | None:
        """None when the model wrote something that isn't a JSON object."""
        try:
            value = json.loads(self.arguments or "{}")
        except ValueError:
            return None
        return value if isinstance(value, dict) else None


@dataclass
class Reply:
    """What one model call has produced so far. Filled in while it streams."""

    provider: str
    text: str = ""
    calls: list[ToolCall] = field(default_factory=list)
    input_tokens: int = 0
    output_tokens: int = 0
    headers: Mapping[str, str] = field(default_factory=dict)
    cached_tokens: int = 0  # part of the input; Groq doesn't count these towards its limits

    def message(self, provider: str) -> dict:
        """This reply as chat history for `provider`, which may not be the one that wrote it."""
        calls = []
        for i, c in enumerate(self.calls):
            call = {"id": c.id, "type": "function", "function": {"name": c.name, "arguments": c.arguments if c.args() is not None else "{}"}}
            if provider == "Gemini" and self.provider == "Gemini" and c.extra_content:
                call["extra_content"] = c.extra_content
            elif provider == "Gemini" and self.provider != "Gemini" and i == 0:
                call["extra_content"] = FOREIGN_SIGNATURE
            calls.append(call)
        return {"role": "assistant", "content": self.text or None, "tool_calls": calls}


def model_chain(config: Config) -> list[Model]:
    """The models in the order they are tried. Empty means no key is set, so the built-in rules answer."""
    providers: dict[str, tuple[Provider, str, str, str]] = {
        "gemini": ("Gemini", config.google_generative_ai_api_key, config.gemini_base_url, f"{config.genie_model},{config.genie_backup_models}"),
        "groq": ("Groq", config.groq_api_key, config.groq_base_url, config.groq_models),
    }
    chain = []
    for name in split_list(config.genie_providers):
        provider, key, url, models = providers[name]
        if key:
            # No silent retries: moving to the next model is faster than waiting for a busy one.
            client = AsyncOpenAI(api_key=key, base_url=url, max_retries=0)
            chain += [Model(id, provider, client) for id in split_list(models)]
    return chain


KEY_SETTING = {"Gemini": "GOOGLE_GENERATIVE_AI_API_KEY", "Groq": "GROQ_API_KEY"}


def chain_line(config: Config) -> str:
    """Which models answer, in which order, and why a provider isn't among them. For the start of the server and of the evals."""
    models = " → ".join(f"{m.id} ({m.provider})" for m in model_chain(config)) or "none, simple rules answer"
    wanted = split_list(config.genie_providers)
    keys = {"Gemini": config.google_generative_ai_api_key, "Groq": config.groq_api_key}
    out = [
        f"{p} is left out: " + (f"{KEY_SETTING[p]} is empty in apps/api/.env" if not key else "GENIE_PROVIDERS doesn’t name it")
        for p, key in keys.items() if not key or p.lower() not in wanted
    ]
    return ". ".join([models, *out])


async def stream_reply(model: Model, reply: Reply, messages: list, tools: list[dict], thinking: str, idle_s: float) -> AsyncIterator[str]:
    """Yields text as it arrives and collects the rest in `reply`. Raises TimeoutError when nothing arrives for `idle_s`."""
    settings: dict = {"max_completion_tokens": MAX_REPLY_TOKENS[model.provider]}
    # Gemma has its own words for this, and Google doesn't document it for Gemma here.
    if "gpt-oss" in model.id or (model.provider == "Gemini" and "gemma" not in model.id):
        settings["reasoning_effort"] = thinking
    if model.provider == "Groq":
        settings["temperature"] = 0.2  # Google advises leaving Gemini 3 at its default
    answer = await asyncio.wait_for(
        model.client.chat.completions.with_raw_response.create(
            model=model.id, messages=messages, tools=tools, stream=True, stream_options={"include_usage": True}, **settings,
        ),
        idle_s,
    )
    reply.headers, stream = answer.headers, answer.parse()
    open_calls: dict[int, ToolCall] = {}
    try:
        while True:
            try:
                chunk = await asyncio.wait_for(anext(stream), idle_s)
            except StopAsyncIteration:
                return
            if chunk.usage:
                reply.input_tokens, reply.output_tokens = chunk.usage.prompt_tokens or 0, chunk.usage.completion_tokens or 0
                reply.cached_tokens = getattr(chunk.usage.prompt_tokens_details, "cached_tokens", 0) or 0
            if not chunk.choices:
                continue
            delta = chunk.choices[0].delta
            for part in delta.tool_calls or []:
                call = open_calls.get(part.index)
                # Gemini can send several whole calls under one index, so a new id also starts a new call.
                if call is None or (part.id and part.id != call.id):
                    call = open_calls[part.index] = ToolCall(id=part.id or f"call_{len(reply.calls)}")
                    reply.calls.append(call)
                if part.function:
                    call.name += part.function.name or ""
                    call.arguments += part.function.arguments or ""
                if extra := getattr(part, "extra_content", None):
                    call.extra_content = extra
            if delta.content:
                reply.text += delta.content
                yield delta.content
    finally:
        await stream.close()


# ---------- failures ----------


class EmptyReply(Exception):
    """The model finished without saying or doing anything."""


def status_of(e: Exception) -> int | None:
    return getattr(e, "status_code", None)


def _detail(e: Exception) -> str:
    """The provider's own words. Google sends errors as a list, which the client library leaves out of the message."""
    response = getattr(e, "response", None)
    return f"{e} {getattr(e, 'body', '')} {response.text if response is not None else ''}".lower()


def is_garbled_call(e: Exception) -> bool:
    """Groq reports a tool call it couldn't read as an error. The same request usually works the second time."""
    return isinstance(e, openai.APIError) and bool(re.search(r"tool_use_failed|tool call|call a function", _detail(e)))


def refused_call(e: Exception) -> ToolCall | None:
    """The call Groq refused, which it sends along. Our own code checks every call, and it is less strict about how a value is written."""
    body = getattr(e, "body", None)
    text = body.get("failed_generation") if isinstance(body, dict) else None
    if not isinstance(text, str) or "{" not in text:
        return None
    try:
        call, _ = json.JSONDecoder().raw_decode(text[text.index("{"):])
    except ValueError:
        return None
    name, args = call.get("name"), call.get("arguments")
    if not isinstance(name, str) or not isinstance(args, dict | str):
        return None
    return ToolCall(id="call_0", name=name, arguments=args if isinstance(args, str) else json.dumps(args))


def retry_after(e: Exception) -> float | None:
    """How long a rate-limited provider asks us to wait."""
    if status_of(e) != 429:
        return None
    try:
        return float(e.response.headers.get("retry-after", ""))
    except ValueError:
        # Google puts it in the text.
        found = re.search(r"(?:retrydelay\W+|retry in )(\d+(?:\.\d+)?)\s?s", _detail(e))
        return float(found[1]) if found else None


def is_silence(e: Exception) -> bool:
    return isinstance(e, (TimeoutError, openai.APITimeoutError))


def is_overloaded(e: Exception) -> bool:
    return (status_of(e) or 0) >= 500


def is_rate_limit(e: Exception) -> bool:
    return status_of(e) in (413, 429)


def is_day_limit(e: Exception) -> bool:
    return is_rate_limit(e) and bool(re.search(r"per[ -]?day|\((tpd|rpd)\)", _detail(e)))


def is_shut_out(e: Exception) -> bool:
    """The request never got to the model: a rate limit, a refused key, a wrong model name or no connection."""
    no_connection = isinstance(e, openai.APIConnectionError) and not isinstance(e, openai.APITimeoutError)
    return is_rate_limit(e) or status_of(e) in (401, 403, 404) or no_connection


def describe_error(e: Exception, model: Model) -> str:
    """A short reason that is safe to show. Never includes the key or the provider's own message."""
    status, text, provider = status_of(e), _detail(e), model.provider
    if status in (401, 403) or (status == 400 and re.search(r"api.?key", text)):
        return f"the {provider} API key was rejected"
    if status == 404:
        return f"model “{model.id}” isn’t available; set {MODELS_SETTING[provider]}"
    if is_rate_limit(e):
        if is_day_limit(e):
            return f"{provider}’s limit for today is reached"
        return f"{provider} quota or rate limit reached"
    if is_garbled_call(e):
        return "the model wrote a request Genie couldn’t read"
    if status == 503 or re.search(r"high demand|overloaded|over capacity", text):
        return f"{provider} is overloaded right now"
    if status and status >= 500:
        return f"{provider} is having problems"
    if is_silence(e):
        return f"{provider} took too long to answer"
    if isinstance(e, openai.APIConnectionError):
        return f"couldn’t reach {provider}"
    if isinstance(e, EmptyReply):
        return f"{provider} returned an empty reply"
    return "the model returned an error"
