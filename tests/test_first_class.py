"""Public HTTP and command tests against the shared inventory example."""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from http.client import HTTPConnection
from pathlib import Path
from types import ModuleType
from unittest.mock import patch

from hug._registry import bindings

import hug
from test_runtime import HUG, server

ROOT = Path(__file__).resolve().parents[1] / "examples" / "inventory"


class Inventory(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.dict(sys.modules))
        self.enterContext(patch.object(sys, "path", [str(ROOT), *sys.path]))
        import inventory
        from inventory.items import identify, stockroom

        self.app = inventory.app
        self.actor = identify
        stockroom.clear()

    def test_public_schema(self):
        schema = hug.openapi(self.app)
        methods = schema["paths"]["/items/{sku}"]
        self.assertEqual(set(methods), {"get", "put", "delete"})
        self.assertEqual(methods["put"]["security"], [{"Demo": []}])
        self.assertIn("Location", methods["put"]["responses"]["201"]["headers"])
        self.assertNotIn("content", methods["delete"]["responses"]["204"])
        self.assertNotIn("_editor", json.dumps(schema))
        self.assertNotIn("_actor", json.dumps(schema))

    def test_isolated_override(self):
        with (
            hug.TestClient(
                self.app, overrides={self.actor: lambda request: "Lin"}
            ) as first,
            hug.TestClient(self.app) as other,
        ):
            response = first.put("/items/8", json={"stock": 3})
            self.assertEqual(response.status_code, 201)
            self.assertEqual(response.headers["Location"], "/items/8")
            self.assertEqual(response.json(), {"sku": 8, "stock": 3})
            self.assertEqual(other.get("/items/8").status_code, 403)
            self.assertEqual(first.get("/items/8").status_code, 200)
            self.assertEqual(first.delete("/items/8").content, b"")
            self.assertEqual(first.get("/items/8").status_code, 404)

    def test_socket_parity(self):
        auth = {"Authorization": "Bearer demo"}
        with (
            server(ROOT, "app.py", dev=True) as host,
            hug.TestClient(self.app) as client,
        ):
            for verb, data, headers, expected in [
                ("GET", None, {}, 403),
                ("PUT", {"stock": 5}, auth, 201),
                ("PUT", {"stock": -1}, auth, 400),
                ("GET", None, auth, 200),
                ("PUT", {"stock": 9}, auth, 200),
                ("OPTIONS", None, auth, 405),
                ("DELETE", None, auth, 204),
                ("GET", None, auth, 404),
            ]:
                with self.subTest(verb=verb, expected=expected):
                    path = "/items/7"
                    body = None if data is None else json.dumps(data)
                    fields = {**headers, "Content-Type": "application/json"}
                    local = client.request(verb, path, headers=fields, content=body)
                    conn = HTTPConnection(host, timeout=5)
                    try:
                        conn.request(verb, path, body, fields)
                        wire = conn.getresponse()
                        self.assertEqual(wire.status, expected)
                        self.assertEqual(local.status_code, wire.status)
                        self.assertEqual(local.content, wire.read())
                        self.assertEqual(
                            local.headers.get("Location"), wire.getheader("Location")
                        )
                        self.assertNotIn(b"_editor", local.content)
                    finally:
                        conn.close()

    def test_shared_response_in_both_directions(self):
        runner = hug.CliRunner(self.app)
        headers = {"Authorization": "Bearer demo"}
        with hug.TestClient(self.app) as client:
            added = runner.invoke(["items", "set", "7", "3"])
            self.assertEqual(added.exit_code, 0, added.stderr)
            self.assertEqual(json.loads(added.stdout), {"sku": 7, "stock": 3})
            self.assertEqual(client.get("/items/7").status_code, 403)
            read = client.get("/items/7", headers=headers)
            self.assertEqual(read.json(), json.loads(added.stdout))
            changed = client.put("/items/7", headers=headers, json={"stock": 5})
            shown = runner.invoke(["items", "show", "7"])
            self.assertEqual(shown.exit_code, 0, shown.stderr)
            self.assertEqual(json.loads(shown.stdout), changed.json())
            self.assertEqual(changed.json(), {"sku": 7, "stock": 5})

    def test_named_entry(self):
        runner = hug.CliRunner(self.app)
        for args, code in [
            (["users", "list", "-s", "active"], 0),
            (["users", "ls", "--status", "inactive"], 0),
            (["users", "list", "--unknown"], 2),
        ]:
            result = runner.invoke(args)
            self.assertEqual(result.exit_code, code)
            with tempfile.TemporaryDirectory() as cwd:
                process = subprocess.run(
                    [
                        sys.executable,
                        "-c",
                        "from inventory import main; raise SystemExit(main())",
                        *args,
                    ],
                    env=dict(os.environ, PYTHONPATH=str(ROOT)),
                    cwd=cwd,
                    capture_output=True,
                    text=True,
                    timeout=10,
                    check=False,
                )
            self.assertEqual(process.returncode, code)
            self.assertEqual(process.stdout, result.stdout)
            self.assertEqual(process.stderr, result.stderr)
        self.assertEqual(
            json.loads(runner.invoke(["users", "list", "-s", "active"]).stdout), ["Ada"]
        )

    def test_review(self):
        result = subprocess.run(
            [HUG, "inspect", "--runtime", "app.py"],
            cwd=ROOT,
            env=dict(os.environ, HUG_PYTHON=sys.executable),
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("PUT /items/{sku}", result.stdout)
        self.assertIn("CLI users list", result.stdout)
        self.assertNotIn("_editor", result.stdout)


class Client(unittest.TestCase):
    def test_query_encodes_booleans_and_omits_none(self):
        app = hug.Group()

        @app.get("/search")
        def search(active: bool, limit: int = 10):
            return [active, limit]

        with hug.TestClient(app) as client:
            for flag in (True, False):
                response = client.get("/search", params={"active": flag, "limit": None})
                self.assertEqual(response.json(), [flag, 10])
            self.assertEqual(
                client.get(
                    "/search", params=[("active", False), ("active", True)]
                ).status_code,
                400,
            )

    def test_media_declaration(self):
        app = hug.Group()

        @app.get("/note", media_type="text/plain; charset=utf-8")
        def note() -> str:
            return "ready"

        @app.get("/wrong", media_type="text/plain")
        def wrong() -> str:
            return hug.Response("wrong", media_type="application/json")

        with hug.TestClient(app) as client:
            response = client.get("/note")
            self.assertEqual(response.content, b"ready")
            self.assertEqual(
                response.headers["content-type"], "text/plain; charset=utf-8"
            )
            self.assertEqual(client.get("/wrong").status_code, 500)
        response = hug.openapi(app)["paths"]["/note"]["get"]["responses"]["200"]
        self.assertEqual(list(response["content"]), ["text/plain"])
        with self.assertRaisesRegex(TypeError, "Unknown HTTP"):
            app.get("/bad", stats=201)
        with self.assertRaises(ValueError):
            app.get("/bad", status=204, media_type="text/plain")

    def test_lifecycle_and_failures(self):
        events = []
        module = ModuleType("demo")
        app = hug.Group(docs=False)

        def lifespan():
            events.append("start")
            try:
                yield
            finally:
                events.append("stop")

        @app.get("/broken")
        def broken():
            raise RuntimeError("private details")

        module.__hug_lifespans__ = [lifespan]
        module.__hug_bindings__ = list(bindings(app))
        with hug.TestClient(module) as client:
            self.assertEqual(events, ["start"])
            response = client.get("/broken")
            self.assertEqual(response.status_code, 500)
            self.assertNotIn("private details", response.text)
            with self.assertRaises(ValueError):
                client.get("https://invalid.example/")
        self.assertEqual(events, ["start", "stop"])


class MountedCommands(unittest.TestCase):
    def test_worker_applies_callbacks_aliases_options_and_provider_scope(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "app.py").write_text("""
from pathlib import Path
from typing import Annotated
import hug

def gate():
    if not Path("allow").exists():
        raise PermissionError

@hug.provider(scope="application")
def database():
    return "db"

users = hug.Group("users", callback=gate)

@users.cli("show", aliases=["ls"], provide={"_db":database})
def show(*, status: Annotated[str, hug.Option("-s", env="INVENTORY_STATUS")], _db) -> str:
    Path("called").touch()
    return _db + ":" + status

hug.mount(users)
""")

            def run(*args):
                return subprocess.run(
                    [HUG, "run", "app.py", *args],
                    cwd=root,
                    env=dict(
                        os.environ, HUG_PYTHON=sys.executable, INVENTORY_STATUS="active"
                    ),
                    capture_output=True,
                    text=True,
                    timeout=10,
                    check=False,
                )

            for args in [
                ("users", "show"),
                ("users show",),
                ("users", "ls", "-s", "all"),
            ]:
                result = run(*args)
                self.assertEqual(result.returncode, 1, result)
                self.assertIn("Permission denied", result.stderr)
                self.assertFalse((root / "called").exists())
            (root / "allow").touch()
            self.assertEqual(run("users", "ls").stdout.strip(), "db:active")
            self.assertEqual(run("users", "show", "-s", "all").stdout.strip(), "db:all")
