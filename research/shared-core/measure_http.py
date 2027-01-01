"""Serve one small function from Hug's Rust server and from Python servers.

python measure_http.py HUG PYTHON LOAD

HUG is the full package's hug script. PYTHON has hug-http, uvicorn, httptools,
uvloop and gunicorn. LOAD is the program built from load/main.rs. Every server
has one worker on CPUs 0 to 3 unless --cpus says otherwise, and the client has CPUs 8 to 15.
"""

import argparse
import socket
import subprocess
import tempfile
import time
from pathlib import Path

APP = '''
def quote(*, count: int, name: str, loud: bool = False) -> str:
    """Describe an order."""
    return f"{name} {count} {loud}"
'''
# The binding, checks and encoding that hug-http uses, without a framework.
SERVE = """
import asyncio
from concurrent.futures import ThreadPoolExecutor
from app import quote
from hug_core.binding import Binding
from hug_core.wire import decode, encoder, execute
from hug_http import application

wsgi = application(quote, authorize=lambda environ: True)
binding, encode = Binding(quote), encoder()
pool = ThreadPoolExecutor(8)

def answer(body):
    status, value = execute(binding, decode(body), lambda: True)
    return status, encode({"result": value})

def host(threads):
    async def app(scope, receive, send):
        if scope["type"] != "http":
            return
        body, more = b"", True
        while more:
            part = await receive()
            body += part.get("body", b"")
            more = part.get("more_body")
        if threads:
            loop = asyncio.get_running_loop()
            status, data = await loop.run_in_executor(pool, answer, body)
        else:
            status, data = answer(body)
        headers = [(b"content-type", b"application/json"),
                   (b"content-length", str(len(data)).encode())]
        await send({"type": "http.response.start", "status": status, "headers": headers})
        await send({"type": "http.response.body", "body": data})
    return app

inline, threaded = host(False), host(True)
"""
BODY = '{"count":2,"name":"Ada"}'


def servers(hug, python):
    uvicorn = [python, "-m", "uvicorn", "--log-level=error", "--no-access-log"]
    fast = ["--loop=uvloop", "--http=httptools"]
    slow = ["--loop=asyncio", "--http=h11"]
    return {
        "hug serve (Rust)": ([hug, "serve", "app.py", "--port"], "/quote"),
        "uvicorn, C parser, threads": (
            [*uvicorn, "host:threaded", *fast, "--port"],
            "/",
        ),
        "uvicorn, C parser, no threads": (
            [*uvicorn, "host:inline", *fast, "--port"],
            "/",
        ),
        "uvicorn, all Python, no threads": (
            [*uvicorn, "host:inline", *slow, "--port"],
            "/",
        ),
        "gunicorn, threads": (
            [
                python,
                "-m",
                "gunicorn",
                "host:wsgi",
                "--threads=8",
                "--log-level=error",
                "-b",
            ],
            "/",
        ),
    }


def free():
    with socket.socket() as found:
        found.bind(("127.0.0.1", 0))
        return found.getsockname()[1]


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    for name in ("hug", "python", "load"):
        parser.add_argument(name, type=lambda text: Path(text).absolute())
    parser.add_argument("--seconds", default="2")
    parser.add_argument("--cpus", default="0-3", help="CPUs the server may use")
    args = parser.parse_args()
    print(f"{'':34}{'connections':>12}{'requests/s':>12}{'median us':>11}{'p99 us':>9}")
    with tempfile.TemporaryDirectory() as folder:
        Path(folder, "app.py").write_text(APP)
        Path(folder, "host.py").write_text(SERVE)
        for _ in range(2):
            for name, (command, path) in servers(args.hug, args.python).items():
                port = free()
                last = f"127.0.0.1:{port}" if "gunicorn" in name else str(port)
                server = subprocess.Popen(
                    ["taskset", "-c", args.cpus, *command, last],
                    cwd=folder,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                )
                try:
                    for _ in range(100):
                        with socket.socket() as probe:
                            if not probe.connect_ex(("127.0.0.1", port)):
                                break
                        time.sleep(0.1)
                    load = ["taskset", "-c", "8-15", args.load, str(port), path, BODY]
                    subprocess.run([*load, "4", "0.5"], check=True, capture_output=True)
                    for count in ("1", "8"):
                        result = subprocess.run(
                            [*load, count, args.seconds],
                            check=True,
                            capture_output=True,
                            text=True,
                        )
                        rate, median, late = result.stdout.split()
                        print(
                            f"{name:34}{count:>12}{rate:>12}{median:>11}{late:>9}",
                            flush=True,
                        )
                finally:
                    server.terminate()
                    server.wait()


if __name__ == "__main__":
    main()
