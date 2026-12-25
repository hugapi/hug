"""Calibrate the HTML read client against an independent loopback process."""

import asyncio
import json
import re
import runpy
import sys
from contextlib import asynccontextmanager
from pathlib import Path

ORACLE = runpy.run_path(str(Path(__file__).with_name("html_oracle.py")))
ORIGIN = re.compile(r"http://127\.0\.0\.1:[0-9]+/")


async def capture(session, origin, authorization, paths):
    """Keep only verified synthetic pages, with inert, same-length form tokens."""
    if not ORIGIN.fullmatch(origin):
        raise ValueError("Capture requires a loopback origin")
    fixtures = []
    for path, expected in paths:
        if not re.fullmatch(r"/(?:\?cursor\.recent_posts=[1-9][0-9]{0,18})?", path):
            raise ValueError("Expected a local board path")
        for fragment in (False, True):
            headers = {"Authorization": authorization}
            if fragment:
                headers["X-Hug-Table"] = "recent_posts"
            async with session.get(
                origin[:-1] + path, headers=headers, allow_redirects=False
            ) as response:
                body = await response.read()
                outcome = ORACLE["verify"](
                    response.status,
                    response.content_type,
                    body,
                    expected,
                    fragment=fragment,
                    path=path,
                )
                if outcome != "ok":
                    raise RuntimeError(f"Replay capture failed ({outcome})")
                if not fragment:
                    token = ORACLE["form_fields"](body)["_hug_csrf"].encode()
                    if body.count(token) != 1:
                        raise RuntimeError("Expected one literal form token")
                    body = body.replace(token, b"0" * len(token))
                fixtures.append(
                    (
                        path,
                        fragment,
                        body.decode("utf-8"),
                        "Set-Cookie" in response.headers,
                        response.headers.get("Content-Security-Policy"),
                    )
                )
    return fixtures


async def _serve():
    from aiohttp import web

    pages = {}
    for path, fragment, body, cookie, policy in json.loads(sys.stdin.buffer.readline()):
        headers = {
            "Content-Type": "text/html; charset=utf-8",
            "Cache-Control": "no-store",
        }
        if cookie:
            headers["Set-Cookie"] = (
                "hug_session_replay=" + "0" * 64 + "; HttpOnly; Path=/; SameSite=strict"
            )
        if policy:
            headers["Content-Security-Policy"] = policy
        pages[path, fragment] = body.encode(), headers

    async def get(request):
        selection = request.headers.getall("X-Hug-Table", [])
        if request.host != host or selection not in ([], ["recent_posts"]):
            raise web.HTTPBadRequest()
        item = pages.get((request.raw_path, bool(selection)))
        if item is None:
            raise web.HTTPNotFound()
        body, headers = item
        return web.Response(body=body, headers=headers)

    app = web.Application()
    app.router.add_get("/", get, allow_head=False)
    runner = web.AppRunner(app, access_log=None)
    await runner.setup()
    await web.TCPSite(runner, "127.0.0.1", 0).start()
    host = "127.0.0.1:" + str(runner.addresses[0][1])
    print(f"http://{host}/", flush=True)
    # EOF also closes the server if the benchmark driver exits unexpectedly.
    await asyncio.to_thread(sys.stdin.buffer.read)
    await runner.cleanup()


@asynccontextmanager
async def replay(fixture, server_cpus):
    """Start a separate read-only process, passing fixtures only through stdin."""
    import psutil

    command = [sys.executable, "-IB", str(Path(__file__).resolve())]
    if server_cpus:
        command[:0] = ["taskset", "-c", ",".join(map(str, server_cpus))]
    proc = await asyncio.create_subprocess_exec(
        *command, stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE
    )
    try:
        async with asyncio.timeout(15):
            proc.stdin.write(json.dumps(fixture).encode() + b"\n")
            await proc.stdin.drain()
            origin = (await proc.stdout.readline()).decode().strip()
            if not ORIGIN.fullmatch(origin):
                raise RuntimeError("Replay failed to announce a loopback URL")
        yield origin, psutil.Process(proc.pid)
    finally:
        proc.stdin.close()
        try:
            await asyncio.wait_for(proc.wait(), 5)
        except TimeoutError:
            proc.kill()
            await proc.wait()
            raise
    if proc.returncode:
        raise RuntimeError(f"Replay process exited with {proc.returncode}")


if __name__ == "__main__":
    asyncio.run(_serve())
