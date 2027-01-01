"""The selected command and route share one public body contract."""

import json
import os
import subprocess
import sys
import unittest
from dataclasses import dataclass
from pathlib import Path

import hug
from test_runtime import HUG


@dataclass
class Item:
    sku: int
    cost: int
    _revision: str


@dataclass
class Problem:
    reason: str
    _trace: str


class CommandResponses(unittest.TestCase):
    def test_provider_diagnostic_names_the_private_binding(self):
        app = hug.Group()

        @app.cli("purge", provide={"_actor": lambda: "admin"})
        def purge(_actor: str) -> str:
            return _actor

        result = hug.CliRunner(app).invoke(["purge", "--help"])
        self.assertNotEqual(result.exit_code, 0)
        self.assertIn(
            "Provider _actor expects a positional request argument", result.stderr
        )

    def test_union_through_http_cli_and_cli_only_inclusion(self):
        items = hug.Group("items")
        calls = []

        @items.cli("show", output="json")
        @items.get("/{sku}", include=["sku"], responses={404: Problem})
        async def read(sku: int) -> Item | hug.Response[Problem]:
            calls.append(sku)
            if sku == 1:
                return Item(sku, 50, "private")
            return hug.Response(
                Problem("missing", "private"), status=404, headers={"X-ID": "private"}
            )

        commands = hug.Group()
        commands.include(items, http=False)
        self.assertEqual(hug.openapi(commands)["paths"], {})
        for app, path in ((items, []), (commands, ["items"])):
            runner = hug.CliRunner(app)
            for args in ([*path, "show", "--help"], ["--completion", "bash"]):
                result = runner.invoke(args, prog_name="inventory")
                self.assertEqual(result.exit_code, 0, result.stderr)
                self.assertIn("show", result.stdout)
        self.assertEqual(calls, [])
        with hug.TestClient(items) as client:
            for sku, status, body in (
                (1, 200, {"sku": 1}),
                (2, 404, {"reason": "missing"}),
            ):
                response = client.get(f"/{sku}")
                self.assertEqual(response.status_code, status)
                self.assertEqual(response.json(), body)
                for app, path in ((items, []), (commands, ["items"])):
                    result = hug.CliRunner(app).invoke([*path, "show", str(sku)])
                    self.assertEqual(result.exit_code, int(status == 404), result)
                    self.assertEqual(json.loads(result.stderr or result.stdout), body)
                    self.assertEqual(
                        result.stdout if status == 404 else result.stderr, ""
                    )
        self.assertEqual(calls, [1, 1, 1, 2, 2, 2])

    def test_unannotated_write_and_direct_call(self):
        app = hug.Group()
        writes = []

        @app.post("/add", status=201)
        @app.cli("add")
        def add(sku: int):
            writes.append(sku)
            return hug.Response(
                Item(sku, 50, "private"), headers={"Location": "/private"}
            )

        result = hug.CliRunner(app).invoke(["add", "3"])
        self.assertEqual(result.exit_code, 0, result)
        self.assertEqual(json.loads(result.stdout), {"sku": 3, "cost": 50})
        self.assertEqual(result.stderr, "")
        self.assertEqual(writes, [3])
        self.assertEqual(add(4).body._revision, "private")

    def test_formatter_and_guarantee_receive_only_projected_data(self):
        app = hug.Group()
        seen = []

        async def later():
            seen.append("unexpected background task")

        def format_item(value):
            seen.append(value)
            return str(value["sku"])

        @app.get("/read", status=503, include=["sku"])
        @app.cli("read", output=format_item)
        @hug.ensure(lambda result: result == {"sku": 2})
        def read() -> hug.Response[Item]:
            return hug.Response(Item(2, 30, "private"))

        @app.cli("ready")
        def ready() -> hug.Response[str]:
            return hug.Response("ok", background=later)

        runner = hug.CliRunner(app)
        error = runner.invoke(["read"])
        self.assertEqual((error.exit_code, error.stdout, error.stderr), (1, "", "2\n"))
        success = runner.invoke(["ready"])
        self.assertEqual((success.exit_code, success.stdout), (0, "ok\n"))
        self.assertEqual(seen, [{"sku": 2}])

    def test_invalid_body_and_denial_withhold_output(self):
        app = hug.Group()

        @app.cli("read")
        @app.get("/read", responses={404: Problem})
        def read(sku: int) -> hug.Response[Item]:
            if sku == 0:
                raise PermissionError("private")
            return hug.Response(Item(1, 10, "private"), status=404)

        for sku in ("0", "1"):
            result = hug.CliRunner(app).invoke(["read", sku])
            self.assertEqual(result.exit_code, 1, result)
            self.assertEqual(result.stdout, "")
            self.assertNotIn("private", result.stderr)
            self.assertNotIn("cost", result.stderr)

    def test_same_record_alternate_and_metadata_validation(self):
        app = hug.Group()

        @app.get("/item", include=["sku"], responses={202: Item})
        @app.cli("read")
        def read(sku: int) -> hug.Response[Item]:
            headers = {"X-Key": "private\nvalue"} if sku == 0 else {}
            return hug.Response(Item(sku, 50, "private"), status=202, headers=headers)

        runner = hug.CliRunner(app)
        result = runner.invoke(["read", "3"])
        self.assertEqual(result.exit_code, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout), {"sku": 3})
        invalid = runner.invoke(["read", "0"])
        self.assertEqual((invalid.exit_code, invalid.stdout), (1, ""))
        self.assertNotIn("private", invalid.stderr)

    def test_download_refused_at_planning(self):
        app = hug.Group()
        calls = []

        @app.get("/download")
        @app.cli("download")
        def download() -> hug.FileResponse:
            calls.append(1)
            return hug.FileResponse("private")

        result = hug.CliRunner(app).invoke(["download"])
        self.assertEqual(result.exit_code, 2, result)
        self.assertIn("downloads", result.stderr)
        self.assertEqual(calls, [])

    def test_incompatible_selections_refused_before_execution(self):
        app = hug.Group()
        calls = []

        @app.get("/full")
        @app.cli("read")
        @app.get("/small", include=["sku"])
        def read() -> hug.Response[Item]:
            calls.append(1)
            return hug.Response(Item(1, 10, "private"))

        result = hug.CliRunner(app).invoke(["read"])
        self.assertEqual(result.exit_code, 2)
        self.assertIn("conflicting HTTP response contracts", result.stderr)
        self.assertEqual(calls, [])

    def test_plain_result_keeps_independent_cli_selection(self):
        for multiple in (False, True):
            app = hug.Group()

            @app.cli("read", output="json")
            @app.get("/small", include=["sku"])
            def read() -> Item:
                return Item(1, 50, "private")

            if multiple:
                app.get("/full")(read)
                app.post("/stock")(read)
                app.put("/stock", status=201)(read)
            result = hug.CliRunner(app).invoke(["read"])
            self.assertEqual(result.exit_code, 0, result)
            self.assertEqual(json.loads(result.stdout), {"sku": 1, "cost": 50})
            with hug.TestClient(app) as client:
                self.assertEqual(client.get("/small").json(), {"sku": 1})

    def test_route_provider_requires_an_explicit_command_provider(self):
        calls = []
        for command_first in (True, False):
            app = hug.Group()

            def purge(n: int, *, _actor=None) -> str:
                calls.append(n)
                return str(_actor)

            route = app.delete("/u/{n}", provide={"_actor": lambda request: "web"})
            command = app.cli("purge")
            if command_first:
                route(command(purge))
            else:
                command(route(purge))
            selected = hug.Group()
            selected.include(app, http=False)
            for target in (app, selected):
                result = hug.CliRunner(target).invoke(["purge", "3"])
                self.assertEqual(result.exit_code, 2, result)
                self.assertIn("CLI provide=", result.stderr)
                self.assertEqual(calls, [])

    def test_module_providers_and_plain_command_output(self):
        with hug.CliRunner(hug.Group()).isolated_filesystem() as directory:

            def run(*args):
                return subprocess.run(
                    [HUG, *args],
                    env=dict(os.environ, HUG_PYTHON=sys.executable),
                    capture_output=True,
                    text=True,
                    timeout=10,
                    check=False,
                )

            source = """
from dataclasses import dataclass
from pathlib import Path
import hug
@dataclass
class Item:
    sku: int
    cost: int
    _editor: str
def deny(request):
    raise PermissionError
def local(request):
    return "local"
@hug.get("/small", include=["sku"], provide={"_actor":deny})
@hug.get("/full", provide={"_actor":deny})
@hug.cli("read", output="json")
def read(*, _actor=None) -> Item:
    Path("called").write_text(str(_actor))
    return Item(1, 50, str(_actor))
"""
            path = directory / "read.py"
            path.write_text(source)
            checked = run("check", "--runtime", "read.py")
            self.assertNotEqual(checked.returncode, 0, checked)
            self.assertIn("CLI provide=", checked.stderr + checked.stdout)
            self.assertNotEqual(run("run", "read.py", "read").returncode, 0)
            self.assertFalse(Path("called").exists())
            path.write_text(
                source.replace(
                    'output="json"', 'output="json",provide={"_actor":local}'
                )
            )
            result = run("run", "read.py", "read")
            self.assertEqual(result.returncode, 0, result)
            self.assertEqual(json.loads(result.stdout), {"sku": 1, "cost": 50})
            self.assertEqual(Path("called").read_text(), "local")

    def test_installed_inspection_and_dispatch(self):
        with hug.CliRunner(hug.Group()).isolated_filesystem() as directory:
            (directory / "inventory.py").write_text("""
from dataclasses import dataclass
from pathlib import Path
import hug

@dataclass
class Problem:
    reason: str
    _trace: str

items = hug.Group("items")
@items.cli("show")
@items.get("/{sku}", responses={404: Problem})
@hug.cli("lookup")
@hug.get("/lookup/{sku}", responses={404: Problem})
def read(sku: int) -> hug.Response[int] | hug.Response[Problem]:
    Path("called").touch()
    if sku == 1:
        return hug.Response(sku)
    return hug.Response(Problem("missing", "private"), status=404)
hug.mount(items)
""")

            def run(*args):
                return subprocess.run(
                    [HUG, *args],
                    env=dict(os.environ, HUG_PYTHON=sys.executable),
                    capture_output=True,
                    text=True,
                    timeout=10,
                    check=False,
                )

            for action in ("inspect", "check"):
                result = run(action, "--runtime", "inventory.py")
                self.assertEqual(result.returncode, 0, result)
            self.assertFalse(Path("called").exists())
            for command in (["lookup"], ["items", "show"]):
                args = ["run", "inventory.py", *command]
                self.assertEqual(run(*args, "--help").returncode, 0)
                success = run(*args, "1")
                self.assertEqual((success.returncode, success.stdout), (0, "1\n"))
                error = run(*args, "2")
                self.assertEqual((error.returncode, error.stdout), (1, ""), error)
                self.assertEqual(json.loads(error.stderr), {"reason": "missing"})
