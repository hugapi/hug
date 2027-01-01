"""Installed directory commands. Never import the application into the test runner."""

import asyncio
import importlib.util
import json
import shutil
import subprocess
import tempfile
import time
import unittest
from pathlib import Path

from test_preview import preview
from test_runtime import HUG, api_request, server

SHOP = Path(__file__).resolve().parents[1] / "examples/shop"


class Discovery(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))

    def cli(self, *args, success=True):
        result = subprocess.run(
            [HUG, *args],
            cwd=self.root,
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
        self.assertEqual(result.returncode == 0, success, result)
        return result.stdout if success else result.stderr

    def write(self, file, body):
        path = self.root / file
        path.parent.mkdir(exist_ok=True, parents=True)
        path.write_text(body)
        return path

    def test_injected_request_does_not_need_a_wire_type(self):
        self.write(
            "web.py",
            """import hug
@hug.get("/r")
def req(request, code: str):
    return [type(request).__name__, code]
""",
        )
        self.write("web.pyi", "def req(request: Request, code: str) -> list[str]: ...")
        with server(self.root, ".", api=True) as host:
            status, data = api_request(host, "/r?code=007")
            self.assertEqual(status, 200)
            self.assertEqual(json.loads(data), ["Request", "007"])

    def test_static_boundaries(self):
        body = 'open("imported","w")\ndef show(): return 1\n'
        for file in (
            "one.py",
            "billing/a.py",
            "billing/b.py",
            "billing/x/y.py",
            "billing/x/z/private.py",
            "hidden/item.py",
            "_private.py",
            "tests/file.py",
            "src/pkg/__init__.py",
            "venv/file.py",
        ):
            self.write(file, body)
        self.write(".hugignore", "hidden/\n!hidden/item.py\nbilling/*.py\n")
        self.write("billing/.hugignore", "!a.py\n!b.py\n")
        self.write(
            "pyproject.toml",
            '[tool.hug.discovery]\nexclude=["billing/b.py"]\nstop=["billing/*/"]\nmax_depth=1\n',
        )

        def paths(*flags):
            plan = json.loads(self.cli("inspect", ".", "--discovery", "--json", *flags))
            return {m["file"]: m["namespace"] for m in plan["modules"]}

        self.assertEqual(set(paths()), {"one.py", "billing/a.py"})
        self.assertEqual(
            paths("--depth", "4"),
            {
                "one.py": ["one"],
                "billing/a.py": ["billing", "a"],
                "billing/x/y.py": ["billing", "x", "y"],
                "src/pkg/__init__.py": ["pkg"],
            },
        )
        self.assertEqual(paths("--no-recursive"), {"one.py": ["one"]})
        self.assertFalse(paths("--exclude", "one.py", "--exclude", "billing/"))
        for cmd in ("run", "serve", "dev", "ui", "web", "tui", "mcp", "docs", "list"):
            self.cli(cmd, ".", "--preview")
        self.cli("docs", ".", "--build", "site")
        self.assertFalse((self.root / "imported").exists())

    def test_shop(self):
        shutil.copytree(SHOP, self.root, dirs_exist_ok=True)
        self.assertEqual(
            self.cli("run", ".", "billing", "invoices", "create", "50").strip(), "50.0"
        )
        self.assertIn(
            "create",
            self.cli("completion", "--", "run", ".", "billing", "invoices", "cr"),
        )
        for target, prefix in ((".", "/billing"), ("billing/", "")):
            path = prefix + "/invoices/create"
            with server(self.root, target, api=True) as host:
                status, data = api_request(host, path, b'{"amount":50}')
                self.assertEqual((status, json.loads(data)), (200, 50))
                self.assertIn(
                    path, json.loads(api_request(host, "/openapi.json")[1])["paths"]
                )
        self.write(
            "billing/invoices.py",
            'import hug\n@hug.get("/special")\ndef special():return 1\ndef plain():return 2\n',
        )
        with server(self.root, ".", api=True) as host:
            self.assertEqual(api_request(host, "/special")[0], 200)
            self.assertEqual(
                api_request(host, "/billing/invoices/plain", b"{}")[0], 404
            )
            self.assertEqual(
                api_request(host, "/billing/payments/pay", b'{"amount":5}')[0], 200
            )
        self.assertIn("2", self.cli("run", ".", "billing", "invoices", "plain"))
        self.cli(
            "run", ".", "--explicit", "billing", "invoices", "plain", success=False
        )

    def test_composed_application(self):
        self.write(
            "pkg/groups.py",
            'import hug\ng=hug.Group("staff", prefix="/staff")\n@g.get("/ls")\ndef people():return "team"',
        )
        self.write(
            "pkg/app.py",
            "import hug\nfrom . import groups\nhug.mount(groups.g)\ndef plain():return 0",
        )
        self.write(
            "other.py",
            'import hug\ng=hug.Group("other", prefix="/other")\n@g.get("/ls")\ndef people():return 2\nhug.mount(g)',
        )
        self.write(
            "hidden.py",
            'import hug\ng=hug.Group("hidden", docs=False)\n@g.get("/hidden")\ndef hidden():return 1\nhug.mount(g)',
        )
        self.write(
            "settings.py",
            """import hug
from pathlib import Path
hug.site(navigation=[("Home","/")])
if True:
    @hug.lifespan
    def start():
        Path("started").touch()
        yield
        Path("closed").touch()
""",
        )
        self.write(
            "pages.py",
            'import hug\n@hug.page("/")\ndef home():return hug.heading("Welcome")\n@hug.get("/c")\ndef third():return 3',
        )
        self.write(
            "plain.py",
            'from pathlib import Path\ndef p():return Path("started").exists()',
        )
        preview = self.cli("serve", ".", "--preview")
        self.assertIn("/staff/ls", preview)
        self.assertNotIn("/pkg/app/plain", preview)
        self.assertFalse((self.root / "started").exists())
        with server(self.root, ".", api=True) as host:
            self.assertEqual(api_request(host, "/staff/ls")[0], 200)
            self.assertEqual(api_request(host, "/hidden")[0], 200)
            self.assertEqual(api_request(host, "/")[0], 200)
            self.assertTrue(json.loads(api_request(host, "/plain/p", b"{}")[1]))
            paths = json.loads(api_request(host, "/openapi.json")[1])["paths"]
            self.assertEqual(set(paths), {"/staff/ls", "/other/ls", "/plain/p", "/c"})
        self.write(".hugignore", "pkg/groups.py")
        self.assertIn(
            "unresolved mount", self.cli("serve", ".", "--preview", success=False)
        )
        self.assertIn("unresolved mount", self.cli("serve", ".", success=False))

    def test_bare_target_never_falls_through_on_ambiguity(self):
        self.write("greet/__init__.py", 'def Bo():open("called","w")')
        self.write("a.py", "def greet(name:str):return name")
        self.assertIn("a.py", self.cli("inspect", "greet"))
        self.cli("inspect", "greet", "--examples")
        for action in ("ui", "web"):
            with preview(self.root, action, "--preview", "--no-open", "greet") as get:
                status, page = get()
                self.assertEqual(status, 200)
                self.assertIn("greet", page.lower())
        self.write("b.py", "def greet(name:str):return name")
        self.assertIn("Ambiguous", self.cli("run", "greet", "Bo", success=False))
        self.assertFalse((self.root / "called").exists())

    def test_overload_stubs_and_mixed_imports(self):
        self.write("pkg/_helper.py", "v=3")
        self.write(
            "pkg/g.py",
            """from ._helper import v
from typing import overload
from pathlib import Path
with Path("loads").open("a") as log: log.write("g")
@overload
def call(x:int)->int: ...
@overload
def call(x:str)->str: ...
def call(x:int):return x+v
""",
        )
        self.write("pkg/a.py", "import g\ndef read():return g.v")
        with server(self.root, "pkg/", api=True) as host:
            self.assertEqual(api_request(host, "/g/call", b'{"x":2}')[0], 200)
            self.assertEqual((self.root / "loads").read_text(), "g")

    def test_namespace_sibling_uses_the_initialized_connection(self):
        self.write(
            "pkg/db.py",
            """import hug
conn = None
@hug.lifespan
def start():
    global conn
    conn = "open"
    yield
""",
        )
        self.write("pkg/a.py", "from . import db\ndef read():return str(db.conn)")
        with server(self.root, "pkg/", api=True) as host:
            status, data = api_request(host, "/a/read", b"{}")
            self.assertEqual((status, json.loads(data)), (200, "open"))
        self.write(
            "pkg/settings.py",
            """import hug
if True:
    @hug.lifespan
    def setup(): yield
    @hug.get("/conditional")
    def hidden():return 1
""",
        )
        self.assertIn(
            "unexpected HTTP registration", self.cli("serve", "pkg/", success=False)
        )

    def test_nested_imports_share_lifespans_in_either_file_order(self):
        self.write("pkg/_helper.py", "v=1")
        self.write("pkg/a.py", "from ._helper import v\ndef value():return v")
        self.write(
            "pkg/sub/db.py",
            """import hug
from pathlib import Path
with Path("imports").open("a") as out: out.write("x")
conn = None
@hug.lifespan
def start():
    global conn
    conn = "open"
    yield
""",
        )
        for statement, name in (
            ("from sub import db", "db"),
            ("import sub.db", "sub.db"),
        ):
            for stem in ("b", "z"):
                reader = self.write(
                    f"pkg/{stem}.py", f"{statement}\ndef read():return str({name}.conn)"
                )
                with (
                    self.subTest(stem=stem, statement=statement),
                    server(self.root, "pkg/", api=True) as host,
                ):
                    status, data = api_request(host, f"/{stem}/read", b"{}")
                    self.assertEqual((status, json.loads(data)), (200, "open"))
                    self.assertEqual((self.root / "imports").read_text(), "x")
                reader.unlink()
                (self.root / "imports").unlink()

        self.write("pkg/sub/_other.py", "v=1")
        self.write("pkg/a.py", "from .sub._other import v\ndef value():return v")
        self.write("pkg/b.py", "import sub.db\ndef read():return str(sub.db.conn)")
        with server(self.root, "pkg/", api=True) as host:
            status, data = api_request(host, "/b/read", b"{}")
            self.assertEqual((status, json.loads(data)), (200, "open"))
            self.assertEqual((self.root / "imports").read_text(), "x")
        self.write("pkg/a.py", "from .sub.db import start\ndef value():return 1")
        self.assertIn("imported twice", self.cli("serve", "pkg/", success=False))

    def test_conflicts_before_import(self):
        self.write("billing/__init__.py", "def invoices(kind,n):pass")
        self.write("billing/invoices.py", "def create(n):pass")
        self.assertIn("hides", self.cli("run", ".", "--preview", success=False))
        for second in ('"/u/{y}"', '"/v", operation_id="read"'):
            self.write(
                "one.py",
                'import hug\n@hug.get("/u/{x}", operation_id="read")\ndef a(x):pass',
            )
            self.write("two.py", f"import hug\n@hug.get({second})\ndef b(y):pass")
            err = self.cli("serve", ".", "--preview", success=False)
            self.assertIn("one.py", err)
            self.assertIn("two.py", err)

    def test_bare_precedence_and_scripts(self):
        self.write("tools.py", "def greet(name:str):return name")
        self.write("greet/app.py", "def call():return 3")
        self.assertIn("Bo", self.cli("run", "greet", "Bo"))
        self.assertIn("3", self.cli("run", "./greet", "app", "call"))
        self.write(
            "s.py",
            '# /// script\n# requires-python = ">=3.99"\n# ///\nopen("imported","w")\ndef go():return 1',
        )
        error = self.cli("run", ".", "s", "go", success=False)
        if importlib.util.find_spec("packaging"):
            self.assertIn("Script requires Python >=3.99", error)
        else:
            self.assertIn("Install the hug[scripts] extra", error)
        self.assertFalse((self.root / "imported").exists())

    def test_relative_and_mounted(self):
        self.write("src/pkg/_local.py", "VALUE=9")
        self.write(
            "src/pkg/work.py", "from ._local import VALUE\ndef read():return VALUE"
        )
        self.assertEqual(self.cli("run", ".", "pkg", "work", "read").strip(), "9")
        self.write(
            "src/pkg/groups.py",
            'import hug\ng=hug.Group("staff")\n@g.cli("list",aliases=["ls"])\ndef people():return "team"\n',
        )
        self.write(
            "src/pkg/__init__.py", "import hug\nfrom .groups import g\nhug.mount(g)"
        )
        self.assertEqual(self.cli("run", ".", "pkg", "staff", "ls").strip(), "team")

    def test_collision_and_rebinding(self):
        body = 'open("imported","w")\ndef call():return 1\n'
        self.write("a_b.py", body)
        other = self.write("a/b.py", body)
        err = self.cli("mcp", ".", success=False)
        for source in ("a_b.py", "a/b.py", "a_b_call"):
            self.assertIn(source, err)
        self.assertFalse((self.root / "imported").exists())
        other.unlink()
        self.write("a_b.py", 'def call():pass\ncall=lambda: open("called","w")')
        self.cli("run", ".", "a_b", "call", success=False)
        self.assertFalse((self.root / "called").exists())

    @unittest.skipUnless(importlib.util.find_spec("mcp"), "requires hug[mcp-sdk]")
    def test_stdio(self):
        from mcp import ClientSession, StdioServerParameters
        from mcp.client.stdio import stdio_client

        shutil.copytree(SHOP, self.root, dirs_exist_ok=True)
        preview = self.cli("mcp", ".", "--preview")

        async def check():
            params = StdioServerParameters(
                command=str(HUG), args=["mcp", "."], cwd=self.root
            )
            async with (
                asyncio.timeout(20),
                stdio_client(params) as streams,
                ClientSession(*streams) as client,
            ):
                await client.initialize()
                names = [t.name for t in (await client.list_tools()).tools]
                self.assertEqual(len(names), 5)
                for name in names:
                    self.assertIn(name, preview)
                reply = await client.call_tool(
                    "billing_invoices_create", {"amount": 50}
                )
                self.assertEqual(reply.structuredContent, {"result": 50})

        asyncio.run(check())

    @unittest.skipUnless(importlib.util.find_spec("mcp"), "requires hug[mcp-sdk]")
    def test_mixed_inputs(self):
        from mcp import ClientSession, StdioServerParameters
        from mcp.client.stdio import stdio_client

        self.write(
            "nested/hello.py",
            """from pathlib import Path
Path("imported").touch()
def greet(name):
    if name == "fail":
        raise ValueError("private application detail")
    return name
async def repeat(word, times: int):
    return word * times
""",
        )
        self.write("prices.py", "def double(n): return n * 2\n")
        self.write("prices.pyi", "def double(n: int) -> int: ...\n")
        self.write("typed.py", "def inc(n: int) -> int: return n + 1\n")
        preview = self.cli("mcp", ".", "--preview")
        self.assertIn("name: unannotated", preview)
        self.assertIn("hello.py:greet", self.cli("mcp", "greet", "--preview"))
        self.assertFalse((self.root / "imported").exists())
        for args in ((".", "nested", "hello", "greet"), ("nested/hello.py:greet",)):
            self.assertEqual(self.cli("run", *args, "007").strip(), "007")
        with server(self.root, ".", api=True) as host:
            status, data = api_request(host, "/nested/hello/greet", b'{"name":"007"}')
            self.assertEqual((status, json.loads(data)), (200, "007"))

        async def check():
            params = StdioServerParameters(
                command=str(HUG), args=["mcp", "."], cwd=self.root
            )
            async with (
                asyncio.timeout(25),
                stdio_client(params) as streams,
                ClientSession(*streams) as client,
            ):
                await client.initialize()
                tools = {
                    t.name: t.inputSchema["properties"]
                    for t in (await client.list_tools()).tools
                }
                self.assertEqual(
                    set(tools),
                    {
                        "nested_hello_greet",
                        "nested_hello_repeat",
                        "prices_double",
                        "typed_inc",
                    },
                )
                self.assertTrue(all(name in preview for name in tools))
                self.assertEqual(tools["nested_hello_greet"]["name"]["type"], "string")
                self.assertEqual(tools["prices_double"]["n"]["type"], "integer")
                for bad in (
                    {},
                    {"name": 7},
                    {"name": "fail"},
                    {"name": "a", "other": 0},
                ):
                    result = await client.call_tool("nested_hello_greet", bad)
                    self.assertTrue(result.isError, result)
                    self.assertNotIn("private application detail", str(result))
                for name, args, expected in (
                    ("nested_hello_greet", {"name": " 007 "}, " 007 "),
                    ("nested_hello_greet", {"name": ""}, ""),
                    ("nested_hello_repeat", {"word": "a", "times": 2}, "aa"),
                    ("prices_double", {"n": 4}, 8),
                    ("typed_inc", {"n": 3}, 4),
                ):
                    result = await client.call_tool(name, args)
                    self.assertEqual(
                        result.structuredContent, {"result": expected}, result
                    )

        asyncio.run(check())

    @unittest.skipUnless(importlib.util.find_spec("mcp"), "requires hug[mcp-sdk]")
    def test_bad_sibling(self):
        self.write("safe.py", "def greet(name): return name\n")
        self.write("bad.py", "def merge(*items): return items\n")
        preview = self.cli("mcp", ".", "--preview")
        self.assertIn("items: variadic", preview)
        for surface in ("run", "serve", "tui", "ui", "web"):
            self.assertIn("items: variadic", self.cli(surface, ".", "--preview"))
        reason = self.cli("mcp", ".", success=False)
        for part in ("bad.py", "merge", "items", "typed wrapper"):
            self.assertIn(part, reason)
        self.assertNotIn(
            "merge <-", self.cli("mcp", ".", "--preview", "--tool", "safe_greet")
        )
        for name in ("_actor", "request", "hug_user", "api_version", "password"):
            self.write("bad.py", f"def merge({name}): return 0\n")
            error = self.cli("mcp", ".", success=False)
            if name.startswith("_"):
                self.assertNotIn(name, error)
                self.assertIn("Private input: supply a default or provider", error)
            else:
                self.assertIn(name, error)

    @unittest.skipUnless(importlib.util.find_spec("mcp"), "requires hug[mcp-sdk]")
    def test_planning_errors(self):
        for definition, expected in (
            ("def f(password='private'): pass", "password: secret values"),
            (
                "from dataclasses import dataclass\n@dataclass\nclass P:\n    z: complex\ndef f(p: P): pass",
                "p.z: choose a supported",
            ),
            ("def f(x: int) -> complex: pass", "result: use a plain dataclass"),
            (
                "def _boom(): raise ValueError('private')\ndef f(x: '_boom()'): pass",
                "Check annotations",
            ),
        ):
            with self.subTest(expected=expected):
                self.write("sub/bad.py", definition + "\n")
                error = self.cli("mcp", ".", success=False)
                self.assertIn("sub/bad.py:f", error)
                self.assertIn(expected, error)
                self.assertNotIn("private", error)

    @unittest.skipUnless(importlib.util.find_spec("mcp"), "requires hug[mcp-sdk]")
    def test_rejected_stub_is_not_raw_text(self):
        self.write(
            "ops.py",
            'from pathlib import Path\ndef label(code):\n    Path("entered").touch()\n    return code\n',
        )
        for stub in (
            "def label(code: Unsupported): ...",
            "def label(value: int): ...",
            "def label(",
            "from typing import overload\n@overload\ndef label(code: int): ...\n@overload\ndef label(code: str): ...",
        ):
            with self.subTest(stub=stub):
                self.write("ops.pyi", stub)
                self.assertIn(
                    "incompatible declaration", self.cli("mcp", ".", "--preview")
                )
                for args in (
                    ("run", ".", "ops", "label", "007"),
                    ("mcp", "."),
                    ("serve", "."),
                    ("serve", "ops.py:label"),
                ):
                    self.assertIn(
                        "ops.py:label: code: unresolved stub",
                        self.cli(*args, success=False),
                    )
                self.assertFalse((self.root / "entered").exists())
        self.write("ops.pyi", "def label(code: int): ...")
        self.assertEqual(self.cli("run", ".", "ops", "label", "7").strip(), "7")

    @unittest.skipUnless(importlib.util.find_spec("mcp"), "requires hug[mcp-sdk]")
    def test_binding_diagnostics(self):
        for text, message in (
            ('raise ValueError("private canary")\ndef f(x): pass', "ValueError"),
            ("def f(password): pass", "password: secret values"),
            (
                "from enum import Enum\nclass Kind(Enum):\n    A = 1\ndef f(c: Kind): pass",
                "c: use an Enum with string values",
            ),
            ('def f(x: "Missing"): pass', "x: unresolved annotation"),
            (
                (
                    "from hug._signatures import _MissingAnnotation\n"
                    'def _hint(): raise _MissingAnnotation("private canary")\n'
                    'def f(x: "_hint()"): pass'
                ),
                "Check annotations",
            ),
        ):
            with self.subTest(text=text):
                self.write("sub/needs.py", text + "\n")
                error = self.cli("mcp", ".", success=False)
                self.assertIn("sub/needs.py", error)
                self.assertIn(message, error)
                self.assertNotIn("private canary", error)

    def test_no_eligible_host_does_not_preview_as_launchable(self):
        self.write(
            "sub/tools.py",
            """from pathlib import Path
Path("imported").touch()
def _change(fn):
    def other(replacement: str):
        Path("called").touch()
    return other

@_change
def quote(weight: int): return weight * 2
""",
        )
        for host, reason in (("serve", "No serve entries"), ("mcp", "No MCP tools")):
            for options in (("--preview",), ()):
                self.assertIn(reason, self.cli(host, ".", *options, success=False))
        self.assertIn(
            "No run entries", self.cli("run", ".", "--preview", success=False)
        )
        for host in ("ui", "web", "tui"):
            for options in (("--preview",), ()):
                self.assertIn(
                    f"No {host} entries", self.cli(host, ".", *options, success=False)
                )
        self.assertIn("unresolved decorator", self.cli("inspect", "sub/tools.py"))
        self.assertFalse((self.root / "imported").exists())
        self.assertFalse((self.root / "called").exists())

    def test_private_injection_startup_error(self):
        self.write(
            "decor.py",
            """import hug
class Actor: pass
def who() -> Actor: return Actor()
@hug.inject(_actor=who)
def bad(_actor: Actor, name): return name
""",
        )
        self.write("other.py", "def ok(): return 1")
        commands = [
            ("serve", "decor.py:bad"),
            ("serve", "."),
            ("run", ".", "decor", "bad", "x"),
        ]
        if importlib.util.find_spec("mcp"):
            commands.extend([("mcp", "."), ("mcp", "decor.py:bad")])
        for args in commands:
            with self.subTest(args=args):
                diagnostic = self.cli(*args, success=False)
                self.assertIn("decor.py", diagnostic)
                self.assertIn("bad", diagnostic)
                self.assertIn("private input", diagnostic)
                self.assertIn("public parameter", diagnostic)
                self.assertNotIn("_actor", diagnostic)

    @unittest.skipUnless(importlib.util.find_spec("mcp"), "requires hug[mcp-sdk]")
    def test_imported_declaration_names_the_helper(self):
        self.write("app.py", "import helper\ndef ok(x: int): return x")
        self.write(
            "_deco.py",
            """from functools import wraps
def logged(fn):
    @wraps(fn)
    def wrapper(*a, **kw): return fn(*a, **kw)
    return wrapper
""",
        )
        for name, label in (("_actor", "private input"), ("actr", "bad.actr")):
            self.write(
                "helper.py",
                f"""import hug
from _deco import logged
def who(): return 1
@hug.inject({name}=who)
@logged
def bad(actor: int): return actor
""",
            )
            for args in (
                ("run", ".", "app", "ok", "1"),
                ("serve", "."),
                ("mcp", "."),
                ("mcp", "app.py"),
            ):
                with self.subTest(name=name, args=args):
                    diagnostic = self.cli(*args, success=False)
                    self.assertIn("helper.py:4: bad", diagnostic)
                    self.assertIn(label, diagnostic)
                    self.assertNotIn("_actor", diagnostic)
        self.write(
            "helper.py",
            'from hug._composition import _InjectionError\nraise _InjectionError("private canary")',
        )
        for target in (".", "app.py"):
            self.assertNotIn("private canary", self.cli("mcp", target, success=False))

    def test_reload(self):
        for dev in (True, False):
            with (
                self.subTest(dev=dev),
                server(
                    self.root, ".", api=True, dev=dev, api_options=("--watch",)
                ) as host,
            ):

                def wait(path, expected):
                    deadline = time.monotonic() + 6
                    while time.monotonic() < deadline:
                        try:
                            status, data = api_request(host, path, b"{}")
                            if expected is None and status in (404, 503):
                                return
                            if status == 200 and json.loads(data) == expected:
                                return
                        except OSError:
                            pass
                        time.sleep(0.06)
                    self.fail(f"Did not observe {expected} at {path}")

                self.write("_amount.py", "value=1")
                body = "from _amount import value\ndef read():return value"
                entry = self.write("new.py", body)
                wait("/new/read", 1)
                self.write("_amount.py", "value=2")
                wait("/new/read", 2)
                entry.write_text("def broken(")
                wait("/new/read", None)
                entry.write_text(body)
                wait("/new/read", 2)
                entry = entry.rename(self.root / "moved.py")
                wait("/moved/read", 2)
                wait("/new/read", None)
                rule = self.write(".hugignore", "moved.py")
                wait("/moved/read", None)
                rule.unlink()
                wait("/moved/read", 2)
                config = self.write(
                    "pyproject.toml", '[tool.hug.discovery]\nexclude=["moved.py"]'
                )
                wait("/moved/read", None)
                config.unlink()
                wait("/moved/read", 2)
                entry.unlink()
                wait("/moved/read", None)
