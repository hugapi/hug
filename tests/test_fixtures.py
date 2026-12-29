"""Explicit interface cases run through fresh installed processes."""

import importlib.util
import io
import json
import os
import shutil
import subprocess
import sys
import sysconfig
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from hug import _fixtures, _worker

HUG = Path(sysconfig.get_path("scripts")) / ("hug.exe" if os.name == "nt" else "hug")
SHIPPING = Path(__file__).resolve().parents[1] / "examples/shipping"


class Fixtures(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory(prefix="fixture project ")
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.file = self.root / "file.py"
        self.sidecar = self.root / "file.quote.hug.json"

    def invoke(self, *args, status=0):
        result = subprocess.run(
            [HUG, "test", *args],
            cwd=self.root,
            env=dict(
                os.environ, HUG_PYTHON=sys.executable, SECRET_FIXTURE_ENV="private"
            ),
            capture_output=True,
            encoding="utf-8",
            check=False,
            timeout=30,
        )
        self.assertEqual(result.returncode, status, result)
        return result

    def configure(self, *cases, **extra):
        fixture = {"version": 1, "cases": cases, **extra}
        self.sidecar.write_text(json.dumps(fixture), encoding="utf-8")

    def test_each_adapter_receives_only_extension_settings(self):
        (self.root / "pyproject.toml").write_text(
            'private="not for staging"\n[tool.hug.extensions]\ndisabled=["Other_Wheel"]'
        )
        self.file.write_text("""import tomllib
from pathlib import Path

def quote():
    settings = Path("pyproject.toml")
    config = tomllib.loads(settings.read_text())
    settings.unlink()
    assert config == {"tool":{"hug":{"extensions":{"enabled":[],"disabled":["other-wheel"]}}}}
    return 42
""")
        self.configure({"python": {}, "cli": [], "http": {}, "expect": 42})
        self.assertIn("3 passed", self.invoke("quote", "--interfaces").stdout)

    def test_timeout_names_the_case_without_captured_text(self):
        self.file.write_text("def quote(): return 1")
        self.configure({"cli": [], "expect": 1})
        timeout = subprocess.TimeoutExpired(["private-data"], 10, stderr=b"private")
        with (
            patch.object(_fixtures, "_check", side_effect=[None, timeout]),
            patch("sys.stderr", new_callable=io.StringIO) as errors,
            patch("sys.stdout", new_callable=io.StringIO) as output,
        ):
            self.assertEqual(_fixtures.run(self.file, "quote", HUG), 1)
        self.assertIn(
            "case 1 cli: FAIL (timed out after 10 seconds)", errors.getvalue()
        )
        self.assertNotIn("private", errors.getvalue() + output.getvalue())

    def test_native_fixture_does_not_inherit_search_path_or_display(self):
        with (
            patch.object(sys, "platform", "win32"),
            patch.dict(os.environ, SYSTEMROOT=str(self.root), PATH="private-tools"),
            patch.object(subprocess, "run") as run,
        ):
            for source in (None, b"def quote(): pass"):
                _fixtures._process([sys.executable], "native", source)
                env = run.call_args.kwargs["env"]
                self.assertNotIn("PATH", env)
                self.assertNotIn("QT_QPA_PLATFORM", env)
            _fixtures._process([sys.executable], "python")
            self.assertNotIn("PATH", run.call_args.kwargs["env"])

    def test_shipping_interface_selection(self):
        shutil.copytree(SHIPPING, self.root, dirs_exist_ok=True)
        args = ("calculate_shipping", "--interfaces")
        plan = json.loads(self.invoke(*args, "--plan").stdout)
        adapters = ("python", "cli", "tui", "flutter", "flutter_web", "http", "mcp")
        self.assertFalse(plan["executed"])
        self.assertEqual(len(plan["cases"]), 4)
        for case in plan["cases"][:3]:
            self.assertCountEqual(case["adapters"], adapters)
        self.assertEqual(plan["cases"][3]["adapters"], ["cli", "http"])

        if any(
            importlib.util.find_spec(name) is None
            for name in ("curses", "hug_flutter", "mcp")
        ):
            blocked = self.invoke(*args, status=2)
            self.assertIn("No examples ran", blocked.stderr)
            self.assertNotIn(": PASS", blocked.stdout)
            return

        result = self.invoke(*args)
        self.assertIn("without rendering", result.stdout)
        for case in (1, 2, 3):
            for adapter in adapters:
                self.assertIn(f"case {case} {adapter}: PASS", result.stdout)
        self.assertIn("case 4 cli: PASS", result.stdout)
        self.assertIn("case 4 http: PASS", result.stdout)

    def test_shipping_and_unchanged_default_command(self):
        shutil.copy(SHIPPING / "file.py", self.root)
        self.sidecar = self.root / "file.calculate_shipping.hug.json"
        fixture = json.loads((SHIPPING / self.sidecar.name).read_text())
        for case in fixture["cases"][:3]:
            case["adapters"] = ["python", "cli", "http"]
        self.sidecar.write_text(json.dumps(fixture))
        before = {path: path.read_bytes() for path in self.root.iterdir()}
        plain = self.invoke("calculate_shipping", status=2)
        self.assertIn("no runnable examples", plain.stderr)
        result = self.invoke("calculate_shipping", "--interfaces")
        self.assertIn("doctest: SKIP", result.stdout)
        self.assertIn("browser: SKIP", result.stdout)
        self.assertIn("docs: PASS", result.stdout)
        for case in (1, 2, 3):
            for adapter in ("python", "cli", "http"):
                self.assertIn(f"case {case} {adapter}: PASS", result.stdout)
        self.assertIn("case 4 python: SKIP", result.stdout)
        self.assertIn("case 4 cli: PASS", result.stdout)
        self.assertIn("case 4 http: PASS", result.stdout)
        self.assertEqual(
            before, {path: path.read_bytes() for path in self.root.iterdir()}
        )

    def test_later_converter_correction(self):
        self.file.write_text("""import hug
@hug.type(error_text="Enter a number.")
def number(value):
    return int(value)
def quote(account: number, age: number):
    return account
""")
        self.configure(
            {
                "cli": ["bad", "bad"],
                "http": {"account": "bad", "age": "bad"},
                "error": {"field": "age", "code": "input_error"},
            }
        )
        result = self.invoke("quote", "--interfaces")
        self.assertIn("case 1 cli: PASS", result.stdout)
        self.assertIn("case 1 http: PASS", result.stdout)

    def test_cli_error_requires_exact_field(self):
        self.file.write_text("def quote(account: int, age: int): return account\n")
        self.configure(
            *(
                {
                    "cli": ["bad", "bad"],
                    "error": {"field": field, "code": "invalid_integer"},
                }
                for field in ("count", "account", "age")
            )
        )
        result = self.invoke("quote", "--interfaces", status=1)
        self.assertIn("case 1 cli: FAIL", result.stderr)
        self.assertIn("case 2 cli: PASS", result.stdout)
        self.assertIn("case 3 cli: PASS", result.stdout)

    def test_invalid_configuration_never_imports_the_module(self):
        marker = self.root / "imported"
        self.file.write_text(
            f"from pathlib import Path\nPath({str(marker)!r}).touch()\ndef quote(): return 1\n",
            encoding="utf-8",
        )
        missing = self.invoke("quote", "--interfaces", status=2)
        self.assertIn(self.sidecar.name, missing.stderr)
        valid = {"python": {}, "expect": 1}
        for cases in (
            [],
            [valid, {"cli": []}],
            [{"browser": {"_actor": "Ada"}, "expect": 1}],
            [{"expect": 1}],
            [{"http": "https://example.org", "expect": 1}],
            [{"python": {}, "error": {"field": "x", "code": "invalid"}}],
        ):
            with self.subTest(cases=cases):
                self.configure(*cases)
                result = self.invoke("quote", "--interfaces", status=2)
                self.assertIn(self.sidecar.name, result.stderr)
        self.sidecar.write_text('{"version":1,"cases":[],"cases":[]}', encoding="utf-8")
        self.assertIn(
            "Duplicate", self.invoke("quote", "--interfaces", status=2).stderr
        )
        self.assertFalse(marker.exists())

    def test_only_ui_cases_snapshot_regular_presentation_files(self):
        marker = self.root / "imported"
        self.file.write_text(
            f"from pathlib import Path\nPath({str(marker)!r}).touch()\ndef quote(): return 1\n",
            encoding="utf-8",
        )
        settings = self.root / "file.hug.toml"
        settings.mkdir()
        for adapter in ("browser", "native"):
            self.configure({"python": {}, "expect": 1}, {adapter: {}, "expect": 1})
            error = self.invoke("quote", "--interfaces", status=2).stderr
            self.assertIn("regular file", error)
            self.assertFalse(marker.exists())
        settings.rmdir()
        settings.write_bytes(b"x" * (65536 + 1))
        self.assertIn("64 KiB", self.invoke("quote", "--interfaces", status=2).stderr)
        self.assertFalse(marker.exists())
        self.configure({"python": {}, "expect": 1})
        self.assertIn(
            "case 1 python: PASS", self.invoke("quote", "--interfaces").stdout
        )

    def test_http_records_match_the_documented_public_projection(self):
        guide = (SHIPPING.parents[1] / "docs/fixtures.md").read_text(encoding="utf-8")
        example = guide.split("## Check a JSON record")[1]
        source = example.split("```python\n")[1].split("```")[0]
        fixture = example.split("```json\n")[1].split("```")[0]
        self.file.write_text(source, encoding="utf-8")
        self.sidecar.write_text(fixture, encoding="utf-8")
        report = self.invoke("quote", "--interfaces")
        self.assertIn("case 1 http: PASS", report.stdout)
        self.assertIn("case 2 http: PASS", report.stdout)

        self.file.write_text(source.replace("_note", "note"), encoding="utf-8")
        report = self.invoke("quote", "--interfaces", status=1)
        self.assertIn("case 1 http: FAIL", report.stderr)
        self.assertIn("case 2 http: PASS", report.stdout)
        self.assertNotIn("internal rate", report.stdout + report.stderr)

    def test_cli_and_http_match_the_documented_destination_not_the_origin(self):
        guide = (SHIPPING.parents[1] / "docs/fixtures.md").read_text(encoding="utf-8")
        example = guide.split("## Test a field inside a record")[1]
        source = example.split("```python\n")[1].split("```")[0]
        fixture = json.loads(example.split("```json\n")[1].split("```")[0])
        self.file.write_text(source, encoding="utf-8")
        self.sidecar = self.root / "file.calculate_shipping.hug.json"
        valid, correction = fixture["cases"]
        required = correction["error"]
        missing = {
            "cli": ["--parcel.origin.zone", "1"],
            "http": {"parcel": {"origin": {"zone": 1}, "destination": {}}},
        }
        invalid = {
            "cli": [*missing["cli"], "--parcel.destination.zone", "private-zone"],
            "http": {
                "parcel": {
                    "origin": {"zone": 1},
                    "destination": {"zone": "private-zone"},
                }
            },
        }
        wrong = {"field": "parcel.origin.zone", "code": "invalid_integer"}
        self.configure(
            {key: valid[key] for key in ("cli", "http", "expect")},
            missing | {"error": required},
            invalid | {"error": required | {"code": "invalid_integer"}},
            invalid | {"error": wrong},
        )
        report = self.invoke("calculate_shipping", "--interfaces", status=1)
        for adapter in ("cli", "http"):
            for number in (1, 2, 3):
                self.assertIn(f"case {number} {adapter}: PASS", report.stdout)
            self.assertIn(f"case 4 {adapter}: FAIL", report.stderr)
        self.assertNotIn("private-zone", report.stdout + report.stderr)

    def test_http_arrays_preserve_order_shape_and_scalar_types(self):
        self.file.write_text(
            "def quote(tag: list[str]):\n"
            '    return [{"tags": tag, "flags": [True, None, 2]}, {}]\n',
            encoding="utf-8",
        )
        tags = ["private-input", "two"]
        item = {"flags": [True, None, 2.0], "tags": tags}
        self.configure(
            *[
                {"http": {"tag": tags}, "expect": expected}
                for expected in (
                    [item, {}],
                    [item | {"flags": [1, None, 2]}, {}],
                    [item | {"tags": tags[::-1]}, {}],
                    [item],
                    [item, {"extra": "private-expected"}],
                    [{"tags": tags}, {}],
                )
            ]
        )
        report = self.invoke("quote", "--interfaces", status=1)
        self.assertIn("case 1 http: PASS", report.stdout)
        for number in range(2, 7):
            self.assertIn(f"case {number} http: FAIL", report.stderr)
        self.assertNotIn("private-", report.stdout + report.stderr)

    def test_invalid_nested_json_stops_before_the_first_import(self):
        marker = self.root / "imported"
        self.file.write_text(
            f"from pathlib import Path\nPath({str(marker)!r}).touch()\ndef quote(): return 1\n",
            encoding="utf-8",
        )
        for invalid in (
            '{"http":{"outer":{"private":1,"private":2}},"expect":0}',
            '{"http":{},"expect":[{"private":1,"private":2}]}',
            '{"http":{"private":[1e400]},"expect":0}',
            '{"http":{},"expect":{"private":[NaN]}}',
            '{"http":{},"expect":[Infinity]}',
            r'{"http":{},"expect":["private\ud800"]}',
            '{"http":{},"expect":[{"private":}]}',
            '{"http":[],"expect":[]}',
            '{"http":{},"error":{"field":"a..b","code":"invalid"}}',
            '{"http":{},"cli":[],"expect":[]}',
            '{"http":{},"browser":{},"expect":{}}',
            '{"http":{},"python":{},"expect":{}}',
            '{"python":{"parcel":{"weight":2}},"expect":1}',
        ):
            with self.subTest(invalid=invalid):
                self.sidecar.write_text(
                    '{"version":1,"cases":[{"python":{},"expect":1},' + invalid + "]}",
                    encoding="utf-8",
                )
                result = self.invoke("quote", "--interfaces", status=2)
                self.assertIn(self.sidecar.name, result.stderr)
                self.assertNotIn("private", result.stdout + result.stderr)
                self.assertFalse(marker.exists())

    def test_fresh_resources_per_adapter_and_case(self):
        self.file.write_text(
            '''import os
from pathlib import Path
def quote():
    """Return a constant.

    >>> quote()
    42
    """
    if "SECRET_FIXTURE_ENV" in os.environ or Path("used").exists():
        raise RuntimeError("not isolated")
    Path("used").touch()
    return 42
''',
            encoding="utf-8",
        )
        case = {"python": {}, "cli": [], "http": {}, "expect": 42}
        self.configure(case, case)
        report = self.invoke("quote", "--interfaces")
        self.assertEqual(report.stdout.count(": PASS"), 7)
        self.assertIn("doctest: PASS", report.stdout)
        self.assertFalse((self.root / "used").exists())

    def test_mismatch_reports_reproduction_without_input_or_result(self):
        self.file.write_text(
            "async def quote(value: str): return True\n", encoding="utf-8"
        )
        self.configure(
            {
                "python": {"value": "private"},
                "http": {"value": "private"},
                "cli": ["private"],
                "expect": 1,
            },
            {"http": {"value": "private"}, "expect": True},
            docs="missing documentation",
        )
        report = self.invoke("quote", "--interfaces", status=1)
        self.assertIn("docs: FAIL", report.stderr)
        for adapter in ("python", "cli", "http"):
            self.assertIn(f"case 1 {adapter}: FAIL", report.stderr)
        self.assertIn("case 2 http: PASS", report.stdout)
        self.assertIn("hug test file.py:quote --interfaces", report.stderr)
        self.assertNotIn("private", report.stdout + report.stderr)

    def test_a_failed_doctest_is_still_a_failure(self):
        self.file.write_text(
            '''def quote():
    """
    >>> quote()
    0
    """
    return 1
''',
            encoding="utf-8",
        )
        self.configure({"python": {}, "expect": 1})
        result = self.invoke("quote", "--interfaces", status=1)
        self.assertIn("doctest: FAIL", result.stderr)
        self.assertIn("case 1 python: PASS", result.stdout)

    def test_http_binding_failure_does_not_call_the_handler(self):
        calls = []

        def quote(weight: float) -> float:
            calls.append(weight)
            return weight * 1.25

        status, media, body = _worker.fixture_http(quote, '{"weight":"two"}')
        self.assertEqual((status, media), (400, "application/json"))
        self.assertEqual(json.loads(body)["errors"][0]["code"], "invalid_float")
        self.assertEqual(calls, [])
        status, media, body = _worker.fixture_http(quote, '{"weight":10}')
        self.assertEqual(
            (status, media, json.loads(body)), (200, "application/json", 12.5)
        )
        self.assertEqual(calls, [10.0])
