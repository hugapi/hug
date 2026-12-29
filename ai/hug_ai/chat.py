"""An explicit Chat Completions SSE endpoint. No ambient credentials."""

import json

import httpx

from .session import Failure


class Chat:
    def __init__(self, url: str, *, hosted=False, token=None, transport=None):
        endpoint = httpx.URL(url)
        if (
            endpoint.userinfo
            or endpoint.query
            or endpoint.fragment
            or not endpoint.host
        ):
            raise ValueError("Use a plain endpoint URL")
        if hosted is True:
            if endpoint.scheme != "https":
                raise ValueError("Hosted requests require HTTPS")
        elif endpoint.host not in ("127.0.0.1", "::1") or endpoint.scheme != "http":
            raise ValueError("Choose numeric loopback HTTP or opt into hosted HTTPS")
        self.url, self.token, self.transport = endpoint, token, transport

    async def __call__(self, model, prompt, max_tokens):
        headers = {"Accept": "text/event-stream", "Accept-Encoding": "identity"}
        if self.token:
            headers["Authorization"] = f"Bearer {self.token}"
        body = {
            "model": model,
            "messages": [{"role": "user", "content": prompt}],
            "stream": True,
            "max_tokens": max_tokens,
        }
        async with (
            httpx.AsyncClient(
                transport=self.transport,
                trust_env=False,
                follow_redirects=False,
                timeout=None,
            ) as client,
            client.stream("POST", self.url, json=body, headers=headers) as response,
        ):
            if response.status_code != 200:
                raise Failure(f"Chat endpoint returned HTTP {response.status_code}")
            if (
                response.headers.get("content-type", "").split(";")[0].strip()
                != "text/event-stream"
            ):
                raise Failure("Expected an event stream")
            if response.headers.get("content-encoding", "identity") != "identity":
                raise Failure("Expected an uncompressed event stream")
            buffer = b""
            total = 0
            async for chunk in response.aiter_bytes():
                total += len(chunk)
                if total > 2**20:
                    raise Failure("Chat stream exceeded 1 MiB")
                buffer += chunk
                while b"\n" in buffer:
                    line, buffer = buffer.split(b"\n", 1)
                    if not line.strip() or line.startswith(b":"):
                        continue
                    if not line.startswith(b"data:"):
                        raise Failure("Unsupported event stream")
                    data = line[5:].strip()
                    if data == b"[DONE]":
                        return
                    choice = json.loads(data)["choices"][0]
                    if choice.get("finish_reason") not in (None, "stop"):
                        raise Failure("Model response incomplete")
                    delta = choice["delta"]
                    if "tool_calls" in delta or "function_call" in delta:
                        raise Failure("Expected text, received tool call")
                    if delta.get("content") is not None:
                        yield delta["content"]
            raise Failure("Chat stream ended before [DONE]")
