"""Black-box checks against the installed distribution and a clean project."""

import os
import re
import shutil
import subprocess
import sys
import sysconfig
import tempfile
import unittest
from contextlib import contextmanager
from http.client import HTTPConnection
from pathlib import Path
from threading import Thread
from urllib.parse import urlencode, urlsplit

HUG = Path(sysconfig.get_path("scripts")) / ("hug.exe" if os.name == "nt" else "hug")
FIXTURE = Path(__file__).resolve().parents[1] / "examples/shipping/file.py"


@contextmanager
def server(root, target):
    child = subprocess.Popen(
        [HUG, "ui", "--no-open", target],
        cwd=root,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        env=dict(os.environ, HUG_PYTHON=sys.executable),
    )
    try:
        lines = []
        reader = Thread(
            target=lambda: lines.append(child.stdout.readline()), daemon=True
        )
        reader.start()
        reader.join(10)
        if not lines or not lines[0].startswith("http://127.0.0.1:"):
            raise RuntimeError(
                child.stderr.read() if child.poll() is not None else "No URL"
            )
        yield urlsplit(lines[0].strip()).netloc
    finally:
        if child.poll() is None:
            if os.name == "nt":
                subprocess.run(
                    ["taskkill", "/F", "/T", "/PID", str(child.pid)], check=True
                )
            else:
                child.terminate()
        child.communicate(timeout=5)


def request(host, values=None, **headers):
    conn = HTTPConnection(host, timeout=5)
    try:
        if values is None:
            conn.request("GET", "/", headers=headers)
        else:
            headers["Content-Type"] = "application/x-www-form-urlencoded"
            conn.request("POST", "/", urlencode(values), headers)
        response = conn.getresponse()
        return (
            response.status,
            response.getheader("Set-Cookie"),
            response.read().decode(),
        )
    finally:
        conn.close()


class RuntimeTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.script = self.root / "file.py"
        shutil.copy(FIXTURE, self.script)

    def cli(self, *args, code=0):
        p = subprocess.run(
            [HUG, "run", *args],
            check=False,
            cwd=self.root,
            capture_output=True,
            text=True,
            timeout=10,
            env=dict(os.environ, HUG_PYTHON=sys.executable),
        )
        self.assertEqual(p.returncode, code, p.stderr)
        return p

    def test_command(self):
        self.assertEqual(self.cli("calculate_shipping", "10").stdout, "12.5\n")
        self.assertEqual(
            self.cli("calculate_shipping", "10", "--international").stdout, "45.0\n"
        )
        bad = self.cli("calculate_shipping", "two", code=2)
        self.assertIn("weight", bad.stderr)
        self.assertFalse(bad.stdout)
        self.assertEqual(list(self.root.iterdir()), [self.script])

    def test_relative_import_and_no_main(self):
        package = self.root / "costs"
        package.mkdir()
        (package / "__init__.py").write_text("RATE = 3\n")
        self.script.unlink()
        (package / "calculator.py").write_text(
            "from . import RATE\n"
            "def cost(weight: int): return RATE * weight\n"
            "if __name__ == '__main__': raise RuntimeError('wrong import')\n"
        )
        self.assertEqual(self.cli("costs.calculator.cost", "4").stdout, "12\n")

    def test_old_bytecode_never_masks_same_size_edit(self):
        import py_compile

        self.script.write_text("def demo(): return 1\n")
        timestamp = self.script.stat().st_mtime
        py_compile.compile(str(self.script), doraise=True)
        self.script.write_text("def demo(): return 2\n")
        os.utime(self.script, (timestamp, timestamp))
        self.assertEqual(self.cli("demo").stdout, "2\n")

    def test_async_invocation(self):
        self.script.write_text("async def double(number: int): return number * 2\n")
        self.assertEqual(self.cli("double", "21").stdout, "42\n")

    def test_two_apps_use_distinct_session_cookies(self):
        with (
            server(self.root, "calculate_shipping") as a,
            server(self.root, "calculate_shipping") as b,
        ):
            _, first, page = request(a)
            _, second, _ = request(b)
            self.assertNotEqual(first.split("=")[0], second.split("=")[0])
            token = re.search(r'name="_hug_csrf" value="([^"]+)"', page)[1]
            cookies = "; ".join(item.split(";")[0] for item in (second, first))
            status, _, _ = request(
                a, {"_hug_csrf": token, "weight": 10}, Cookie=cookies
            )
            self.assertEqual(status, 200)

    def test_session_and_validation(self):
        self.script.write_text(
            "from pathlib import Path\n"
            "def quote(weight: float, international: bool = False):\n"
            "    with Path('calls').open('a') as stream: stream.write('!')\n"
            "    return weight * (4.5 if international else 1.25)\n"
        )
        with server(self.root, "quote") as host:
            status, cookie, page = request(host)
            self.assertEqual(status, 200)
            token = re.search(r'name="_hug_csrf" value="([^"]+)"', page)[1]
            cookie = cookie.split(";")[0]
            other = request(host)[1].split(";")[0]
            form = {"_hug_csrf": token, "weight": "10"}
            for headers in (
                {},
                {"Cookie": other},
                {"Cookie": cookie, "Origin": "https://example.org"},
                {"Cookie": cookie, "Host": "example.org"},
            ):
                self.assertEqual(request(host, form, **headers)[0], 403)
            self.assertEqual(request(host, {"weight": "10"}, Cookie=cookie)[0], 403)
            status, _, html = request(host, dict(form, weight="two"), Cookie=cookie)
            self.assertEqual(status, 400)
            self.assertIn('aria-invalid="true"', html)
            self.assertFalse((self.root / "calls").exists())
            for value, expected in (("true", "45.0"), ("false", "12.5")):
                status, _, html = request(
                    host, dict(form, international=value), Cookie=cookie
                )
                self.assertEqual(status, 200)
                self.assertIn(f'<pre id="hug-result">{expected}</pre>', html)
            self.assertEqual((self.root / "calls").read_text(), "!!")
