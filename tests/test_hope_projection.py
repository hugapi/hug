"""Check owner lifetimes, replay, local previews and public results."""

import asyncio
import inspect
import json
import sys
import tempfile
import unittest
from dataclasses import dataclass
from importlib.util import find_spec
from pathlib import Path
from typing import Any


@dataclass
class ShippingLabel:
    token: str
    _internal: str


@unittest.skipUnless(
    find_spec("hug") and find_spec("hug._objects"),
    "requires installed Hug object sessions",
)
class SessionProjection(unittest.TestCase):
    def test_live_references_have_no_public_result_shape(self):
        from hug._objects import Ref
        from hug._projection import ProjectionError, compile_result

        marker = "fictional-reference"
        ref = Ref(marker)
        for annotation, value in (
            (inspect.Signature.empty, ref),
            (Any, {"items": [ref]}),
            (Ref, ref),
            (list[Ref], [ref]),
        ):
            with self.subTest(annotation=annotation):
                with self.assertRaises(ProjectionError) as error:
                    compile_result(annotation)(value)
                self.assertNotIn(marker, str(error.exception))

    def test_ordinary_application_field_names_are_unchanged(self):
        from hug._projection import compile_result

        label = ShippingLabel("parcel-81", "private")
        for annotation in (inspect.Signature.empty, ShippingLabel):
            with self.subTest(annotation=annotation):
                self.assertEqual(
                    compile_result(annotation)(label), {"token": "parcel-81"}
                )


APP = """from pathlib import Path
from hug._objects import Ref

class Preview:
    def __repr__(self):
        Path("hook").touch()
        return "fictional-reference"

    @property
    def name(self):
        Path("hook").touch()
        return "fictional-reference"

def selected(kind: str):
    with Path("calls").open("a") as log:
        print(kind, file=log)
    if kind == "reference":
        return {"items": [Ref("fictional-reference")]}
    if kind == "preview":
        return Preview()
    return {"name": kind, "_hidden": "fictional-reference"}
"""


