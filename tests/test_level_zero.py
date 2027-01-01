"""Installed launchers and transport boundaries for directly targeted scripts."""

import asyncio
import importlib.util
import json
import os
import signal
import subprocess
import sys
import tempfile
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from http.client import HTTPConnection
from pathlib import Path
from unittest.mock import patch

from hug import _scripts
from test_runtime import HUG, api_request, server

HELLO = 'print("Hello, world!")\n'
COUNT = """from pathlib import Path
with Path("calls").open("a") as stream:
    print("called", file=stream)
"""


class Scripts(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.script = self.root / "hello.py"
        self.calls = self.root / "calls"
        self.script.write_text(HELLO)

    def cli(self, *args, code=0):
        result = subprocess.run(
            [HUG, *args], cwd=self.root, capture_output=True, timeout=10, check=False
        )
        self.assertEqual(result.returncode, code, result)
        return result

    def test_corpus(self):
        (self.root / "local.py").write_text("value = 42")
        for code in (
            HELLO,
            "import datetime\nprint(datetime.date.today().year)",
            "import platform\nprint(platform.system())",
            'print("a\\nb\\n  ")',
            'print("☃", end="")',
            "from local import value\nprint(value)",
            'if __name__ == "__main__":\n    print(__file__)',
            'import os\nprint(os.getcwd(), os.getenv("HOME"))',
            "import sys\nprint(sys.executable, sys.argv, __name__)",
            "for i in range(2): print(i)",
            "if False: pass\nelse: print(1)",
            "try: 1 / 0\nexcept ZeroDivisionError: print(2)",
            "match 3:\n    case 3: print(3)",
            "[print(i) for i in range(2)]",
            'print("")',
            'import sys\nsys.stdout.write("text")',
        ):
            with self.subTest(code=code):
                self.script.write_text(code)
                direct = subprocess.check_output(
                    [sys.executable, "hello.py"], cwd=self.root
                )
                self.assertEqual(self.cli("run", "hello.py").stdout, direct)
        for code in (
            "",
            "pass",
            '"only docs"',
            "import os",
            "x = 3",
            "class X: pass",
            "def _private(): pass",
            "async def f(): pass",
            "__all__ = []",
            "from local import *",
            "exec('pass')",
            "f = lambda: 3",
            "import hug\n@hug.cli()\ndef f(): pass",
            "if True:\n    def f(): pass",
        ):
            with self.subTest(code=code):
                for suffix in (
                    ("", "\n" + HELLO)
                    if code.startswith(
                        (
                            "def",
                            "async",
                            "__",
                            "from",
                            "exec",
                            "f =",
                            "import hug",
                            "if",
                            "class",
                        )
                    )
                    else ("",)
                ):
                    self.script.write_text(code + suffix)
                    self.assertIsNone(_scripts.file_plan(self.script, "mcp").script)

    def test_boundaries(self):
        self.script.write_text("def _helper(): print(7)\n_helper()")
        for args in [("--script", "hello.py"), ("hello.py", "--script")]:
            self.assertEqual(self.cli("run", *args).stdout, b"7\n")
        self.cli("run", "hello.py", "--explicit", "--script", code=2)
        for declaration in (
            "__all__ = []",
            "import hug\n@hug.cli()\ndef f(): pass",
            "exec('pass')",
        ):
            self.script.write_text(declaration + "\n" + COUNT)
            self.cli("run", "--script", "hello.py", code=2)
        self.script.write_text(COUNT)
        self.cli("run", "hello.py", "--explicit", code=2)
        self.cli("run", "hello.py", "unexpected", code=2)
        self.cli("run", "hello.py:hello", code=2)
        self.cli("run", "hello", code=2)
        for name, data in [
            (".hugignore", "hello.py"),
            ("pyproject.toml", '[tool.hug.discovery]\nexclude=["hello.py"]'),
        ]:
            rule = self.root / name
            rule.write_text(data)
            self.cli("run", "hello.py", code=2)
            self.cli("run", "--script", "hello.py", code=2)
            rule.unlink()
        self.assertFalse(self.calls.exists())

    def test_static(self):
        self.script.write_text('"""Report the time."""\n' + COUNT + HELLO)
        for action in ("run", "serve", "web", "ui", "tui", "mcp"):
            self.assertIn(b"script", self.cli(action, "hello.py", "--preview").stdout)
        self.assertIn(b"script", self.cli("inspect", "hello.py").stdout)
        self.assertIn(b"post /hello", self.cli("serve", "hello.py", "--preview").stdout)
        docs = self.cli("docs", "hello.py").stdout
        self.assertIn(b"Report the time", docs)
        self.assertIn(b"POST /hello", docs)
        self.assertIn(b"stdout", self.cli("run", "hello.py", "--help").stdout)
        self.cli("inspect", ".", "--discovery")
        self.cli("docs", ".", "--build", "site")
        # Project docs may describe the module. Never add a synthetic
        # function page or offer script execution from directory discovery.
        reference = self.root / "site/reference/hello"
        self.assertFalse((reference / "hello/index.html").exists())
        for page in reference.rglob("*.html"):
            self.assertNotIn("hug run hello.py", page.read_text())
        subprocess.run(
            [HUG, "completion", "--stdin"],
            input=b"null\nrun\nhello.py\n--\n",
            cwd=self.root,
            check=True,
            capture_output=True,
            timeout=5,
        )
        self.assertNotIn(
            b"script hello", self.cli("run", ".", "--preview", code=2).stdout
        )
        self.assertFalse(self.calls.exists())
        other = self.root / "23 bad-☃.py"
        self.script.rename(other)
        self.assertEqual(_scripts.file_plan(other, "mcp").script.name, "script_23_bad")

    def test_isolation(self):
        self.script.write_text(
            COUNT
            + 'import sys\nprint("out",end="")\nprint("private", file=sys.stderr)\nsys.exit(17)'
        )
        with ThreadPoolExecutor(2) as pool:
            for result in pool.map(
                lambda _: self.cli("run", "hello.py", code=17), range(2)
            ):
                self.assertEqual(result.stdout, b"out")
                self.assertEqual(result.stderr, b"private\n")
        self.assertEqual(self.calls.read_text(), "called\n" * 2)
        self.script.write_text("input()")
        self.assertIn(b"EOFError", self.cli("run", "hello.py", code=1).stderr)
        self.script.write_text('print("a"*1100000)')
        self.assertIn(b"exceeded", self.cli("run", "hello.py", code=2).stderr)
        self.script.write_text("import time\ntime.sleep(20)")
        with (
            patch.object(_scripts, "TIMEOUT", 0.1),
            self.assertRaisesRegex(ValueError, "timed out"),
        ):
            _scripts.file_plan(self.script, "run").script.execute()

    @unittest.skipUnless(os.name == "posix", "POSIX supervision")
    def test_kqueue_supervisor(self):
        from hug import _script_host

        with patch.object(_script_host, "select") as events:
            queue = events.kqueue.return_value
            queue.control.side_effect = [[object()], ProcessLookupError()]
            for _ in range(2):
                _script_host._watch(123)
            events.kevent.assert_any_call(
                0, filter=events.KQ_FILTER_READ, flags=events.KQ_EV_ADD
            )
            events.kevent.assert_any_call(
                123,
                filter=events.KQ_FILTER_PROC,
                flags=events.KQ_EV_ADD,
                fflags=events.KQ_NOTE_EXIT,
            )
            self.assertEqual(queue.control.call_count, 2)
            self.assertEqual(queue.close.call_count, 2)

    @unittest.skipUnless(os.name == "posix", "POSIX supervision")
    def test_darwin_zombie_group_preserves_status(self):
        from hug import _script_host

        with (
            patch.object(sys, "platform", "darwin"),
            patch.object(_script_host.select, "select", return_value=([], [], [])),
            patch.object(os, "killpg", side_effect=PermissionError),
            patch.object(_script_host, "_watch"),
            patch.object(subprocess, "Popen") as launch,
        ):
            child = launch.return_value
            child.wait.return_value = 7
            self.assertEqual(_script_host.main("hello.py"), 7)
            child.wait.assert_any_call(timeout=1)
            child.wait.side_effect = subprocess.TimeoutExpired("hello.py", 1)
            with self.assertRaises(subprocess.TimeoutExpired):
                _script_host.main("hello.py")

    @unittest.skipUnless(os.name == "posix", "controlling terminal")
    def test_getpass_cannot_read_the_controlling_terminal(self):
        self.script.write_text(
            'import getpass\ntry: getpass.getpass()\nexcept EOFError: print("eof")'
        )
        # A plain pipe or an inherited PTY descriptor is insufficient. Make
        # the launcher own a real controlling terminal before it execs Hug.
        master, slave = os.openpty()
        self.addCleanup(os.close, master)
        try:
            result = subprocess.run(
                [
                    sys.executable,
                    "-I",
                    "-c",
                    (
                        "import os,sys; os.login_tty(int(sys.argv[1])); "
                        "os.execv(sys.argv[2], sys.argv[2:])"
                    ),
                    str(slave),
                    HUG,
                    "run",
                    "hello.py",
                ],
                pass_fds=(slave,),
                cwd=self.root,
                timeout=5,
                check=False,
            )
            self.assertEqual(result.returncode, 0)
        finally:
            os.close(slave)
        self.assertIn(b"eof", os.read(master, 4096))

    @unittest.skipUnless(os.name == "posix", "POSIX job control")
    def test_stopped_script_cannot_block_timeout_cleanup(self):
        self.script.write_text(
            'import os, signal\nprint(os.getpid(), file=open("pid", "w"))\n'
            "os.killpg(0, signal.SIGSTOP)"
        )
        result = subprocess.run(
            [
                sys.executable,
                "-I",
                "-c",
                (
                    "from hug import _scripts; _scripts.TIMEOUT = 0.5; "
                    "_scripts.file_plan('hello.py', 'run').script.execute()"
                ),
            ],
            cwd=self.root,
            timeout=5,
            capture_output=True,
            check=False,
        )
        self.assertIn(b"Script timed out", result.stderr)
        with self.assertRaises(ProcessLookupError):
            os.kill(int((self.root / "pid").read_text()), 0)

    @unittest.skipUnless(os.name == "posix", "POSIX signals")
    def test_cancel(self):
        self.script.write_text(
            'import os,time\nprint(os.getpid(),file=open("pid","w"))\ntime.sleep(20)'
        )
        with subprocess.Popen([HUG, "run", "hello.py"], cwd=self.root) as process:
            try:
                pid = self.root / "pid"
                for _ in range(200):
                    if pid.exists() and pid.read_text():
                        break
                    time.sleep(0.02)
                process.send_signal(signal.SIGINT)
                self.assertEqual(process.wait(3), 130)
                with self.assertRaises(ProcessLookupError):
                    os.kill(int(pid.read_text()), 0)
            finally:
                process.kill()

    @unittest.skipUnless(os.name == "posix", "POSIX process check")
    def test_disconnect(self):
        self.script.write_text(
            'import os, time\nprint(os.getpid(), file=open("pid", "w"))\ntime.sleep(5)'
        )
        with server(self.root, "hello.py", api=True) as host:
            conn = HTTPConnection(host, timeout=5)
            try:
                conn.request(
                    "POST", "/hello", b"{}", {"Content-Type": "application/json"}
                )
                pid = self.root / "pid"
                for _ in range(150):
                    if pid.exists() and pid.read_text():
                        break
                    time.sleep(0.02)
                child = int(pid.read_text())
            finally:
                conn.close()
            for _ in range(100):
                try:
                    os.kill(child, 0)
                except ProcessLookupError:
                    return
                time.sleep(0.02)
            self.fail("Script outlived the disconnected HTTP request")

    @unittest.skipUnless(os.name == "posix", "POSIX host signals")
    def test_host_exit_stops_the_group(self):
        self.script.write_text(
            'from pathlib import Path\nimport time\nPath("started").touch()\n'
            'time.sleep(0.7)\nPath("orphan").touch()'
        )
        started = self.root / "started"
        for sig in (signal.SIGHUP, signal.SIGTERM):
            with (
                self.subTest(sig=sig),
                subprocess.Popen([HUG, "run", "hello.py"], cwd=self.root) as process,
            ):
                try:
                    for _ in range(150):
                        if started.exists():
                            break
                        time.sleep(0.02)
                    self.assertTrue(started.exists())
                    process.send_signal(sig)
                    process.wait(3)
                    started.unlink()
                finally:
                    process.kill()
        time.sleep(1)
        self.assertFalse((self.root / "orphan").exists())

    def test_script_route_names(self):
        for filename, path in (
            ("23 bad-☃.py", "/script_23_bad"),
            ("docs.py", "/docs"),
            ("redoc.py", "/redoc"),
        ):
            (self.root / filename).write_text(HELLO)
            with server(self.root, filename, api=True) as host:
                self.assertIn(
                    b"SwaggerUIBundle", api_request(host, "/", Accept="text/html")[1]
                )
                self.assertEqual(
                    api_request(host, path, b"{}"), (200, b"Hello, world!\n")
                )

    def test_http(self):
        with server(self.root, "hello.py", api=True) as host:
            self.assertEqual(
                api_request(host, "/hello", b"{}"), (200, b"Hello, world!\n")
            )
        self.script.write_text('"""Just says hello"""\n' + COUNT + HELLO)
        with server(self.root, "hello.py", api=True) as host:
            status, page = api_request(host, "/", Accept="text/html")
            self.assertEqual(status, 200)
            self.assertIn(b"SwaggerUIBundle", page)
            self.assertIn(b"Just says hello", page)
            for path in ("/docs", "/redoc"):
                self.assertEqual(api_request(host, path)[0], 200)
            schema = json.loads(api_request(host, "/openapi.json")[1])
            self.assertEqual(schema["info"]["description"], "Just says hello")
            self.assertEqual(list(schema["paths"]), ["/hello"])
            self.assertEqual(
                schema["paths"]["/hello"]["post"]["description"], "Just says hello"
            )
            self.assertGreaterEqual(api_request(host, "/", b"{}")[0], 400)
            self.assertEqual(api_request(host, "/hello")[0], 405)
            conn = HTTPConnection(host, timeout=5)
            conn.request("HEAD", "/hello")
            self.assertEqual(conn.getresponse().status, 405)
            conn.close()
            self.assertFalse(self.calls.exists())
            for _ in range(2):
                self.assertEqual(
                    api_request(host, "/hello", b"{}"), (200, b"Hello, world!\n")
                )
            self.assertEqual(self.calls.read_text(), "called\n" * 2)
            self.script.write_text(COUNT + 'raise RuntimeError("private")')
            self.assertGreaterEqual(api_request(host, "/hello", b"{}")[0], 400)
            self.assertEqual(self.calls.read_text(), "called\n" * 2)
        with server(
            self.root, "hello.py", api=True, api_options=["--read-only"]
        ) as host:
            status, body = api_request(host, "/hello")
            self.assertGreaterEqual(status, 400)
            self.assertNotIn(b"private", body)
            self.assertEqual(self.calls.read_text(), "called\n" * 3)

    @unittest.skipUnless(importlib.util.find_spec("mcp"), "requires hug[mcp-sdk]")
    def test_stdio(self):
        from mcp import ClientSession, StdioServerParameters
        from mcp.client.stdio import stdio_client

        async def exercise():
            params = StdioServerParameters(
                command=str(HUG), args=["mcp", "hello.py"], cwd=self.root
            )
            async with (
                asyncio.timeout(15),
                stdio_client(params) as streams,
                ClientSession(*streams) as client,
            ):
                await client.initialize()
                (tool,) = (await client.list_tools()).tools
                self.assertEqual(tool.name, "hello")
                self.assertFalse(tool.inputSchema.get("properties"))
                self.assertTrue((await client.call_tool("hello", {"x": 1})).isError)
                self.assertFalse(self.calls.exists())
                for _ in range(2):
                    reply = await client.call_tool("hello", {})
                    self.assertFalse(reply.isError, reply)
                    self.assertEqual(reply.content[0].text, "Hello, world!\n")

        asyncio.run(exercise())
        self.script.write_text(
            COUNT + 'import sys\nprint("private",file=sys.stderr)\n' + HELLO
        )
        asyncio.run(exercise())
        self.assertEqual(self.calls.read_text(), "called\n" * 2)
