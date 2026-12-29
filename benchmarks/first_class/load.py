"""Closed-loop HTTP/1.1 greeting measurements, independent of startup timing."""

import asyncio
from time import perf_counter_ns

from adapters import fixture
from cases import check

LEVELS = (1, 16, 64)
MODES = ("native", "reference", "fast")


async def greeting(reader, writer, request):
    writer.write(request)
    await writer.drain()
    head = await reader.readuntil(b"\r\n\r\n")
    status, *fields = head.rstrip().split(b"\r\n")
    check(status.startswith((b"HTTP/1.1 200 ", b"HTTP/1.1 503 ")), head)
    headers = {k.lower(): v.strip() for k, v in (s.split(b":", 1) for s in fields)}
    length = int(headers[b"content-length"])
    check(0 <= length <= 4096, head)
    data = await reader.readexactly(length)
    if status.startswith(b"HTTP/1.1 503 "):
        return "503"
    check(headers[b"content-type"].split(b";")[0] == b"application/json", head)
    check(data == b'"Hello, Sun!"', data)
    return "200"


async def batch(port, connections, seconds):
    request = (
        f"GET /hello?name=Sun HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\n\r\n"
    ).encode()
    streams = []
    try:
        async with asyncio.timeout(seconds + 15):
            for _ in range(connections):
                streams.append(await asyncio.open_connection("127.0.0.1", port))
                check(await greeting(*streams[-1], request) == "200", "prime failed")

            async def worker(reader, writer):
                samples = {"200": [], "503": []}
                while (tick := perf_counter_ns()) < deadline:
                    status = await greeting(reader, writer, request)
                    samples[status].append((perf_counter_ns() - tick) / 1e6)
                check(any(samples.values()), "no timed responses")
                return samples

            start = perf_counter_ns()
            deadline = start + seconds * 10**9
            latencies = await asyncio.gather(*(worker(*s) for s in streams))
            elapsed = perf_counter_ns() - start
    finally:
        for _, writer in streams:
            writer.close()
    successes = sum(len(s["200"]) for s in latencies)
    return {
        "elapsed_ns": elapsed,
        "latency_ms": latencies,
        "requests_per_second": successes * 1e9 / elapsed,
    }


def measure_load(mode, venv, connections, seconds):
    stack = "reference" if mode == "fast" else mode
    with fixture(stack, "hello", venv) as app, app.serve(fast=mode == "fast") as api:
        return asyncio.run(batch(api.connection.port, connections, seconds))
