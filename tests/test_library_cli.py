"""End-to-end calls in a disposable environment with real package files."""

import asyncio
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
import venv
from pathlib import Path
from unittest.mock import patch

import hug
from test_runtime import HUG, api_request, server


@unittest.skipUnless(os.name == "posix", "uses a symlinked disposable installation")
class LibraryCommand(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(temp.cleanup)
        cls.root = Path(temp.name)
        prefix = cls.root / "venv"
        venv.EnvBuilder(with_pip=False, symlinks=True).create(prefix)
        cls.python = prefix / "bin/python"
        version = f"python{sys.version_info.major}.{sys.version_info.minor}"
        cls.site = prefix / "lib" / version / "site-packages"
        cls.site.mkdir(exist_ok=True, parents=True)
        (cls.site / "hug").symlink_to(
            Path(hug.__file__).parent, target_is_directory=True
        )
        (cls.site / "samplekit").mkdir()
        (cls.site / "samplekit/__init__.py").write_text(
            "from .parts import scale as twice, greet, identify, Counter, fail, join\n"
            "from pathlib import Path\nPath('imported').touch()\nprint('package output')\n"
        )
        (cls.site / "samplekit/parts.py").write_text(
            "from functools import lru_cache\nfrom typing import Literal\n"
            "@lru_cache\ndef scale(x: int, /, *, factor: int=2): return x * factor\n"
            "async def greet(text: str): return text.upper()\n"
            "def identify(x: Literal['red','green']): return x\n"
            "def join(*args, **kwargs): return [args, kwargs]\n"
            "def fail(x: str): raise RuntimeError(x)\n"
            "class Counter:\n"
            "    def __init__(self, n: int): self.n = n\n"
            "    def add(self, x: int): return self.n + x\n"
            "    @staticmethod\n    def zero(): return 0\n"
            "    @classmethod\n    def name(cls): return cls.__name__\n"
        )
        (cls.site / "marker.pth").write_text(
            "import pathlib; pathlib.Path('site-ran').touch()\n"
        )

    def setUp(self):
        temp = tempfile.TemporaryDirectory(dir=self.root)
        self.addCleanup(temp.cleanup)
        self.cwd = Path(temp.name)

    def cli(self, *args, status=0):
        env = dict(os.environ, HUG_PYTHON=str(self.python), HUG_STUB_PATH="")
        result = subprocess.run(
            [HUG, *args],
            cwd=self.cwd,
            check=False,
            env=env,
            capture_output=True,
            text=True,
            timeout=15,
        )
        self.assertEqual(result.returncode, status, result)
        return result.stderr if status else result.stdout

    def test_distribution_to_public_child_is_inert(self):
        info = self.site / "example_tools-1.dist-info"
        info.mkdir()
        self.addCleanup(shutil.rmtree, info)
        (info / "METADATA").write_text("Name: Example-Tools\n")
        (info / "RECORD").write_text(
            'samplekit/__init__.py,,\n"samplekit/parts.py",,\n'
            "../outside.py,,\n_private.py,,\nmissing.py,,\n"
        )
        listing = json.loads(self.cli("library", "--installed", "--json"))
        self.assertEqual(listing["version"], 2)
        self.assertIn(
            {"name": "Example-Tools", "roots": ["samplekit"]},
            listing["distributions"],
        )
        (info / "RECORD").unlink()
        (info / "top_level.txt").write_text("samplekit\n_private\n../escape\n")
        for query in ("example_tools", "SAMPLEKIT"):
            self.assertIn(
                "Example-Tools · hug library samplekit",
                self.cli("library", "--installed", query),
            )
        self.assertIn("hug library samplekit.parts", self.cli("library", "samplekit"))
        package = json.loads(self.cli("library", "samplekit", "--json"))
        self.assertEqual(package["version"], 2)
        self.assertEqual(package["children"], ["samplekit.parts"])
        child = json.loads(self.cli("library", package["children"][0], "--json"))
        self.assertIn("scale", {symbol["name"] for symbol in child["symbols"]})
        self.assertEqual(child["children"], [])
        for flag in ("--trust-library", "--source-only", "--search", "--inspect"):
            self.cli("library", "--installed", flag, status=2)
        (self.cwd / "samplekit.py").touch()
        self.assertNotIn("hug library samplekit", self.cli("library", "--installed"))
        self.assertFalse((self.cwd / "imported").exists())
        self.assertFalse((self.cwd / "site-ran").exists())

    def test_children_stop_at_one_public_level(self):
        tools = self.site / "samplekit/tools"
        tools.mkdir()
        self.addCleanup(shutil.rmtree, tools)
        (tools / "__init__.py").write_text("raise AssertionError")
        (tools / "nested.py").write_text("raise AssertionError")
        (tools / "_private.py").write_text("raise AssertionError")
        (tools / "linked.py").symlink_to(tools / "nested.py")
        parent = json.loads(self.cli("library", "samplekit", "--json"))
        self.assertEqual(parent["children"], ["samplekit.parts", "samplekit.tools"])
        child = json.loads(self.cli("library", "samplekit.tools", "--json"))
        self.assertEqual(child["children"], ["samplekit.tools.nested"])
        self.assertFalse((self.cwd / "imported").exists())

    def test_plain_virtual_environment_explains_missing_hug(self):
        prefix = self.cwd / "plain"
        venv.EnvBuilder(with_pip=False, symlinks=True).create(prefix)
        env = dict(os.environ, VIRTUAL_ENV=str(prefix))
        env.pop("HUG_PYTHON", None)
        for name in ("--installed", "samplekit"):
            result = subprocess.run(
                [HUG, "library", name],
                check=False,
                cwd=self.cwd,
                env=env,
                capture_output=True,
                text=True,
                timeout=15,
            )
            self.assertEqual(result.returncode, 2)
            self.assertIn("HUG_PYTHON", result.stderr)
            self.assertNotIn("Traceback", result.stderr)

    def measurement(self):
        source = self.site / "measurekit.py"
        source.write_text("def measure(unit: str | None = 'kg'): return [unit]\n")
        return source

    def test_empty_and_null_options_are_explicit(self):
        diff = ("run", "difflib.unified_diff", '["a"]', '["b"]', "--json")
        self.assertEqual(json.loads(self.cli(*diff))["result"][0], "--- \n")
        self.assertEqual(
            json.loads(self.cli(*diff, "--lineterm="))["result"][0], "--- "
        )
        self.measurement()
        for options, expected in (
            ([], "kg"),
            (["--unit="], ""),
            (["--unit=null"], "null"),
            (["--null-unit"], None),
        ):
            reply = self.cli(
                "run", "measurekit.measure", *options, "--trust-library", "--json"
            )
            self.assertEqual(json.loads(reply)["result"], [expected])
        self.cli(
            "run",
            "measurekit.measure",
            "--trust-library",
            "--unit=",
            "--null-unit",
            status=2,
        )
        self.cli("run", "samplekit.greet", "--trust-library", "--null-text", status=2)
        self.assertFalse((self.cwd / "imported").exists())

    def test_literal_null_prefix_consumes_a_grant_looking_value(self):
        (self.site / "nullkit.py").write_text(
            "from pathlib import Path\nPath('imported').touch()\n"
            "def show(null_unit: str = 'kg'): return null_unit\n"
        )
        self.cli("run", "nullkit.show", "--null-unit", "--trust-library", status=2)
        self.assertFalse((self.cwd / "imported").exists())
        self.assertEqual(
            self.cli(
                "run", "nullkit.show", "--trust-library", "--null-unit", "g"
            ).strip(),
            "g",
        )

    def test_changed_declaration_without_fields(self):
        source = self.site / "zerokit.py"
        source.write_text("def read(): return 1\n")
        with (
            patch.object(sys, "executable", str(self.python)),
            server(
                self.cwd,
                "zerokit.read",
                api=True,
                api_options=["--expose-library", "--trust-library"],
            ) as host,
        ):
            source.write_text("def read(): return 2\n")
            status, result = api_request(host, "/read", "{}")
            self.assertEqual(status, 400, result)
            self.assertEqual(json.loads(result)["errors"][0]["code"], "library_changed")

    def test_http_presence_and_changed_declaration(self):
        source = self.measurement()
        with (
            patch.object(sys, "executable", str(self.python)),
            server(
                self.cwd,
                "measurekit.measure",
                api=True,
                api_options=["--expose-library", "--trust-library"],
            ) as host,
        ):
            for body, expected in [
                ("{}", "kg"),
                ('{"unit":""}', ""),
                ('{"unit":null}', None),
                ('{"unit":"null"}', "null"),
            ]:
                status, result = api_request(host, "/measure", body)
                self.assertEqual(status, 200, result)
                self.assertEqual(json.loads(result), [expected])
            source.write_text("def measure(secret): raise AssertionError('private')\n")
            status, result = api_request(host, "/measure", "{}")
            self.assertEqual(status, 400, result)
            self.assertIn(b"changed", result)
            self.assertIn(b"Review", result)
            self.assertNotIn(b"private", result)
            self.assertNotIn(str(source).encode(), result)

    @unittest.skipUnless(importlib.util.find_spec("mcp"), "needs hug[mcp]")
    def test_mcp_presence_and_changed_declaration(self):
        from mcp import ClientSession, StdioServerParameters
        from mcp.client.stdio import stdio_client

        source = self.measurement()
        for entry in Path(hug.__file__).parent.parent.iterdir():
            if entry.name != "hug" and (entry.is_dir() or entry.suffix == ".py"):
                link = self.site / entry.name
                link.symlink_to(entry, target_is_directory=entry.is_dir())
                self.addCleanup(link.unlink)

        async def exercise():
            params = StdioServerParameters(
                command=str(HUG),
                args=[
                    "mcp",
                    "measurekit.measure",
                    "--expose-library",
                    "--trust-library",
                ],
                cwd=self.cwd,
                env={"HUG_PYTHON": str(self.python)},
            )
            async with (
                asyncio.timeout(20),
                stdio_client(params) as streams,
                ClientSession(*streams) as client,
            ):
                await client.initialize()
                for inputs, expected in [
                    ({}, "kg"),
                    ({"unit": ""}, ""),
                    ({"unit": None}, None),
                ]:
                    reply = await client.call_tool("measure", inputs)
                    self.assertEqual(
                        reply.structuredContent, {"result": [expected]}, reply
                    )
                source.write_text(
                    "def measure(secret): raise AssertionError('private')\n"
                )
                reply = await client.call_tool("measure", {})
                self.assertTrue(reply.isError)
                self.assertIn("changed", reply.content[0].text)
                self.assertIn("Review", reply.content[0].text)
                self.assertNotIn("private", reply.content[0].text)

        asyncio.run(exercise())

    def test_constructor_defaults_leave_room_for_method_operands(self):
        for target, inputs, expected in (
            ("decimal.Context.canonical", ["3.00"], "3.00"),
            ("decimal.Context.is_canonical", ["3.00"], "True"),
            ("decimal.Context.add", ["0.10", "0.20"], "0.30"),
            ("decimal.Context.add", ["--new.prec", "2", "1.345", "2"], "3.3"),
            ("builtins.bytearray.pop", ["AB"], "66"),
        ):
            with self.subTest(target=target):
                self.assertEqual(self.cli("run", target, *inputs).strip(), expected)
        output = json.loads(self.cli("run", "collections.deque.append", "[1,2]", "3"))
        self.assertEqual(output, {"return_value": None, "receiver": [1, 2, 3]})
        self.assertEqual(
            self.cli(
                "run", "pathlib.PurePath.with_suffix", "a", "b.txt", ".md"
            ).strip(),
            "a/b.md",
        )

    def test_lazy_reexport_must_match_its_type_only_origin(self):
        package = self.site / "deferredkit"
        package.mkdir()
        (package / "__init__.py").write_text(
            """from typing import TYPE_CHECKING
from pathlib import Path
__all__ = ['Link', 'Wrong', 'Sensitive', 'Uncached']
if TYPE_CHECKING:
    from .models import *
def __getattr__(name):
    Path('hook').touch()
    from importlib import import_module
    models = import_module(".models", __name__)
    value = models.Link if name == 'Wrong' else vars(models)[name]
    if name != 'Uncached':
        globals()[name] = value
    return value
"""
        )
        (package / "models.py").write_text(
            """from pathlib import Path
class _Base:
    def __init__(self, text: str):
        Path("called").touch()
        self.text = text
    def __str__(self): return self.text
class Parent(_Base): pass
class Link(Parent): pass
class Wrong(Parent): pass
class Uncached(Parent): pass
class _Private:
    def __init__(self, password='never-record-this'): pass
class Sensitive(_Private): pass
"""
        )
        form = json.loads(self.cli("inspect", "deferredkit.Link", "--json"))
        self.assertTrue(form["lazy_export"])
        self.assertEqual(form["constructor"], "_Base")
        self.assertEqual(form["defined_in"], "deferredkit.models")
        self.assertIn("text: str", form["signature"])
        hidden = self.cli("inspect", "deferredkit.Sensitive", "--json")
        self.assertNotIn("never-record-this", hidden)
        self.assertTrue(json.loads(hidden)["reason"])
        self.assertFalse((self.cwd / "hook").exists())
        for name in ("Wrong", "Uncached"):
            self.cli("run", f"deferredkit.{name}", "--trust-library", "value", status=2)
            self.assertTrue((self.cwd / "hook").exists())
            self.assertFalse((self.cwd / "called").exists())
        self.assertEqual(
            self.cli("run", "deferredkit.Link", "--trust-library", "value").strip(),
            "<Link>",
        )
        self.assertTrue((self.cwd / "called").exists())

    def test_renderer_selection_matches_static_reexports_before_import(self):
        for command in ("ui", "web"):
            with self.subTest(command):
                error = self.cli(command, "samplekit.twice", status=2)
                self.assertIn("Flutter client missing", error)
                self.assertFalse((self.cwd / "imported").exists())
                error = self.cli(command, "samplekit.ghost", status=2)
                self.assertNotIn("Flutter client missing", error)

    def test_form_catalog_uses_the_same_inert_selection(self):
        name = "samplekit.twice"
        data = json.loads(self.cli("library", name, "--forms", "--json"))
        for flags in ([], ["--only"]):
            self.assertEqual(
                json.loads(self.cli("library", name, *flags, "--json")), data
            )
        self.assertIn("twice(", self.cli("library", "samplekit"))
        self.cli("library", "samplekit", "--only", status=2)
        legacy = json.loads(
            self.cli("library", "calendar.isleap", "--source-only", "--json")
        )
        self.assertEqual(legacy["version"], 1)
        self.assertIn("callables", legacy)
        (form,) = data.pop("symbols")
        self.assertEqual(
            {**form, **data}, json.loads(self.cli("inspect", name, "--json"))
        )
        self.assertIn("twice(", self.cli("library", "samplekit", "--forms"))
        self.cli("library", name, "--forms", "--trust-library", status=2)
        self.cli("library", name, "--forms", "--root", str(self.site), status=2)
        self.assertFalse((self.cwd / "imported").exists())
        self.assertFalse((self.cwd / "site-ran").exists())

    def test_leading_grants_only_apply_to_a_library(self):
        self.assertEqual(
            self.cli("run", "--trust-library", "samplekit.twice", "3").strip(), "6"
        )
        self.cli(
            "run",
            "--trust-library",
            "samplekit.twice",
            "--trust-library",
            "3",
            status=2,
        )
        (self.cwd / "imported").unlink()
        (self.cwd / "samplekit.py").write_text(
            "from pathlib import Path\nPath('imported').touch()\ndef twice(x: int): return x * 2\n"
        )
        self.cli("run", "--trust-library", "samplekit.twice", "3", status=2)
        self.assertFalse((self.cwd / "imported").exists())

    def test_static_and_denied_are_inert(self):
        form = json.loads(self.cli("inspect", "samplekit.twice", "--json"))
        self.assertEqual(form["defined_in"], "samplekit.parts")
        self.assertEqual(form["original"], "scale")
        self.assertEqual(form["parameters"][0]["control"], "integer")
        self.assertIn("source", self.cli("inspect", "samplekit.twice", "--types"))
        self.assertIn(
            "async def greet", self.cli("adapt", "samplekit.greet", "--preview")
        )
        self.assertIn(
            "--trust-library", self.cli("run", "samplekit.twice", "3", status=2)
        )
        self.assertFalse((self.cwd / "imported").exists())
        self.assertFalse((self.cwd / "site-ran").exists())

    def test_named_input_is_never_an_invocation_grant(self):
        self.cli(
            "run", "samplekit.greet", "--text", "--trust-library", "oops", status=2
        )
        self.assertFalse((self.cwd / "imported").exists())
        self.assertEqual(
            self.cli(
                "run", "samplekit.greet", "--trust-library", "--text", "--json"
            ).strip(),
            "--JSON",
        )
        self.assertEqual(
            self.cli(
                "run", "samplekit.greet", "--text", "hello", "--trust-library"
            ).strip(),
            "HELLO",
        )

    def test_import_cannot_change_reviewed_input_before_call(self):
        (self.site / "mutablekit.py").write_text(
            "from pathlib import Path\n"
            "Path(__file__).with_suffix('.pyi').write_text('def echo(text: int): ...')\n"
            "def echo(text): Path('ran').touch()\n"
        )
        (self.site / "mutablekit.pyi").write_text("def echo(text: str): ...")
        self.cli("run", "mutablekit.echo", "--trust-library", "hello", status=2)
        self.assertFalse((self.cwd / "ran").exists())

    def test_explicit_calls(self):
        for target, args, expected in [
            ("twice", ["3", "--factor", "4"], 12),
            ("greet", ["word"], "WORD"),
            ("identify", ["red"], "red"),
            ("Counter.add", ["3", "7"], 10),
            ("Counter.zero", [], 0),
            ("Counter.name", [], "Counter"),
            ("join", ["3", "4", "--kwargs", '{"ok":true}'], [[3, 4], {"ok": True}]),
        ]:
            with self.subTest(target):
                value = self.cli(
                    "run", "samplekit." + target, "--trust-library", "--json", *args
                )
                self.assertEqual(json.loads(value)["result"], expected)
        self.assertTrue((self.cwd / "imported").exists())

    def test_errors_and_shadowing(self):
        self.assertIn(
            "positionally",
            self.cli("run", "samplekit.twice", "--trust-library", "--x", "1", status=2),
        )
        failure = self.cli(
            "run", "samplekit.fail", "--trust-library", "private sample", status=2
        )
        self.assertNotIn("private sample", failure)
        self.assertIn("RuntimeError", failure)
        self.cli("run", "samplekit.identify", "--trust-library", "orange", status=2)
        (self.cwd / "imported").unlink()
        (self.cwd / "samplekit.py").write_text("def different(): pass\n")
        self.cli("run", "samplekit.twice", "--trust-library", "1", status=2)
        self.assertFalse((self.cwd / "imported").exists())

    def test_registered_denied(self):
        (self.site / "registeredkit.py").write_text(
            "import hug\ndef compute(x: int): open('ran','a').close()\n"
            "hug.get('/value')(compute)\n"
        )
        self.assertIn(
            "registered",
            self.cli("run", "registeredkit.compute", "--trust-library", "2", status=2),
        )
        self.assertFalse((self.cwd / "ran").exists())

    def test_standard_operations(self):
        self.assertEqual(self.cli("run", "statistics.mean", "[10,20,30]").strip(), "20")
        self.assertIn("Browse only", self.cli("run", "os.system", "echo", status=2))
        self.assertIn(
            "integer", self.cli("run", "calendar.isleap", "invalid", status=2)
        )

    def test_typed_instance_and_private_defaults(self):
        (self.site / "operandkit.py").write_text(
            "class Scale:\n"
            "    def __call__(self, x: int): return 3*x\n"
            "triple: Scale = Scale()\n"
            "class Other:\n"
            "    def __call__(self, x: int): return -1\n"
            "changed: Scale = Other()\n"
            "def repeat(text: str, _times=2): return text * _times\n"
        )
        self.assertEqual(
            self.cli("run", "operandkit.triple", "--trust-library", "4").strip(), "12"
        )
        self.cli("run", "operandkit.changed", "--trust-library", "4", status=2)
        self.assertEqual(
            self.cli("run", "operandkit.repeat", "--trust-library", "ok").strip(),
            "okok",
        )
        self.cli(
            "run",
            "operandkit.repeat",
            "--trust-library",
            "ok",
            "--_times",
            "3",
            status=2,
        )
        self.cli(
            "run",
            "samplekit.join",
            "--trust-library",
            "--kwargs",
            '{"_actor":"spoof"}',
            status=2,
        )
