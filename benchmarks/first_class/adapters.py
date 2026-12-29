"""Launch trusted fixtures in a scratch directory and check real socket/CLI output."""

import json
import os
import re
import select
import signal
import subprocess
import tempfile
from contextlib import contextmanager
from http.client import HTTPConnection
from pathlib import Path
from time import perf_counter

from cases import check

ROOT = Path(__file__).resolve().parent


class API:
    def __init__(self, port, observations):
        self.connection = HTTPConnection("127.0.0.1", port, timeout=8)
        self.observations = observations

    def request(self, path, method="GET", body=None, *, status=200, auth=None):
        headers = {}
        if auth:
            headers["Authorization"] = auth
        if body is not None:
            headers["Content-Type"] = "application/json"
            body = json.dumps(body)
        self.connection.request(method, path, body, headers)
        response = self.connection.getresponse()
        data = response.read()
        allowed = status if isinstance(status, tuple) else (status,)
        check(
            response.status in allowed,
            f"{method} {path} got {response.status}: {data[:180]!r}",
        )
        if response.status >= 400:
            self.observations.append(f"{method} {path} → {response.status}")
        return response, data

    def get(self, path, expected, auth=None):
        response, data = self.request(path, auth=auth)
        check(
            response.headers.get_content_type() == "application/json", "expected JSON"
        )
        check(json.loads(data) == expected, data)

    def reject(self, path, field, body=None):
        _, data = self.request(
            path, "GET" if body is None else "POST", body, status=(400, 422)
        )
        check(field.encode() in data, f"missing field diagnostic: {data[:180]!r}")


def announce(process):
    deadline = perf_counter() + 15
    output = b""
    while perf_counter() < deadline:
        if not select.select([process.stdout], [], [], 0.1)[0]:
            continue
        chunk = os.read(process.stdout.fileno(), 4096)
        if not chunk:
            break
        output += chunk
        if b"Unavailable until edited" in output:
            break
        match = re.search(rb"http://127\.0\.0\.1:(\d+)\D", output)
        if match:
            return int(match[1])
    raise RuntimeError(
        f"server did not start: {output[-500:].decode(errors='replace')}"
    )


class App:
    def __init__(self, stack, name, venv, cwd):
        self.native = stack == "native"
        self.name = name
        self.cwd = cwd
        self.bin = venv / "bin"
        self.env = {
            "PATH": f"{self.bin}:/usr/bin:/bin",
            "HOME": str(cwd),
            "TMPDIR": str(venv.parent),
            "HUG_PYTHON": str(self.bin / "python"),
            "NO_COLOR": "1",
            "LANG": "C.UTF-8",
        }
        self.observations = []
        self.source = (ROOT / stack / f"{name}.py").read_text()
        (cwd / "app.py").write_text(self.source)

    def run(self, command):
        return subprocess.run(
            command,
            check=False,
            cwd=self.cwd,
            env=self.env,
            capture_output=True,
            text=True,
            stdin=subprocess.DEVNULL,
            timeout=15,
        )

    def python(self, *args):
        result = self.run([self.bin / "python", *args])
        check(result.returncode == 0, result.stderr)
        return result.stdout

    def cli(
        self,
        *args,
        expected=None,
        text=None,
        error=None,
        help_terms=None,
        installed=False,
    ):
        if installed:
            command = [self.bin / "inventory"]
        elif not self.native or self.name == "users":
            command = [self.bin / "python", "app.py"]
        elif self.name == "double":
            command = [self.bin / "hug", "run", "app.py", "double"]
        else:
            command = [self.bin / "hug", "run", f"app.py:{self.name}"]
        result = self.run([*command, *args])
        out = result.stdout.strip()
        err = result.stderr.strip()
        if error:
            check(
                result.returncode > 0 and not out and "Traceback" not in err,
                (result.returncode, out, err),
            )
            check(error in err.lower(), err)
            self.observations.append(
                f"{' '.join(args)} → exit {result.returncode} ({error})"
            )
        else:
            check(result.returncode == 0, err)
            if help_terms:
                check(all(term in out for term in help_terms), out)
            elif text is not None:
                check(out == text, out)
            else:
                check(json.loads(out) == expected, out)

    @contextmanager
    def serve(self, *, fast=False):
        if self.native:
            command = [self.bin / "hug", "dev", "app.py"]
        else:
            command = [
                self.bin / "python",
                "-m",
                "uvicorn",
                "app:app",
                "--host",
                "127.0.0.1",
                "--port",
                "0",
                "--workers",
                "1",
                "--loop",
                "uvloop" if fast else "asyncio",
                "--http",
                "httptools" if fast else "h11",
                "--no-access-log",
            ]
        with subprocess.Popen(
            command,
            env=self.env,
            cwd=self.cwd,
            start_new_session=True,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
        ) as process:
            try:
                api = API(announce(process), self.observations)
                api.pid = process.pid
                try:
                    yield api
                finally:
                    api.connection.close()
            finally:
                if process.poll() is None:
                    process.terminate()
                    try:
                        process.wait(3)
                    except subprocess.TimeoutExpired:
                        os.killpg(process.pid, signal.SIGKILL)
                        process.wait()


@contextmanager
def fixture(stack, name, venv):
    with tempfile.TemporaryDirectory(dir=venv.parent) as directory:
        yield App(stack, name, venv, Path(directory))
