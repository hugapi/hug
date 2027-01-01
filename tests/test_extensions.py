import json
import subprocess
import sys
import tempfile
import unittest
from concurrent.futures import CancelledError
from importlib import metadata
from pathlib import Path
from threading import Event
from types import SimpleNamespace
from unittest.mock import patch

import hug
from hug import extensions


class Startup(unittest.TestCase):
    def test_sync_worker_defers_async_runtime(self):
        subprocess.run(
            [
                sys.executable,
                "-IB",
                "-c",
                'import sys, hug._worker, hug._installed_call; assert "asyncio" not in sys.modules',
            ],
            check=True,
        )


class Contract(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.path = root / "meter/hug-extension.json"
        self.path.parent.mkdir()
        dist = SimpleNamespace(
            name="demo",
            files=["meter/hug-extension.json"],
            locate_file=lambda p: root / p,
            read_text=lambda _: None,
        )
        ep = SimpleNamespace(name="demo", value="meter", dist=dist)
        self.enterContext(patch.object(metadata, "entry_points", return_value=[ep]))
        self.enterContext(
            patch.object(extensions, "_settings", return_value=(set(), set()))
        )

    def write(self, *names, api=(1, 1)):
        self.path.write_text(
            json.dumps(
                {
                    "api": api,
                    "hooks": [
                        {"kind": "decorator", "name": name, "target": "meter:mark"}
                        for name in names
                    ],
                }
            )
        )

    def test_metadata(self):
        self.write("measure")
        with patch.object(extensions, "import_module", side_effect=AssertionError):
            self.assertIn("measure", dir(hug))
            self.assertEqual(extensions.discover()[0].name, "measure")
            for names in (("run", "run"), ("get",), ("progress",), ("bad.name",)):
                self.write(*names)
                with self.assertRaises(ValueError):
                    extensions.discover()
            self.write("measure", api=(3, 4))
            with self.assertRaisesRegex(ValueError, "incompatible"):
                extensions.discover()
            self.write("measure")
            with patch.object(
                extensions, "_settings", return_value=({"demo"}, {"demo"})
            ):
                self.assertFalse(extensions.discover())
                with self.assertRaisesRegex(AttributeError, "disabled.*pyproject.toml"):
                    _ = hug.measure

    def test_scaffold_validates_before_creating_files(self):
        from contextlib import chdir

        from hug._extension_cli import scaffold

        self.write("measure")
        with (
            chdir(self.path.parent.parent),
            patch.object(extensions, "import_module", side_effect=AssertionError),
        ):
            for name in (
                "class",
                "ends_",
                "hug",
                "json",
                "progress",
                "extensions",
                "measure",
                "demo",
            ):
                with self.subTest(name=name):
                    with self.assertRaises(ValueError):
                        scaffold(name)
                    self.assertFalse(Path(name).exists())
            with self.assertRaisesRegex(ValueError, "already claims"):
                scaffold("meter")
            self.write("measure", "measure")
            with self.assertRaises(ValueError):
                scaffold("measure")
            self.assertFalse(Path("measure").exists())
            scaffold("meter_2")
            self.assertTrue(Path("meter_2/meter_2/hug-extension.json").is_file())

    def test_invalid_python_target_cannot_generate_broken_stubs(self):
        for target in ("meter:class", "meter.for:mark"):
            with self.subTest(target=target):
                self.write("measure")
                data = json.loads(self.path.read_text())
                data["hooks"][0]["target"] = target
                self.path.write_text(json.dumps(data))
                with self.assertRaises(ValueError):
                    extensions.discover()

    def test_transport_conflicts_before_import(self):
        from hug import use

        def declare(*names):
            self.path.write_text(
                json.dumps(
                    {
                        "api": [1, 1],
                        "hooks": [
                            {
                                "kind": "transport",
                                "name": name,
                                "target": "meter:connect",
                            }
                            for name in names
                        ],
                    }
                )
            )

        with patch.object(extensions, "import_module", side_effect=AssertionError):
            declare("Echo", "Echo")
            with self.assertRaisesRegex(AttributeError, "duplicate transport Echo"):
                _ = use.Echo
            declare("HTTP")
            with self.assertRaisesRegex(
                ValueError, "Reserved or duplicate transport HTTP"
            ):
                extensions.discover()

    def test_completion_metadata(self):
        spec = {
            "flags": {"--format": ["json", "text"], "-q": None},
            "positional": [["summary"]],
        }
        hook = {
            "name": "report",
            "kind": "group",
            "target": "meter:report",
            "completion": spec,
        }

        def read():
            self.path.write_text(json.dumps({"api": [1, 1], "hooks": [hook]}))
            return extensions.discover()[0]

        with patch.object(extensions, "import_module", side_effect=AssertionError):
            self.assertEqual(read().completion, extensions.Completion(**spec))
            for bad in (
                {**spec, "positional": [["not inert"]]},
                {**spec, "flags": {"--format": ["a\nb"]}},
                {**spec, "flags": {"--format": "text"}},
                {**spec, "flags": {"format": None}},
                {**spec, "flags": {"--format": ["$(unsafe)"]}},
                {**spec, "extra": []},
            ):
                hook["completion"] = bad
                with self.assertRaises(ValueError):
                    read()
            hook.update(kind="type", completion=spec)
            with self.assertRaises(ValueError):
                read()

    def test_progress(self):
        events = []
        with extensions.execution(events.append):
            self.assertEqual(list(hug.progress(range(2))), [0, 1])
            with (
                extensions.execution(events.append, lambda: True),
                self.assertRaises(CancelledError),
            ):
                hug.progress(0)
            hug.progress(1, "done")
        self.assertEqual([e.fraction for e in events], [0.5, 1, 1])
        with self.assertRaises(ValueError):
            hug.progress(float("nan"))

    def test_progress_stops_before_pulling_more_input(self):
        reads = []
        events = []

        def partitions():
            for index in range(2):
                reads.append(index)
                yield index

        class Sized:
            def __len__(self):
                return 2

            def __iter__(self):
                return partitions()

        cancelled = Event()

        def report(event):
            events.append(event.fraction)
            cancelled.set()

        for items in (partitions(), Sized()):
            reads.clear()
            events.clear()
            cancelled.clear()
            with (
                self.subTest(items=type(items)),
                extensions.execution(report, cancelled.is_set),
            ):
                stream = hug.progress(items)
                self.assertEqual(next(stream), 0)
                if not isinstance(items, Sized):
                    cancelled.set()
                with self.assertRaises(CancelledError):
                    next(stream)
                self.assertEqual(reads, [0])
                self.assertEqual(events, [0.5] if isinstance(items, Sized) else [])

    def test_progress_does_not_yield_an_item_cancelled_during_read(self):
        cancelled = Event()
        events = []

        def read():
            cancelled.set()
            yield 1

        with (
            extensions.execution(events.append, cancelled.is_set),
            self.assertRaises(CancelledError),
        ):
            next(hug.progress(read()))
        self.assertEqual(events, [])

    def test_progress_cancellation_during_final_read(self):
        cancelled = Event()

        class Sized:
            def __len__(self):
                return 1

            def __iter__(self):
                yield 1
                cancelled.set()

        with extensions.execution(lambda event: None, cancelled.is_set):
            items = hug.progress(Sized())
            self.assertEqual(next(items), 1)
            with self.assertRaises(CancelledError):
                next(items)

    def test_progress_delayed_start_and_input_validation(self):
        calls = []

        class Source:
            def __len__(self):
                calls.append("size")
                return 1

            def __iter__(self):
                calls.append("iterate")
                return iter([1])

        pending = hug.progress(Source())
        with (
            extensions.execution(lambda event: None, lambda: True),
            self.assertRaises(CancelledError),
        ):
            next(pending)
        self.assertEqual(calls, [])
        with self.assertRaises(ValueError):
            hug.progress(Source(), object())
        self.assertEqual(calls, [])

    def test_unsized_progress_reports_only_at_exhaustion(self):
        events = []
        with extensions.execution(events.append):
            iterator = hug.progress(iter([1, 2]), "read")
            self.assertEqual(next(iterator), 1)
            self.assertEqual(next(iterator), 2)
            self.assertEqual(events, [])
            self.assertEqual(list(iterator), [])
            self.assertEqual(list(hug.progress([])), [])
        self.assertEqual(
            [(e.fraction, e.message) for e in events], [(1, "read"), (1, "")]
        )

    def test_extension_api_overlap_is_static(self):
        with patch.object(extensions, "import_module", side_effect=AssertionError):
            for api in ((1, 1), (1, 2), (2, 2), (2, 3)):
                self.write("measure", api=api)
                self.assertEqual(extensions.discover()[0].name, "measure")
            for api in ((2, 1), (0, 2), (True, 2), (2, 2.0)):
                self.write("measure", api=api)
                with self.assertRaisesRegex(ValueError, "invalid extension API"):
                    extensions.discover()
            self.write("measure", api=(2, 2))
            with (
                patch.object(extensions, "API", 1),
                self.assertRaisesRegex(ValueError, "incompatible"),
            ):
                extensions.discover()
            self.write("measure", api=(1, 1))
            with (
                patch.object(extensions, "MIN_API", 2),
                self.assertRaisesRegex(ValueError, "incompatible"),
            ):
                extensions.discover()

    def test_bad_metadata_is_local(self):
        self.write("broken", api=(3, 4))
        self.assertFalse(hasattr(hug, "broken"))
        self.assertNotIn("broken", dir(hug))
        from hug import rendering

        self.assertEqual(rendering.API, 1)
        self.assertIn("incompatible", extensions.inventory()[1][0])

    def test_unrelated_incompatibility_does_not_block_selection(self):
        self.write("measure")
        bad = SimpleNamespace(
            name="other", value="invalid-path", dist=SimpleNamespace(name="other")
        )
        metadata.entry_points.return_value.append(bad)
        with self.assertRaisesRegex(ValueError, "other"):
            extensions.discover()
        selected = extensions.select(extensions.Kind.DECORATOR, "demo")
        self.assertEqual([h.name for h in selected], ["measure"])
        self.write("measure", "measure")
        with self.assertRaisesRegex(ValueError, "No decorator"):
            extensions.select(extensions.Kind.DECORATOR, "demo")

    def test_ambiguous_or_deep_metadata_is_local(self):
        for text in ('{"api":[1,1],"hooks":[],"hooks":[]}', "[" * 3000 + "]" * 3000):
            self.path.write_text(text)
            hooks, errors = extensions.inventory()
            self.assertFalse(hooks)
            self.assertIn("demo", errors[0])

    def test_static_type_aliases_omit_values(self):
        self.path.write_text(
            json.dumps(
                {
                    "api": [1, 1],
                    "hooks": [
                        {"kind": "type", "name": "units", "target": "meter.types:Units"}
                    ],
                }
            )
        )
        source = self.path.with_name("app.py")
        source.write_text("""import hug as h
import meter.types
from hug import units as Amount
from meter.types import Units as Value
raise AssertionError()
def double(n: h.units, /, m: Amount, *, k: Value = "private") -> meter.types.Units: ...
def _hidden(n: h.units): ...
def dynamic(n: unknown(h.units)): ...
from . import hug
from .local import h
def relative(n: hug.units, m: h.units): ...
import hug
from .local import hug
def shadowed(n: hug.units): ...
""")
        with patch.object(extensions, "import_module", side_effect=AssertionError):
            (row,) = extensions.inspect_source(source, "demo")
        self.assertEqual(
            row["types"],
            [
                {"name": "units", "field": field, "line": 6}
                for field in ("n", "m", "k", "return")
            ],
        )
        self.assertNotIn("private", str(row))

    def test_static_binding(self):
        self.write("measure")
        dist = metadata.entry_points.return_value[0].dist
        self.enterContext(patch.object(metadata, "distribution", return_value=dist))
        (hook,) = extensions.discover()
        with self.assertRaisesRegex(ValueError, "installed Python source"):
            extensions.check_target(hook)
        dist.files.append("meter/__init__.py")
        source = self.path.with_name("__init__.py")
        source.write_text("raise AssertionError()\n")
        with self.assertRaisesRegex(ValueError, "missing target"):
            extensions.check_target(hook)
        source.write_text("from .impl import mark\n")
        self.assertFalse(extensions.check_target(hook))
        source.write_text("raise AssertionError()\ndef mark(): pass\n")
        self.assertTrue(extensions.check_target(hook))

    def test_complex_source_identifies_distribution(self):
        self.write("measure")
        (hook,) = extensions.discover()
        source = self.path.with_name("__init__.py")
        source.write_text("raise AssertionError()")
        for error in (RecursionError, MemoryError):
            with (
                patch.object(extensions, "hook_source", return_value=source),
                patch.object(extensions, "select", return_value=(hook,)),
                patch.object(extensions.ast, "parse", side_effect=error),
            ):
                for action in (
                    lambda: extensions.check_target(hook),
                    lambda: extensions.documentation("demo"),
                    lambda: list(extensions.inspect_source(source, "demo")),
                ):
                    with self.assertRaisesRegex(ValueError, "demo: source too complex"):
                        action()

    def test_invalid_source_identifies_distribution_without_source_text(self):
        self.write("measure")
        (hook,) = extensions.discover()
        source = self.path.with_name("__init__.py")
        with (
            patch.object(extensions, "hook_source", return_value=source),
            patch.object(extensions, "select", return_value=(hook,)),
        ):
            for invalid in ("(" * 5000, "\0", "def f(x): global x"):
                source.write_text("private = 1\n" + invalid)
                with self.assertRaisesRegex(
                    ValueError, "demo: invalid Python"
                ) as caught:
                    extensions.check_target(hook)
                self.assertNotIn("private", str(caught.exception))
                if invalid != "def f(x): global x":
                    with self.assertRaisesRegex(ValueError, "demo: invalid Python"):
                        extensions.documentation("demo")

    def test_runtime_shape_check_uses_local_binding_without_invoking(self):
        def unexpected(*args, **kwargs):
            raise AssertionError("Validation must not run application code")

        @hug.managed(map_params={"value": "n"}, requires=unexpected)
        def example(n: int, hug_timer):
            unexpected()

        extensions.validate_call(example, value=object())
        extensions.validate_call(example, 3)
        with self.assertRaises(TypeError):
            extensions.validate_call(example, n=1, value=2)
        with self.assertRaises(TypeError):
            extensions.validate_call(example)

        @hug.managed(directives=False)
        def plain(hug_timer):
            unexpected()

        with self.assertRaises(TypeError):
            extensions.validate_call(plain)

        def lookup(number: int) -> int:
            unexpected()

        @hug.inject(value=lookup)
        def composed(value: int):
            unexpected()

        extensions.validate_call(composed, number=object())
        with self.assertRaisesRegex(TypeError, "number"):
            extensions.validate_call(composed)

    def test_ordered_inputs_preserve_private_defaults(self):
        def example(number: int, _actor=None):
            raise AssertionError("binding must never run the handler")

        self.assertEqual(extensions.bind_inputs(example, ("3",)), (("3",), {}))
        with self.assertRaisesRegex(PermissionError, "Private"):
            extensions.bind_inputs(example, ("3", "admin"))

    def test_reject_raw_clients(self):
        group = hug.Group()

        @group.post("/scale")
        def scale(value: int) -> int: ...

        for raw in (hug.use.Socket(("127.0.0.1", 9)), hug.use.MCP(object())):
            with (
                patch.object(
                    extensions,
                    "select",
                    return_value=(SimpleNamespace(load=lambda raw=raw: lambda: raw),),
                ),
                self.assertRaisesRegex(TypeError, "typed Hug client"),
            ):
                hug.use._ExtensionClient(
                    group, {"distribution": "demo", "backend": "meter"}
                )

    def test_incomplete_tool_preview_and_registration_failure(self):
        from contextlib import redirect_stdout
        from io import StringIO

        from hug import _mcp

        source = self.path.with_name("tools.py")
        source.write_text(
            "import hug\ndef twice(n:int)->int: return n*2\nif True:\n    hug.mcp()(twice)\n"
        )
        hook = extensions.Hook(
            "demo", extensions.Kind.MCP, "double", "meter.tools:twice"
        )
        with (
            patch.object(extensions, "select", return_value=(hook,)),
            patch.object(extensions, "hook_source", return_value=source),
            patch.object(_mcp, "import_module") as load,
            redirect_stdout(StringIO()) as output,
        ):
            tools = _mcp.ExtensionTools("demo", (), False)
            tools.show()
            self.assertIn("incomplete, verify at runtime", output.getvalue())
            load.assert_not_called()
            load.return_value = SimpleNamespace(__file__=str(source))
            with (
                patch.object(_mcp, "resolve", side_effect=ValueError("private")),
                self.assertRaisesRegex(ValueError, "registration for double") as error,
            ):
                tools.bind("mcp")
            self.assertNotIn("private", str(error.exception))

    def test_widget_is_inert_until_live_rendering(self):
        from hug import rendering

        widget = extensions.Widget("demo", "measure", "Fallback", {"total": 12})
        hook = extensions.Hook(
            "demo", extensions.Kind.FLUTTER, "measure", "meter:report"
        )

        def build(host):
            return rendering.describe(
                lambda: hug.column(widget), None, None, widget_host=host
            )()

        with (
            patch.object(extensions, "inventory", return_value=((hook,), [])),
            patch.object(extensions.Hook, "load") as load,
        ):
            for host in (None, "tui", "studio"):
                self.assertEqual(build(host), ("column", [("text", "Fallback")]))
            load.assert_not_called()
            load.return_value = lambda total: hug.text(f"Count {total}")
            self.assertEqual(build("flutter"), ("column", [("text", "Count 12")]))
            load.return_value = lambda total: hug.link("Run", "/run")
            with self.assertRaisesRegex(ValueError, "only display"):
                build("flutter")
        with self.assertRaisesRegex(ValueError, "public values"):
            extensions.Widget("demo", "measure", "Fallback", {"_actor": "guest"})
