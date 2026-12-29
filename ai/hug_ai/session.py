"""One application-owned budget and audit trail per task."""

import asyncio
import json
import math
from collections.abc import AsyncGenerator
from contextlib import aclosing
from typing import Protocol

from pydantic import TypeAdapter


class Failure(Exception):
    """Safe to show without including provider data."""


class Limit(Failure):
    pass


def check_json(text: str):
    """Reject ambiguous keys and non-JSON numeric values before typed decoding."""

    def unique(pairs):
        if len(dict(pairs)) != len(pairs):
            raise ValueError
        return dict(pairs)

    def finite(number):
        if not math.isfinite(float(number)):
            raise ValueError
        return float(number)

    json.loads(
        text, object_pairs_hook=unique, parse_constant=finite, parse_float=finite
    )


class Provider(Protocol):
    def __call__(
        self, model: str, prompt: str, max_tokens: int
    ) -> AsyncGenerator[str, None]: ...


class Script:
    """One response per request, with explicit stream boundaries."""

    def __init__(self, *responses: list[str]):
        self.responses = iter(responses)

    async def __call__(self, model, prompt, max_tokens):
        response = next(self.responses, None)
        if response is None:
            raise Failure("No simulated response left")
        for part in response:
            yield part


class Session:
    def __init__(
        self,
        provider: Provider,
        model: str,
        *,
        call_ceiling: int,
        budget: int = 0,
        calls: int = 2,
        steps: int = 4,
        timeout: float = 15,
        max_tokens: int = 512,
        max_bytes: int = 32768,
    ):
        """Amounts are integer microdollars. Reserve the entire ceiling before sending."""
        for n in (call_ceiling, budget, calls, steps, max_tokens, max_bytes):
            if type(n) is not int or n < 0:
                raise ValueError("Limits must be nonnegative integers")
        if (
            not model.strip()
            or not math.isfinite(timeout)
            or timeout <= 0
            or not max_tokens
            or not max_bytes
        ):
            raise ValueError("Choose a model and positive timeout and sizes")
        self.provider, self.model = provider, model
        self.ceiling, self.remaining = call_ceiling, budget
        self.calls, self.steps = calls, steps
        self.timeout, self.max_tokens, self.max_bytes = timeout, max_tokens, max_bytes
        self.history: list[str] = []

    def step(self, kind):
        if not self.steps:
            self.history.append("step denied")
            raise Limit("Step limit reached")
        self.steps -= 1
        self.history.append(kind)

    async def stream(self, prompt: str):
        if len(prompt.encode()) > self.max_bytes:
            raise Limit("Shorten the prompt")
        if not self.calls or self.remaining < self.ceiling:
            self.history.append("call denied")
            raise Limit("Call or spending limit reached")
        self.step("request")
        self.calls -= 1
        self.remaining -= self.ceiling
        finished = object()
        size = 0
        deadline = asyncio.get_running_loop().time() + self.timeout
        try:
            async with aclosing(
                self.provider(self.model, prompt, self.max_tokens)
            ) as parts:
                while True:
                    if asyncio.get_running_loop().time() >= deadline:
                        raise TimeoutError
                    async with asyncio.timeout_at(deadline):
                        part = await anext(parts, finished)
                    if part is finished:
                        break
                    if not isinstance(part, str):
                        raise Failure("Expected text fragments")
                    size += len(part.encode())
                    if size > self.max_bytes:
                        raise Limit("Response too large")
                    yield part
            if not size:
                raise Failure("Provider returned no text")
        except (asyncio.CancelledError, GeneratorExit):
            self.history.append("cancelled")
            raise
        except TimeoutError:
            self.history.append("timeout")
            raise Failure("Provider deadline exceeded") from None
        except Failure:
            self.history.append("failed")
            raise
        except Exception:  # noqa: BLE001 - redact untrusted exception details
            self.history.append("failed")
            raise Failure(
                "Provider failed. Check endpoint, credentials and model"
            ) from None
        self.history.append("received")

    async def text(self, prompt: str) -> str:
        return "".join([part async for part in self.stream(prompt)])

    async def ask[T](self, prompt: str, result: type[T]) -> T:
        adapter = TypeAdapter(result)
        schema = json.dumps(adapter.json_schema(), separators=(",", ":"))
        reply = await self.text(f"{prompt}\nReturn only JSON matching {schema}")
        try:
            check_json(reply)
            return adapter.validate_json(reply, strict=True, extra="forbid")
        except (ValueError, RecursionError):
            self.history.append("invalid result")
            raise Failure("Response did not match the requested type") from None