@unittest.skipUnless(
    find_spec("hug") and find_spec("hug._objects"),
    "requires installed Hug object sessions",
)
class PublicTransports(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        (self.root / "tools.py").write_text(APP)

    def check_calls(self):
        self.assertEqual(
            (self.root / "calls").read_text().splitlines(),
            ["reference", "preview", "parcel"],
        )
        self.assertFalse((self.root / "hook").exists())

    def test_selected_http_result_never_publishes_a_reference_or_calls_a_hook(self):
        from test_runtime import api_request, server

        with server(self.root, "tools.py:selected", api=True) as host:
            for kind in ("reference", "preview"):
                status, body = api_request(
                    host, "/selected", json.dumps({"kind": kind})
                )
                self.assertEqual(status, 500, body)
                self.assertNotIn(b"fictional-reference", body)
            status, body = api_request(host, "/selected", '{"kind":"parcel"}')
            self.assertEqual(status, 200, body)
            self.assertEqual(json.loads(body), {"name": "parcel"})
        self.check_calls()

    @unittest.skipUnless(find_spec("mcp"), "requires installed MCP SDK")
    def test_selected_mcp_result_never_publishes_a_reference_or_calls_a_hook(self):
        from mcp import ClientSession, StdioServerParameters
        from mcp.client.stdio import stdio_client

        async def exercise():
            server = StdioServerParameters(
                command=sys.executable,
                args=["-I", "-m", "hug._mcp", "tools.py:selected"],
                cwd=self.root,
            )
            async with (
                asyncio.timeout(25),
                stdio_client(server) as streams,
                ClientSession(*streams) as client,
            ):
                await client.initialize()
                self.assertEqual(
                    [tool.name for tool in (await client.list_tools()).tools],
                    ["selected"],
                )
                for kind in ("reference", "preview"):
                    reply = await client.call_tool("selected", {"kind": kind})
                    self.assertTrue(reply.isError, reply)
                    self.assertNotIn("fictional-reference", str(reply))
                reply = await client.call_tool("selected", {"kind": "parcel"})
                self.assertFalse(reply.isError, reply)
                self.assertEqual(
                    reply.structuredContent, {"result": {"name": "parcel"}}
                )

        asyncio.run(exercise())
        self.check_calls()


@unittest.skipUnless(
    find_spec("hug") and find_spec("hug._objects"),
    "requires installed Hug object sessions",
)
class OwnerBoundaries(unittest.TestCase):
    def test_only_durable_keys_survive_reset_and_reopen(self):
        from hug._objects import ObjectSession, Ref

        from hug import store
        from test_store_links import Project, tables

        folder = self.enterContext(tempfile.TemporaryDirectory())
        path = Path(folder) / "workshop.sqlite3"
        projects, entries, entry = tables(store.sqlite(path))
        key = projects.add(Project("Maple", "Sam"))
        session = ObjectSession()
        token = session.call("builtins", "int", [key], {}, approval="once")
        self.assertEqual(session.value(token), key)
        for value in (token, Ref(token)):
            with self.assertRaises(ValueError) as failure:
                entries.add(entry(value, "Sam"))
            self.assertNotIn(token, str(failure.exception))
        self.assertEqual(entries.count(), 0)
        child = entries.add(entry(key, "Sam"))
        previous = entries.get(child)
        session.reset()
        with self.assertRaises(ValueError):
            session.value(token)
        reopened, restored, _ = tables(store.sqlite(path))
        self.assertEqual(reopened.get(key).record.title, "Maple")
        self.assertEqual(restored.get(child).revision, previous.revision)
        self.assertEqual(restored.get(child).record.project, key)

    def test_worker_death_neither_retries_nor_restores_a_grant(self):
        from hug._workspace import Workspace

        worker = Workspace()
        self.addCleanup(worker.close)
        call = {
            "op": "call",
            "module": "datetime",
            "name": "date",
            "args": [2028, 2, 29],
        }
        first = worker.request(call | {"approval": "session"})
        self.assertTrue(first["ok"], first)
        token = first["result"]["token"]
        process, _ = worker._worker
        process.kill()
        process.wait(timeout=5)
        failed = worker.request(call)
        self.assertFalse(failed["ok"])
        self.assertIn("Nothing was retried", failed["error"])
        self.assertEqual(worker.request({"op": "list"})["objects"], [])
        self.assertFalse(worker.request({"op": "inspect", "token": token})["ok"])
        self.assertFalse(worker.request(call)["ok"])
        second = worker.request(call | {"approval": "once"})
        self.assertTrue(second["ok"], second)
        self.assertNotEqual(second["result"]["token"], token)

    def test_export_alias_after_release_runs_without_hug(self):
        import subprocess

        from hug._objects import ObjectSession, Ref

        session = ObjectSession()
        original = session.call(
            "collections",
            "Counter",
            [["red", "blue"]],
            {},
            approval="once",
            label="counts",
        )
        alias = session.call(
            "operator",
            "getitem",
            [[Ref(original)], 0],
            {},
            approval="once",
            label="alias",
        )
        session.invoke(
            original, "update", [["red"]], {}, approval="once", label="changed"
        )
        session.release(original)
        session.invoke(alias, "most_common", [1], {}, approval="once", label="top")
        source = session.source()
        session.reset()
        check = """
assert alias is counts and changed is None
assert top == [('red', 2)] and alias['blue'] == 1
"""
        subprocess.run(
            [sys.executable, "-IS", "-c", source + check], check=True, timeout=5
        )


@unittest.skipUnless(
    find_spec("hug") and find_spec("hug._table_proof"),
    "requires installed Hug table previews",
)
class LedgerProjection(unittest.TestCase):
    def setUp(self):
        import shutil

        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.checkout = Path(__file__).resolve().parents[1]
        source = self.checkout / "examples/data_explorer"
        for name in ("explorer.py", "explorer.selection.hug.json"):
            shutil.copyfile(source / name, self.root / name)

    def test_private_preview_does_not_change_the_return_or_export(self):
        import runpy

        from hug import InputError, _table_proof

        load = runpy.run_path(str(self.root / "explorer.py"))["open_csv"]
        rows = b"studio,item,units,price\nCedar,Mug,11,14\nLinden,Mug,8,12\n"
        fields = {"columns": "Revenue", "adjustment": -2, "reverse": True}
        plain = load(rows, **fields)
        with _table_proof.capture_table() as records:
            self.assertEqual(load(rows, **fields), plain)
        self.assertEqual(records["columns"], ["studio", "item", "sales"])
        self.assertEqual(
            records["rows"], [["Linden", "Mug", "80"], ["Cedar", "Mug", "132"]]
        )
        self.assertIn("$212", plain)
        self.assertIn("argv[1]", plain)
        self.assertNotIn("11,14", plain)
        for invalid in (rows + b"Private,Mug,no,2", b"\xff", b"item,password\n"):
            with (
                _table_proof.capture_table() as preview,
                self.assertRaises(InputError) as error,
            ):
                load(invalid, export=True)
            self.assertEqual(error.exception.field, "data")
            self.assertFalse(preview)
        self.assertFalse((self.root / "selection.csv").exists())

    def test_structured_ledger_through_all_selected_adapters(self):
        import runpy

        from test_fixture_sessions import ALL

        if not ALL:
            self.skipTest("requires curses, Flutter and MCP")
        drill = runpy.run_path(str(self.checkout / "benchmarks/ecosystem/postcards.py"))
        target = "explorer.py:selection"
        plan = drill["check"](self.root, target, "--plan")
        self.assertTrue(drill["planned"](plan, "example"), plan)
        observed = drill["check"](self.root, target)
        self.assertTrue(
            drill["matches"](observed, plan["report"]["revision"]), observed
        )
        self.assertFalse((self.root / "selection.csv").exists())
