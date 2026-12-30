"""Black-box checks against the installed distribution and a clean project."""

import json
import os
import re
import shutil
import signal
import subprocess
import sys
import sysconfig
import tempfile
import time
import unittest
from contextlib import contextmanager, suppress
from html import unescape
from http.client import HTTPConnection
from pathlib import Path
from threading import Thread
from urllib.parse import urlencode, urlsplit

HUG = Path(sysconfig.get_path("scripts")) / ("hug.exe" if os.name == "nt" else "hug")
FIXTURE = Path(__file__).resolve().parents[1] / "examples/shipping/file.py"


def _stop_windows_tree(child, timeout):
    command = ["taskkill", "/F", "/T", "/PID", str(child.pid)]
    for attempt in range(2):
        try:
            subprocess.run(command, check=True, timeout=timeout)
            return
        except (subprocess.CalledProcessError, subprocess.TimeoutExpired) as error:
            # Killing the worker can let the launcher exit before taskkill
            # reaches it. Confirm via our handle on either attempt.
            if child.poll() is not None:
                if (
                    isinstance(error, subprocess.CalledProcessError)
                    and error.returncode == 255
                ):
                    return
                raise
            if attempt:
                raise


def _stop_server(child, timeout):
    try:
        if child.poll() is None:
            if os.name == "nt":
                _stop_windows_tree(child, timeout)
            else:
                # Give hug dev time to drain its separately supervised worker.
                child.terminate()
        child.wait(timeout=timeout)
    finally:
        if os.name != "nt":
            # The launcher may exit before its descendants. Only signal the
            # group created by start_new_session below.
            with suppress(ProcessLookupError):
                os.killpg(child.pid, signal.SIGKILL)
        if child.poll() is None:
            child.kill()
            child.wait(timeout=5)


@contextmanager
def server_process(
    command, *, cwd, output, errors, env=None, timeout=5, creationflags=0
):
    """Own one isolated test server from launch through startup and test failures."""
    with output.open("wb") as out, errors.open("wb") as err:
        child = subprocess.Popen(
            command,
            cwd=cwd,
            stdout=out,
            stderr=err,
            stdin=subprocess.DEVNULL,
            env=env,
            start_new_session=os.name != "nt",
            creationflags=creationflags,
        )
    try:
        yield child
    except BaseException as primary:
        try:
            _stop_server(child, timeout)
        except (OSError, subprocess.SubprocessError) as cleanup:
            primary.add_note(f"Server cleanup also failed: {cleanup}")
        raise
    else:
        _stop_server(child, timeout)


@contextmanager
def server(root, target, *, api=False, dev=False, stderr_path=None, api_options=()):
    command = (
        [HUG, "dev", target]
        if dev
        else (
            [HUG, "serve", target, *api_options]
            if api
            else [HUG, "ui", "--no-open", target]
        )
    )
    # Keep both streams writable for the server lifetime. Tracebacks alone
    # can fill a Windows pipe before the next request returns. Keep logs
    # outside the watched application and read via independent file handles.
    with tempfile.TemporaryDirectory() as logs:
        output = Path(logs) / "stdout"
        errors = stderr_path or Path(logs) / "stderr"
        with server_process(
            command,
            cwd=root,
            output=output,
            errors=errors,
            env=dict(os.environ, HUG_PYTHON=sys.executable),
        ) as child:
            deadline = time.monotonic() + 10
            with output.open("rb") as stream:
                while child.poll() is None and time.monotonic() < deadline:
                    stream.seek(0)
                    line = stream.readline()
                    if line.endswith(b"\n"):
                        break
                    time.sleep(0.01)
                else:
                    line = b""
            if not line.startswith(b"http://127.0.0.1:"):
                raise RuntimeError(
                    errors.read_text(encoding="utf-8", errors="replace") or "No URL"
                )
            yield urlsplit(line.decode().strip()).netloc


