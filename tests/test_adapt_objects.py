"""Exercise deliberate result conversions and fresh method receivers."""

import contextlib
import io
import json
import os
import runpy
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from hug import _adapt, _installed


class ObjectWrapperTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        binary = Path(sys.executable).with_name("hug.exe" if os.name == "nt" else "hug")
        self.hug = Path(os.environ.get("HUG_BIN", binary))

    def command(self, *args, status=0):
        process = subprocess.run(
            [self.hug, *args],
            check=False,
            cwd=self.root,
            env=dict(os.environ, HUG_PYTHON=sys.executable),
            capture_output=True,
            text=True,
            timeout=30,
        )
        self.assertEqual(process.returncode, status, process)
        self.assertNotIn("Traceback", process.stderr)
        return process.stdout.strip()

    def test_variadic_help_separates_positional_values_from_json(self):
        help_text = self.command("run", "pathlib.PurePath", "--help")
        self.assertIn(
            "separate arguments or --args followed by a JSON array", help_text
        )
        self.assertEqual(
            self.command("run", "pathlib.PurePath", "one", "two"),
            self.command("run", "pathlib.PurePath", "--args", '["one","two"]'),
        )

    def test_fresh_mutation_wrapper_keeps_return_and_changed_collection(self):
        for name, args, expected in (
            ("builtins.list.sort", {"new_iterable": "[2,1]"}, [1, 2]),
            (
                "collections.Counter.subtract",
                {"new_iterable": '["a","a"]', "mapping": '{"a":1}'},
                {"a": 1},
            ),
        ):
            self.command("adapt", name, "--construct")
            source = self.root / (name.replace(".", "_") + ".py")
            method = runpy.run_path(str(source))[name.split(".")[-1]]
            for _ in range(2):
                self.assertEqual(
                    method(**args), {"return_value": None, "receiver": expected}
                )
        self.command(
            "adapt",
            "builtins.list.sort",
            "--construct",
            "--result",
            "text",
            "--preview",
            status=2,
        )

    def test_field_is_one_public_name_and_conversions_are_exclusive(self):
        for field in (
            "",
            "_value",
            "__class__",
            "pass",
            "a.b",
            "a()",
            "a[0]",
            "a\n",
            "password",
            "accessToken",
            "privateKey",
            "api_key",
            "cookie",
            "authorization",
        ):
            with self.subTest(field=field), self.assertRaises(ValueError):
                _adapt._result("str", [], "hex", None, field)
        for options in (
            ["--field", "secret"],
            ["--field", "year", "--result", "text"],
            ["--bytes", "ascii", "--field", "year"],
            ["--result", "repr"],
            ["--construct"],
        ):
            self.command("adapt", "datetime.date", *options, status=2)
        self.command("adapt", "pathlib.Path.unlink", "--construct", status=2)
        self.assertEqual(list(self.root.iterdir()), [])

    def test_explicit_field_replaces_iso_and_selects_structured_output(self):
        self.command("adapt", "datetime.date", "--field", "year")
        self.assertEqual(
            self.command("run", "datetime_date.py:date", "2024", "2", "29"), "2024"
        )
        self.command("adapt", "urllib.parse.urlparse", "--field", "hostname")
        self.assertEqual(
            self.command(
                "run", "urllib_parse_urlparse.py:urlparse", "https://example.org/docs"
            ),
            "example.org",
        )

    def test_construct_with_positional_variadic_and_keyword_inputs(self):
        self.command("adapt", "collections.Counter.most_common", "--construct")
        output = self.command(
            "run",
            "collections_Counter_most_common.py:most_common",
            '["a","b","a"]',
            "--n",
            "1",
        )
        self.assertEqual(json.loads(output), [["a", 2]])
        self.command(
            "adapt", "pathlib.PurePath.joinpath", "--construct", "--result", "text"
        )
        self.assertEqual(
            self.command(
                "run",
                "pathlib_PurePath_joinpath.py:joinpath",
                "--new-args",
                '["a"]',
                "--other",
                '["b"]',
            ),
            str(Path("a", "b")),
        )
        self.command("adapt", "pathlib.PurePath.name", "--construct")
        self.assertEqual(
            self.command(
                "run", "pathlib_PurePath_name.py:name", "--new-args", '["a","b"]'
            ),
            "b",
        )
        self.command("adapt", "builtins.list.count", "--construct")
        self.assertEqual(
            self.command(
                "run", "builtins_list_count.py:count", '["a","a"]', "--value", "a"
            ),
            "2",
        )

    def test_preview_is_inert_and_runtime_effects_are_explicit(self):
        marker = self.root / "imported"
        (self.root / "widgets.py").write_text(f"""
from pathlib import Path
Path({str(marker)!r}).touch()
events = []

class Widget:
    def __init__(self, part: str | list[str]="a", /, *, enabled=False):
        events.append((part, enabled))

    def pick(self, new_part: str, /, str: str="!", *, count: list[int] | int=0):
        events.append((new_part, str, count))
        return self

    @property
    def value(self):
        events.append("read")
        return "ok"

    def __str__(self):
        events.append("text")
        raise RuntimeError("conversion failed")
""")

        def preview(*options):
            args = [
                "adapt",
                "widgets.Widget.pick",
                "--preview",
                "--construct",
                *options,
            ]
            output = io.StringIO()
            with patch.object(sys, "argv", args), contextlib.redirect_stdout(output):
                _adapt.main()
            source = output.getvalue()
            path = self.root / "wrapper.py"
            path.write_text(source)
            return source, runpy.run_path(str(path))["pick"]

        with patch.object(_installed, "_roots", return_value=(self.root,)):
            with self.assertRaisesRegex(
                ValueError, "hug adapt widgets.Widget --field value --preview"
            ):
                _adapt._select("widgets.Widget.value", construct=True)
            source, read = preview("--field", "value")
            text_source, convert = preview("--result", "text")
        self.assertIn("descriptor", source)
        self.assertIn("__str__", text_source)
        self.assertFalse(marker.exists())
        with (
            patch.object(sys, "path", [str(self.root), *sys.path]),
            patch.dict(sys.modules),
        ):
            self.assertEqual(read(new_part="b"), "ok")
            with self.assertRaisesRegex(RuntimeError, "conversion failed"):
                convert("c", new_new_enabled=True, new_part="d", str="?", count=2)
            self.assertEqual(
                sys.modules["widgets"].events,
                [
                    ("a", False),
                    ("b", "!", 0),
                    "read",
                    ("c", True),
                    ("d", "?", 2),
                    "text",
                ],
            )
