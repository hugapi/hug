"""Measure warm, session-backed form submissions to the installed Hug UI."""

import argparse
import asyncio
import hashlib
import json
import os
import re
import runpy
import shutil
import signal
import sys
import tempfile
from contextlib import asynccontextmanager
from functools import partial
from importlib import metadata
from pathlib import Path
from urllib.parse import urlencode

# Keep benchmarks/http.py from shadowing Python's http package.
if __name__ == "__main__" and not sys.flags.safe_path:
    sys.path.pop(0)

import aiohttp
import psutil

SCHEDULER = Path(__file__).with_name("http.py")
HTTP = runpy.run_path(str(SCHEDULER))
COMMON = HTTP["COMMON"]
COMMAND = ["ui", "--no-open", "calculate_shipping"]


@asynccontextmanager
async def server(root):
    proc = await asyncio.create_subprocess_exec(
        COMMON["HUG"],
        *COMMAND,
        cwd=root,
        stdout=asyncio.subprocess.PIPE,
        start_new_session=True,
    )
    try:
        line = await asyncio.wait_for(proc.stdout.readline(), 15)
        url = line.decode().strip()
        if not re.fullmatch(r"http://127\.0\.0\.1:[0-9]+/", url):
            raise RuntimeError("Hug did not announce a loopback URL.")
        yield url, psutil.Process(proc.pid)
    finally:
        if proc.returncode is None:
            proc.terminate()
        try:
            await asyncio.wait_for(proc.wait(), 5)
        except TimeoutError:
            os.killpg(proc.pid, signal.SIGKILL)
            await proc.wait()


async def post(session, url, *, payload, answer):
    async with session.post(
        url,
        data=payload,
        allow_redirects=False,
        headers={
            "Content-Type": "application/x-www-form-urlencoded",
            "Origin": url.rstrip("/"),
        },
    ) as response:
        body = await response.read()
        if response.status != 200:
            return f"http_{response.status}"
        if response.content_type != "text/html":
            return "wrong_content_type"
        if answer not in body or body.count(b'id="hug-result"') != 1:
            return "wrong_quote"
        return "ok"


async def prepare(session, url):
    async with session.get(url, allow_redirects=False) as response:
        body = await response.read()
        tokens = re.findall(rb'name="_hug_csrf" value="([^"]+)"', body)
        if (
            response.status != 200
            or response.content_type != "text/html"
            or len(tokens) != 1
            or not response.cookies
            or b'name="weight"' not in body
            or b'name="international"' not in body
        ):
            raise RuntimeError(
                "Expected a shipping form, session cookie and CSRF input."
            )
    base = urlencode({"weight": "10", "_hug_csrf": tokens[0]}).encode("ascii")
    domestic = partial(post, payload=base, answer=b'<pre id="hug-result">12.5</pre>')
    international = partial(
        post,
        payload=base + b"&international=true",
        answer=b'<pre id="hug-result">45.0</pre>',
    )
    if await post(session, url, payload=b"weight=10", answer=b"") != "http_403":
        raise RuntimeError(
            "The server accepted a missing CSRF token or returned the wrong status."
        )
    if await domestic(session, url) != "ok":
        raise RuntimeError("The session failed the domestic shipping check.")
    return international, domestic


async def measure(root, args):
    shutil.copy(HTTP["FIXTURE"], root)
    runs = []
    load = HTTP["load"]
    for index in range(args.repeat):
        print(f"Run {index + 1}: shipping form", file=sys.stderr)
        async with (
            server(root) as (url, parent),
            aiohttp.ClientSession(
                # aiohttp requires explicit opt-in for cookies from an IP literal.
                cookie_jar=aiohttp.CookieJar(unsafe=True),
                connector=aiohttp.TCPConnector(limit=args.connections),
                timeout=aiohttp.ClientTimeout(total=3),
                headers={"Accept-Encoding": "identity"},
            ) as session,
        ):
            request, domestic = await prepare(session, url)
            client = session, url, parent, args.connections
            warm = await load(
                *client, args.warmup * args.rate, args.rate, request=request
            )
            fixed = await load(
                *client, args.seconds * args.rate, args.rate, request=request
            )
            burst = await load(*client, args.burst, request=request)
            try:
                recovery = await domestic(session, url)
            except (aiohttp.ClientError, TimeoutError) as exc:
                recovery = type(exc).__name__
            runs.append(
                {"warm": warm, "fixed": fixed, "burst": burst, "recovery": recovery}
            )
    return runs


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for key, default in {
        "repeat": 5,
        "warmup": 10,
        "seconds": 60,
        "rate": 1000,
        "connections": 8,
        "burst": 10000,
    }.items():
        parser.add_argument("--" + key, default=default, type=int)
    args = parser.parse_args()
    if min(vars(args).values()) < 1:
        parser.error("All options must be positive")
    for key in list(os.environ):
        if key.startswith("HUG_") or key in ("PYTHONHOME", "PYTHONPATH"):
            del os.environ[key]
    os.environ["HUG_PYTHON"] = sys.executable
    env = COMMON["environment"]()
    del env["expected_stdout"]
    package = metadata.distribution("hug").locate_file("hug")
    env.update(
        commands={"hug": ["hug", *COMMAND]},
        package_sha256={
            path.name: hashlib.sha256(path.read_bytes()).hexdigest()
            for path in sorted(package.iterdir())
            if path.suffix in (".py", ".so")
        },
        harness_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        scheduler_sha256=hashlib.sha256(SCHEDULER.read_bytes()).hexdigest(),
    )
    with tempfile.TemporaryDirectory() as work:
        runs = asyncio.run(measure(Path(work), args))
    print(
        json.dumps(
            {"environment": env, "options": vars(args), "runs": runs},
            separators=(",", ":"),
        )
    )


if __name__ == "__main__":
    main()