def request(host, values=None, *, path="/", **headers):
    conn = HTTPConnection(host, timeout=5)
    try:
        if values is None:
            conn.request("GET", path, headers=headers)
        else:
            headers["Content-Type"] = "application/x-www-form-urlencoded"
            conn.request("POST", path, urlencode(values), headers)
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

    def test_format_only_the_successful_public_result(self):
        source = """from dataclasses import dataclass
from pathlib import Path
import hug

@dataclass
class Receipt:
    amount: int
    _note: str

def record(event):
    with Path("calls").open("a") as log:
        print(event, file=log)

async def summary(result):
    record("format")
    assert result == {"amount": 7}
    return "Saved " + str(result["amount"])

@hug.cli(output=summary)
@hug.get("/receipt")
async def submit(amount: int) -> Receipt:
    record("submit")
    return Receipt(amount, "private-note")
"""
        self.script.write_text(source)
        log = self.root / "calls"
        self.cli("file.py", "submit", "-h")
        self.cli("file.py", "submit", "bad", code=2)
        for flags in ([], ["--json"]):
            result = subprocess.run(
                [HUG, "inspect", "--runtime", "file.py", *flags],
                cwd=self.root,
                env=dict(os.environ, HUG_PYTHON=sys.executable),
                capture_output=True,
                text=True,
                check=True,
                timeout=10,
            )
            if flags:
                bindings = json.loads(result.stdout)["bindings"]
                self.assertEqual(
                    {b["kind"]: b.get("cli_output") for b in bindings},
                    {"cli": "custom", "get": None},
                )
            else:
                self.assertEqual(result.stdout.count("CLI output: custom"), 1)
        self.assertFalse(log.exists())
        self.assertEqual(self.cli("file.py", "submit", "7").stdout, "Saved 7\n")
        self.assertEqual(log.read_text().splitlines(), ["submit", "format"])
        for body in (
            "raise hug.Busy()",
            "raise SystemExit(0)",
            "raise SystemExit(75)",
            'raise SystemExit("private-note")',
            'import asyncio; raise asyncio.CancelledError("private-note")',
            'raise hug.InputError("amount","private-note")',
            'raise RuntimeError("private-note")',
            "return 42",
            r'return "\ud800"',
        ):
            with self.subTest(body=body):
                log.write_text("")
                self.script.write_text(
                    source.replace("async def summary", "def summary").replace(
                        'return "Saved " + str(result["amount"])', body
                    )
                )
                result = self.cli("file.py", "submit", "7", code=1)
                self.assertEqual(result.stdout, "")
                self.assertNotIn("private-note", result.stderr)
                self.assertIn("Check the outcome", result.stderr)
                self.assertEqual(log.read_text().splitlines(), ["submit", "format"])

        log.write_text("")
        self.script.write_text(
            source.replace("summary(result)", "summary(result, extra)")
        )
        result = self.cli("file.py", "submit", "7", code=2)
        self.assertIn("formatter", result.stderr)
        self.assertFalse(log.read_text())

    def test_command_choice_help_shows_invisible_characters(self):
        self.script.write_text(
            r"""from typing import Literal
def split(separator: Literal["", " ", "\t", "\n", ",", "other"]):
    return len(separator)
"""
        )
        help_text = self.cli("split", "-h").stdout
        self.assertIn(r'separator {""," ","\t","\n",",",other}', help_text)
        self.assertEqual(self.cli("split", "\t").stdout, "1\n")

    def test_help_does_not_call_a_positional_writer(self):
        self.script.write_text(
            """from pathlib import Path

def publish(title: str, dry_run: bool = False, api_key: int = 120987):
    Path("called").touch()
    return title
"""
        )
        (self.root / "app.py").write_text(
            "import hug\nfrom file import publish\nhug.cli()(publish)\n"
        )
        for target in (("publish",), ("app.py", "publish")):
            with self.subTest(target=target):
                short = self.cli(*target, "-h")
                self.assertIn("--dry-run", short.stdout)
                self.assertIn("(default false)", short.stdout)
                self.assertNotIn("120987", short.stdout)
                self.assertFalse(short.stderr)
                self.assertEqual(short.stdout, self.cli(*target, "--help").stdout)
                for args in (
                    ("-h", "--dry-run"),
                    ("--dry-run", "-h"),
                    ("text", "--help"),
                ):
                    error = self.cli(*target, *args, code=2)
                    self.assertFalse(error.stdout)
                    self.assertIn("alone for help", error.stderr)
                marker = self.root / "called"
                self.assertFalse(marker.exists())
                self.assertEqual(self.cli(*target, "--", "-h").stdout, "-h\n")
                marker.unlink()

    def test_missing_cli_value_cannot_consume_a_switch_and_call_the_writer(self):
        self.script.write_text(
            """from pathlib import Path

def publish(*, title: str, dry_run: bool = False):
    if not dry_run:
        Path("published").touch()
    return [title, dry_run]

def collect(*, labels: list[str], send: bool = True):
    if send:
        Path("published").touch()
    return labels
"""
        )
        for target, option, following in (
            ("publish", "--title", "--dry-run"),
            ("publish", "--title", "--help"),
            ("publish", "--title", "--other=private-value"),
            ("collect", "--labels", "--no-send"),
        ):
            with self.subTest(target=target, following=following):
                result = self.cli(target, option, following, code=2)
                self.assertFalse(result.stdout)
                self.assertIn(f"Missing value for {option}", result.stderr)
                self.assertIn(f"{option}=VALUE", result.stderr)
                self.assertNotIn("private-value", result.stderr)
        result = self.cli("publish", "--title=--dry-run", "--dry-run")
        self.assertEqual(json.loads(result.stdout), ["--dry-run", True])
        result = self.cli("collect", "--labels=--no-send", "--labels", "-", "--no-send")
        self.assertEqual(json.loads(result.stdout), ["--no-send", "-"])
        self.assertFalse((self.root / "published").exists())

    def test_serve_one_partial_signature(self):
        self.script.write_text("def greet(name, excited: bool = False): return name")
        for target in ("greet", "file.py:greet"):
            with (
                self.subTest(target=target),
                server(self.root, target, api=True) as host,
            ):
                self.assertEqual(
                    api_request(host, "/greet", '{"name":"007"}'), (200, b'"007"')
                )
                self.assertEqual(api_request(host, "/greet", '{"name":7}')[0], 400)

    def test_server_output_cannot_block_requests(self):
        self.script.write_text(
            "import sys\n"
            "def noisy():\n"
            "    for stream in (sys.stderr, sys.stdout):\n"
            "        print('x' * 131072, file=stream, flush=True)\n"
            "    return 42\n"
        )
        with server(self.root, "noisy", api=True) as host:
            self.assertEqual(api_request(host, "/noisy", "{}"), (200, b"42"))

    def test_server_reports_startup_errors(self):
        with (
            self.assertRaisesRegex(RuntimeError, "missing_function"),
            server(self.root, "missing_function", api=True),
        ):
            self.fail("Unexpected startup")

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
            for draft in ("two", "1,25"):
                status, _, html = request(host, dict(form, weight=draft), Cookie=cookie)
                self.assertEqual(status, 400)
                self.assertIn('aria-invalid="true"', html)
                self.assertIn('inputmode="decimal"', html)
                self.assertIn(f'value="{draft}"', html)
                self.assertIn("Use a decimal point", html)
            self.assertFalse((self.root / "calls").exists())
            for value, expected in (("true", "45.0"), ("false", "12.5")):
                status, _, html = request(
                    host, dict(form, international=value), Cookie=cookie
                )
                self.assertEqual(status, 200)
                self.assertIn(f'<pre id="hug-result">{expected}</pre>', html)
            self.assertEqual((self.root / "calls").read_text(), "!!")

    def test_attached_options_and_public_choice_default(self):
        self.script.write_text(
            "from typing import Literal\n"
            "def quote(weight: int, *, speed: Literal['standard', 'express'] = 'standard'):\n"
            "    open('called', 'a').close()\n"
            "    return weight + (8 if speed == 'express' else 0)\n"
        )
        help_text = self.cli("quote", "--help").stdout
        self.assertIn('--speed {standard,express} (default "standard")', help_text)
        for invalid in (["--speed=overnight"], ["--speed", "overnight"]):
            error = self.cli("quote", "10", *invalid, code=2).stderr
            self.assertIn("standard", error)
            self.assertIn("express", error)
        self.assertFalse((self.root / "called").exists())
        self.assertEqual(self.cli("quote", "--speed=express", "10").stdout, "18\n")

    def test_secret_choice_is_absent_from_runtime_help(self):
        self.script.write_text(
            "from typing import Literal\n"
            'def login(api_key: Literal["sentinel"] = "sentinel"): pass\n'
        )
        p = self.cli("login", "--help", code=2)
        self.assertNotIn("sentinel", p.stdout + p.stderr)
        self.assertIn("api_key", p.stderr)

    def test_recursive_output_agrees_across_interfaces(self):
        self.script.write_text(
            "from dataclasses import dataclass\n"
            "@dataclass\n"
            "class Employee:\n"
            "    name: str\n"
            "    _id: int\n"
            "    profile: dict\n"
            "@dataclass\n"
            "class Payroll(Employee):\n"
            "    salary: int\n"
            "def directory() -> list[Employee]:\n"
            "    return [Payroll('<Ada>', 998, {'city':'London','_key':'sentinel'}, 9000)]\n"
        )
        expected = [{"name": "<Ada>", "profile": {"city": "London"}}]
        self.assertEqual(json.loads(self.cli("directory").stdout), expected)
        with server(self.root, "directory", api=True) as host:
            status, raw = api_request(host, "/directory", "{}")
            self.assertEqual(status, 200)
            self.assertEqual(json.loads(raw), expected)
        with server(self.root, "directory") as host:
            _, cookie, page = request(host)
            token = re.search(r'name="_hug_csrf" value="([^"]+)"', page)[1]
            status, _, page = request(
                host, {"_hug_csrf": token}, Cookie=cookie.split(";")[0]
            )
            self.assertEqual(status, 200)
            result = re.search(r'<pre id="hug-result">(.*?)</pre>', page, re.DOTALL)
            self.assertIsNotNone(result)
            self.assertIn("&lt;Ada&gt;", result[1])
            self.assertEqual(json.loads(unescape(result[1])), expected)
            self.assertNotIn("sentinel", page)
            self.assertNotIn("salary", page)
        self.script.write_text(
            "def cycle():\n    result = []\n    result.append(result)\n    return result\n"
        )
        p = self.cli("cycle", code=1)
        self.assertIn("cycle in result", p.stderr)
        self.assertNotIn("Traceback", p.stderr)

    def test_form_recovery_after_exception(self):
        self.script.write_text(
            "def quote(weight: int):\n"
            "    if weight < 0: raise ValueError('private diagnostic')\n"
            "    return weight\n"
        )
        with server(self.root, "quote") as host:
            _, cookie, page = request(host)
            token = re.search(r'name="_hug_csrf" value="([^"]+)"', page)[1]
            status, _, error = request(host, {"weight": "-5"})
            self.assertEqual(status, 403)
            self.assertIn("Open a fresh form", error)
            status, _, error = request(
                host, {"_hug_csrf": token, "weight": "-5"}, Cookie=cookie.split(";")[0]
            )
            self.assertEqual(status, 500)
            self.assertIn("verify any changes", error)
            self.assertNotIn("private diagnostic", error)
            self.assertIn('value="-5"', error)
            status, _, _ = request(
                host, {"_hug_csrf": token, "weight": "5"}, Cookie=cookie.split(";")[0]
            )
            self.assertEqual(status, 200)

    @unittest.skipIf(os.name == "nt", "POSIX signal delivery")
    def test_ctrl_c_after_listen(self):
        import signal

        with subprocess.Popen(
            [HUG, "ui", "calculate_shipping", "--no-open"],
            cwd=self.root,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            env=dict(os.environ, HUG_PYTHON=sys.executable),
        ) as child:
            try:
                lines = []
                reader = Thread(
                    target=lambda: lines.append(child.stdout.readline()), daemon=True
                )
                reader.start()
                reader.join(10)
                self.assertTrue(lines)
                self.assertEqual(request(urlsplit(lines[0].strip()).netloc)[0], 200)
                child.send_signal(signal.SIGINT)
                _, err = child.communicate(timeout=5)
                self.assertEqual(child.returncode, 0, err)
                self.assertNotIn("Traceback", err)
            finally:
                if child.poll() is None:
                    child.kill()

    def test_registered_timer(self):
        source = (FIXTURE.parents[1] / "timer/timer.py").read_text()
        self.script.write_text(
            source.replace("@hug.cli()", '@hug.cli(defaults={"extra":5})')
            + "\ndef unrelated(): raise RuntimeError()\n"
        )

        def inspect_live():
            return subprocess.check_output(
                [HUG, "inspect", "--runtime", "file.py", "seconds"],
                cwd=self.root,
                env=dict(os.environ, HUG_PYTHON=sys.executable),
                text=True,
                timeout=5,
            )

        report = inspect_live()
        self.assertEqual(report.splitlines().count("seconds"), 1)
        self.assertIn("default 5 (CLI override)", report)
        for text in (
            "GET /seconds",
            "CLI seconds",
            "GET POST /timer",
            "default 5",
            "default 0",
        ):
            self.assertIn(text, report)
        self.assertEqual(self.cli("file.py", "seconds", "2").stdout, "125\n")
        self.assertEqual(
            self.cli("file.py", "seconds", "2", "--extra", "0").stdout, "120\n"
        )
        self.assertIn("authored bindings", self.cli("seconds", "2", code=2).stderr)
        self.assertIn("No matching", self.cli("file.py", "unrelated", code=2).stderr)
        with server(self.root, "file.py", dev=True) as host:
            self.assertEqual(api_request(host, "/unrelated")[0], 404)
            self.assertEqual(api_request(host, "/seconds?minutes=2"), (200, b"120"))
            self.assertEqual(
                api_request(host, "/seconds?minutes=2&extra=5"), (200, b"125")
            )
            self.assertEqual(api_request(host, "/seconds?minutes=2&minutes=3")[0], 400)
            self.assertEqual(api_request(host, "/seconds?minutes=2", "{}")[0], 405)
            self.assertEqual(
                api_request(host, "/seconds?minutes=2", Origin="https://foreign.test")[
                    0
                ],
                403,
            )
            status, cookie, html = request(host, path="/timer")
            self.assertEqual(status, 200)
            self.assertIn('action="/timer"', html)
            token = re.search(r'name="_hug_csrf" value="([^"]+)"', html)[1]
            for extra, expected in (({}, 120), ({"extra": 5}, 125)):
                values = {"minutes": 2, "_hug_csrf": token, **extra}
                status, _, html = request(
                    host, values, path="/timer", Cookie=cookie.split(";")[0]
                )
                self.assertEqual(status, 200)
                self.assertIn(f'<pre id="hug-result">{expected}</pre>', html)

    def test_timer_denials_and_required_fields_across_hosts(self):
        source = (FIXTURE.parents[1] / "timer/timer.py").read_text()
        self.script.write_text(
            "from pathlib import Path\n"
            + source.replace(
                "    return minutes", '    Path("entered").touch()\n    return minutes'
            )
        )
        help_text = self.cli("file.py", "seconds", "--help").stdout
        self.assertIn("minutes Integer (required)", help_text)
        self.assertIn("--extra Integer (default 0)", help_text)
        with server(self.root, ".", api=True) as host:
            status, spec = api_request(host, "/openapi.json")
            self.assertEqual(status, 200)
            params = json.loads(spec)["paths"]["/seconds"]["get"]["parameters"]
            self.assertEqual(
                {p["name"]: p["required"] for p in params},
                {"minutes": True, "extra": False},
            )
            status, cookie, html = request(host, path="/timer")
            self.assertEqual(status, 200)
            self.assertRegex(html, 'name="minutes"[^>]*aria-required="true"')
            self.assertNotRegex(html, 'name="extra"[^>]*aria-required="true"')
            token = re.search(r'name="_hug_csrf" value="([^"]+)"', html)[1]
            for args, values, key, code in (
                ([], {}, "minutes", "required"),
                (["two"], {"minutes": "two"}, "minutes", "invalid_integer"),
                (
                    ["2", "--hours", "1"],
                    {"minutes": "2", "hours": "1"},
                    "hours",
                    "unexpected",
                ),
            ):
                with self.subTest(code=code):
                    err = self.cli("file.py", "seconds", *args, code=2).stderr
                    self.assertIn(
                        "Unknown option --hours"
                        if key == "hours"
                        else f"{key} / {code}",
                        err,
                    )
                    status, data = api_request(host, "/seconds?" + urlencode(values))
                    self.assertEqual(status, 400)
                    (error,) = json.loads(data)["errors"]
                    self.assertEqual((error["field"], error["code"]), (key, code))
                    status, _, page = request(
                        host,
                        dict(values, _hug_csrf=token),
                        path="/timer",
                        Cookie=cookie.split(";")[0],
                    )
                    self.assertEqual(status, 400)
                    self.assertIn(error["message"].lower(), page.lower())
                    self.assertFalse((self.root / "entered").exists())
            self.assertEqual(
                api_request(host, "/seconds?minutes=2&extra=0"), (200, b"120")
            )
            self.assertTrue((self.root / "entered").exists())

    def test_external_bindings_and_public_selection(self):
        (self.root / "reports.py").write_text(
            "from dataclasses import dataclass\n"
            "@dataclass\nclass Employee:\n    name: str\n    salary: int\n"
            "async def employees() -> list[Employee]: return [Employee('Ada',1234)]\n"
            "def settings(): return 'text'\n"
        )
        self.script.write_text(
            "import hug\nfrom reports import employees,settings\n"
            "hug.get('/directory',include=['name'])(employees)\n"
            "hug.post('/anonymous',include=[])(employees)\n"
            "hug.cli(output='json')(settings)\n"
        )
        self.assertEqual(self.cli("file.py", "settings").stdout, '"text"\n')
        with server(self.root, "file.py", dev=True) as host:
            self.assertEqual(
                api_request(host, "/directory"), (200, b'[{"name":"Ada"}]')
            )
            self.assertEqual(api_request(host, "/anonymous", "{}"), (200, b"[{}]"))

    def test_parameter_kinds(self):
        self.script.write_text(
            "def timer(minutes: int, /, *, priority: bool, extra_time: int = 0):\n"
            "    return minutes * 60 + extra_time + int(priority)\n"
        )
        self.assertEqual(
            self.cli("timer", "2", "--priority", "false", "--extra-time", "5").stdout,
            "125\n",
        )
        self.assertIn("priority / required", self.cli("timer", "2", code=2).stderr)
        self.assertIn(
            "--extra-time", self.cli("timer", "2", "--extra_time", "0", code=2).stderr
        )
        with server(self.root, "timer", api=True) as host:
            status, raw = api_request(host, "/timer", '{"minutes":"two","hours":1}')
            self.assertEqual(status, 400)
            self.assertEqual(
                {(e["field"], e["code"]) for e in json.loads(raw)["errors"]},
                {
                    ("minutes", "invalid_integer"),
                    ("hours", "unexpected"),
                    ("priority", "required"),
                },
            )
            self.assertEqual(
                api_request(host, "/timer", '{"minutes":2,"priority":true}'),
                (200, b"121"),
            )
        self.script.write_text(
            "def flags(send: bool=True, no_send: bool=False): return 1\n"
        )
        self.assertIn("Conflicting flag --no-send", self.cli("flags", code=2).stderr)

    def test_json_denials_do_not_invoke(self):
        self.script.write_text(
            "from pathlib import Path\n"
            "def sibling(): pass\n"
            "async def quote(weight: float, _discount: bool = False):\n"
            "    with Path('calls').open('a') as stream: stream.write('!')\n"
            "    if weight < 0: raise ValueError('private diagnostic')\n"
            "    return weight * 2\n"
        )
        with server(self.root, "quote", api=True) as host:
            valid = '{"weight":1}'
            for body in (
                "{",
                "null",
                "[]",
                "{}",
                valid + valid,
                '{"weight":1,"weight":2}',
                '{"weight":true}',
                '{"weight":"1"}',
                '{"weight":null}',
                '{"weight":1e500}',
                '{"weight":1,"_discount":true}',
            ):
                with self.subTest(body=body):
                    self.assertEqual(api_request(host, "/quote", body)[0], 400)
            for headers in ({"Origin": "https://example.org"}, {"Host": "example.org"}):
                self.assertEqual(api_request(host, "/quote", valid, **headers)[0], 403)
            self.assertEqual(
                api_request(host, "/quote", valid, **{"Content-Type": "text/plain"})[0],
                415,
            )
            self.assertEqual(api_request(host, "/quote", " " * 65537)[0], 413)
            self.assertEqual(api_request(host, "/quote")[0], 405)
            self.assertEqual(api_request(host, "/sibling", "{}")[0], 404)
            self.assertFalse((self.root / "calls").exists())
            status, result = api_request(host, "/quote", '{"weight":-1}')
            self.assertEqual(status, 500)
            self.assertNotIn(b"private diagnostic", result)
            self.assertEqual(api_request(host, "/quote", valid), (200, b"2.0"))
            self.assertEqual((self.root / "calls").read_text(), "!!")

    def test_swagger_visibility(self):
        with server(self.root, "calculate_shipping", api=True) as host:
            status, _, page = request(host, Accept="text/html")
            self.assertEqual(status, 200)
            self.assertIn("/calculate-shipping", page)
        private = """import hug
group = hug.Group(docs=False)
@group.get("/hidden-operation")
def hidden() -> int: return 1
hug.mount(group)
"""
        self.script.write_text(private)
        with server(self.root, "file.py", api=True) as host:
            self.assertEqual(request(host, path="/openapi.json")[0], 404)
            self.assertEqual(request(host, Accept="text/html")[0], 404)
        self.script.write_text(
            private
            + """
@hug.get("/direct-operation")
def direct() -> int: return 2
"""
        )
        for dev in (True, False):
            with server(self.root, "file.py", dev=dev, api=not dev) as host:
                status, _, page = request(host, Accept="text/html")
                self.assertEqual(status, 200)
                self.assertIn("/direct-operation", page)
                self.assertNotIn("/hidden-operation", page)
                self.assertEqual(request(host, path="/hidden-operation")[0], 200)

    def test_shipping_second_edit(self):
        target = "calculate_shipping"
        path = "/calculate-shipping"
        for express in (False, True):
            if express:
                shutil.copy(FIXTURE.parents[1] / "express/file.py", self.script)
            with server(self.root, target, api=True) as host:
                status, raw = api_request(host, "/openapi.json")
                self.assertEqual(status, 200)
                operation = json.loads(raw)["paths"][path]["post"]
                schema = operation["requestBody"]["content"]["application/json"][
                    "schema"
                ]
                self.assertEqual(schema["required"], ["weight"])
                props = schema["properties"]
                self.assertIs(props["international"]["default"], False)
                self.assertEqual("speed" in props, express)
                self.assertEqual(
                    api_request(host, path, '{"weight":10}'), (200, b"12.5")
                )
                if express:
                    self.assertEqual(props["speed"]["enum"], ["standard", "express"])
                    bad, msg = api_request(
                        host, path, '{"weight":10,"speed":"overnight"}'
                    )
                    self.assertEqual(bad, 400)
                    self.assertIn(
                        "standard, express", json.loads(msg)["errors"][0]["message"]
                    )
                    self.assertEqual(
                        api_request(
                            host,
                            path,
                            '{"weight":10,"international":true,"speed":"express"}',
                        ),
                        (200, b"53.0"),
                    )
            help_text = self.cli(target, "--help").stdout
            self.assertEqual("--speed {standard,express}" in help_text, express)
            for command in ("docs", "inspect"):
                text = subprocess.check_output(
                    [HUG, command, target], cwd=self.root, text=True, timeout=5
                )
                self.assertEqual("speed" in text, express)
            with server(self.root, target) as host:
                _, cookie, page = request(host)
                self.assertEqual('name="speed"' in page, express)
                if express:
                    token = re.search(r'name="_hug_csrf" value="([^"]+)"', page)[1]
                    status, _, page = request(
                        host,
                        {
                            "weight": 10,
                            "international": "true",
                            "speed": "express",
                            "_hug_csrf": token,
                        },
                        Cookie=cookie.split(";")[0],
                    )
                    self.assertEqual(status, 200)
                    self.assertIn('<pre id="hug-result">53.0</pre>', page)
        self.assertEqual(
            self.cli(target, "10", "--international", "--speed", "express").stdout,
            "53.0\n",
        )


def api_request(host, path, body=None, **headers):
    conn = HTTPConnection(host, timeout=5)
    try:
        headers.setdefault("Content-Type", "application/json")
        conn.request("GET" if body is None else "POST", path, body, headers)
        response = conn.getresponse()
        return response.status, response.read()
    finally:
        conn.close()
