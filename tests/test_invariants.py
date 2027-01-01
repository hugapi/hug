"""Installed scalar rules, cross-field checks and independent shipping examples."""

import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Annotated

import hug
from hug import _native, _worker
from test_runtime import HUG, api_request, request, server

PROJECT = Path(__file__).resolve().parents[1] / "examples/invariants"
TARGET = "quote_shipping"
SOURCE = (PROJECT / "file.py").read_text(encoding="utf-8")
MARKED = 'from pathlib import Path\nPath("imported").touch()\n' + SOURCE.replace(
    "    return weight",
    '    with Path("calls").open("a") as log:\n        print(weight, file=log)\n    return weight',
)


class Invariants(unittest.TestCase):
    def setUp(self):
        work = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.root = shutil.copytree(PROJECT, work / "project")
        self.module = self.root / "file.py"
        self.calls = self.root / "calls"
        self.module.write_text(MARKED, encoding="utf-8")

    def command(self, *args, status=0):
        run = subprocess.run(
            [HUG, *args],
            cwd=self.root,
            env=dict(os.environ, HUG_PYTHON=sys.executable),
            capture_output=True,
            text=True,
            check=False,
            timeout=45,
        )
        self.assertEqual(run.returncode, status, run)
        self.assertNotIn("PRIVATE", run.stdout + run.stderr)
        return run

    def test_static_examples_diff_and_recovery(self):
        def snapshot(name):
            report = self.command("inspect", TARGET, "--json", "--examples")
            (self.root / name).write_text(report.stdout, encoding="utf-8")
            return json.loads(report.stdout)

        before = snapshot("before")
        self.assertEqual(before["fields"][0]["bounds"]["limits"], {"ge": 0})
        self.assertEqual(len(before["examples"]["cases"]), 3)
        text = self.command("docs", TARGET).stdout
        self.assertIn("hug.Range(ge=0)", text)
        self.assertIn("Expected 45", text)
        self.module.write_text(MARKED.replace("ge=0", "gt=0"), encoding="utf-8")
        after = snapshot("after")
        self.assertIn("bounds", str(after["examples"]["issues"]))
        self.assertEqual(len(after["examples"]["cases"]), 2)
        change = self.command("diff", "--strict", "--json", "before", "after", status=1)
        kinds = {row["kind"] for row in json.loads(change.stdout)["changes"]}
        self.assertTrue({"bounds", "return_type"} <= kinds)
        check = self.command("check", "file.py", status=1)
        self.assertIn("HUG-EXAMPLE-001", check.stdout + check.stderr)
        self.command("test", TARGET, "--example", "Empty", status=2)
        self.assertFalse((self.root / "imported").exists())
        self.assertIn('.named("Empty").returns(0)', self.module.read_text())
        self.module.write_text(MARKED, encoding="utf-8")
        self.assertIn("PASS", self.command("test", TARGET, "--example", "Empty").stdout)
        self.assertEqual(self.calls.read_text().splitlines(), ["0"])

    def test_unshadowed_pydantic_constraints_are_import_free(self):
        source = """from pathlib import Path
from typing import Annotated
import hug
import pydantic as p
from pydantic import Field, PositiveInt as Quantity
Path("imported").touch()

@hug.get("/items/{value}")
def stock(value: Quantity, label: Annotated[str, Field(min_length=2)]) -> p.NonNegativeFloat:
    return value
"""
        self.module.write_text(source, encoding="utf-8")
        report = json.loads(self.command("inspect", "stock", "--json").stdout)
        self.assertEqual(report["fields"][0]["bounds"]["limits"], {"gt": 0})
        self.assertEqual(report["fields"][1]["bounds"]["limits"], {"min": 2})
        self.assertIn("hug.Range(ge=0)", str(report))
        self.assertNotIn("HUG-ROUTE-004", self.command("check", "file.py").stdout)
        self.module.write_text(source + "\nQuantity = str\n", encoding="utf-8")
        report = json.loads(self.command("inspect", "stock", "--json").stdout)
        self.assertNotIn("bounds", report["fields"][0])
        self.assertFalse((self.root / "imported").exists())

    def test_conversion_denial_success_and_broken_output(self):
        self.assertIn("at least 0", self.command("run", TARGET, "--help").stdout)
        for value in ("-1", "1e400", "NaN", "word"):
            refusal = self.command("run", TARGET, value, status=2)
            code = "outside_bounds" if value == "-1" else "invalid_float"
            self.assertIn(code, refusal.stderr)
        self.assertFalse(self.calls.exists())
        # Infinity is a number that is at least 0. Its price cannot be a result.
        endless = self.command("run", TARGET, "inf", status=1)
        self.assertEqual(endless.stdout, "")
        self.assertIn("expected a finite number", endless.stderr)
        self.assertEqual(self.command("run", TARGET, "0").stdout, "0.0\n")
        self.assertEqual(self.command("run", TARGET, "10").stdout, "12.5\n")
        self.assertEqual(
            self.command("run", TARGET, "10", "--international").stdout, "45.0\n"
        )
        self.module.write_text(
            MARKED.replace("weight * (", "-123.0 * ("), encoding="utf-8"
        )
        broken = self.command("run", TARGET, "2", status=1)
        self.assertEqual(broken.stdout, "")
        self.assertIn("output guarantee failed", broken.stderr)
        self.assertNotIn("-123", broken.stderr)
        self.assertEqual(
            self.calls.read_text().splitlines(), ["inf", "0.0", "10.0", "10.0", "2.0"]
        )

    def test_http_schemas_denial_and_no_invalid_result(self):
        path = "/quote-shipping"
        with server(self.root, TARGET, api=True) as host:
            status, raw = api_request(host, "/openapi.json")
            self.assertEqual(status, 200)
            operation = json.loads(raw)["paths"][path]["post"]
            body = operation["requestBody"]["content"]["application/json"]["schema"]
            output = operation["responses"]["200"]["content"]["application/json"]
            self.assertEqual(body["properties"]["weight"]["minimum"], 0)
            self.assertEqual(output["schema"]["minimum"], 0)
            for value in [-1, "NaN", True]:
                status, _ = api_request(host, path, json.dumps({"weight": value}))
                self.assertEqual(status, 400)
            self.assertFalse(self.calls.exists())
            self.assertEqual(api_request(host, path, '{"weight":0}')[0], 200)
        self.module.write_text(
            MARKED.replace("weight * (", "-123.0 * ("), encoding="utf-8"
        )
        with server(self.root, TARGET, api=True) as host:
            status, raw = api_request(host, path, '{"weight":10}')
            self.assertEqual(status, 500)
            self.assertNotIn(b"-123", raw)
        self.assertEqual(self.calls.read_text().splitlines(), ["0.0", "10.0"])

    def test_form_hint_draft_and_recovery(self):
        with server(self.root, TARGET) as host:
            _, cookie, html = request(host)
            self.assertIn("Must be at least 0.", html)
            self.assertIn('inputmode="decimal"', html)
            self.assertFalse(self.calls.exists())
            token = re.search(r'name="_hug_csrf" value="([^"]+)"', html)[1]
            form = {"_hug_csrf": token, "weight": "-1"}
            status, _, html = request(host, form, Cookie=cookie.split(";")[0])
            self.assertEqual(status, 400)
            self.assertIn('data-code="outside_bounds"', html)
            self.assertIn('value="-1"', html)
            self.assertFalse(self.calls.exists())
            form["weight"] = "0"
            status, _, html = request(host, form, Cookie=cookie.split(";")[0])
            self.assertEqual(status, 200)
            self.assertIn('id="hug-result">0.0', html)
            self.assertEqual(self.calls.read_text().splitlines(), ["0.0"])

    def test_predicate_runs_only_at_the_operation_boundary(self):
        calls = []

        def ordered(start, end):
            calls.append("check")
            if start == 5:
                raise hug.InputError("end", "PRIVATE")
            return start <= end

        @hug.require(ordered, field="end", message="Choose a later end.")
        def span(start: Annotated[int, hug.Range(ge=0)], end: int = 3) -> int:
            calls.append("call")
            return end - start

        def exercise(plan):
            submit = _native.desktop_form(plan).submit
            self.assertEqual(submit({"start": "1"}, validate_only=True)["status"], "ok")
            self.assertEqual(submit({"start": "-1"})["status"], "invalid")
            self.assertEqual(calls, [])
            refused = submit({"start": "4"})
            self.assertEqual(refused["errors"], {"end": "Choose a later end."})
            self.assertEqual(calls, ["check"])
            failed = submit({"start": "5"})
            self.assertNotIn("PRIVATE", str(failed))
            self.assertNotIn(failed["status"], ("invalid", "ok"))
            self.assertEqual(submit({"start": "1"})["value"], 2)
            self.assertEqual(calls, ["check", "check", "check", "call"])

        _worker._fixture_plan(span, "ui", exercise)
        self.assertEqual(span(-10), 13)
        self.assertEqual(calls[-2:], ["call", "call"])

    def test_unicode_nullable_bounds_defaults_and_unconstrained_signed_inputs(self):
        self.module.write_text(
            """from typing import Annotated
import hug
def store(temperature: float, note: Annotated[str, hug.Length(min=1, max=2)] | None = None):
    return note if note is not None else temperature
""",
            encoding="utf-8",
        )
        self.assertEqual(self.command("run", "store", "-5").stdout, "-5.0\n")
        for value in ("😺", "😺😺"):
            self.assertEqual(
                self.command("run", "store", "-5", "--note", value).stdout, value + "\n"
            )
        for value in ("", "abc"):
            self.assertIn(
                "outside_bounds",
                self.command("run", "store", "-5", "--note", value, status=2).stderr,
            )
        for rule, code in (
            ("gt=0, lt=1", "HUG-BOUNDS-001"),
            ("ge=1", "HUG-BOUNDS-002"),
        ):
            self.module.write_text(
                f"from typing import Annotated\nimport hug\ndef count(q: Annotated[int, hug.Range({rule})] = 0): return q\n",
                encoding="utf-8",
            )
            check = self.command("check", "file.py", status=1)
            self.assertIn(code, check.stdout + check.stderr)
            self.command("run", "count", status=2)

    def test_registered_operations_keep_rules_and_hide_predicate_details(self):
        source = """from typing import Annotated
from pathlib import Path
import hug

def _ordered(start, end):
    Path("checked").touch()
    return start <= end

Reading = Annotated[int, hug.Range(ge=0)]

@hug.post("/span")
@hug.require(_ordered, field="end", message="Choose a later end.")
def span(start: Reading, end: Reading) -> Reading:
    Path("called").touch()
    return start - end
"""
        for filename, text in (
            ("before", source),
            ("after", source.replace("ge=0", "gt=0")),
        ):
            self.module.write_text(text, encoding="utf-8")
            report = self.command("inspect", "--runtime", "file.py", "--json").stdout
            self.assertNotIn("_ordered", report)
            self.assertNotIn("Choose a later end.", report)
            self.assertEqual(
                json.loads(report)["bindings"][0]["preconditions"], [["start", "end"]]
            )
            (self.root / filename).write_text(report, encoding="utf-8")
        report = self.command("diff", "--strict", "--json", "before", "after", status=1)
        kinds = [item["kind"] for item in json.loads(report.stdout)["changes"]]
        self.assertCountEqual(
            kinds, ["bounds", "bounds", "output_bounds", "precondition"]
        )
        self.command("check", "--runtime", "file.py")
        self.assertFalse((self.root / "checked").exists())
        with server(self.root, "file.py", dev=True) as host:
            self.assertEqual(api_request(host, "/span", '{"start":0,"end":1}')[0], 400)
            self.assertFalse((self.root / "checked").exists())
            status, reply = api_request(host, "/span", '{"start":3,"end":1}')
            self.assertEqual(status, 400)
            self.assertIn(b"Choose a later end.", reply)
            self.assertTrue((self.root / "checked").exists())
            self.assertFalse((self.root / "called").exists())
            status, reply = api_request(host, "/span", '{"start":1,"end":2}')
            self.assertEqual(status, 500)
            self.assertNotIn(b"-1", reply)
            self.assertTrue((self.root / "called").exists())

    def test_explicit_adapters_and_independent_price(self):
        report = self.command("test", TARGET, "--interfaces").stdout
        self.assertEqual(report.count(": PASS"), 13)
        self.module.write_text(MARKED.replace("4.50", "5.00"), encoding="utf-8")
        report = self.command("test", TARGET, "--interfaces", status=1).stderr
        self.assertEqual(report.count(": FAIL"), 3)
        self.assertFalse(self.calls.exists())

    @unittest.skipUnless(importlib.util.find_spec("hug_flutter"), "requires hug[app]")
    def test_clear_after_success_restores_numeric_defaults_for_next_submission(self):
        from hug import _native_fixture, _native_page_fixture

        runtime = _native_fixture.probe()
        records = []

        def record(
            minutes: Annotated[int, hug.Range(ge=0)] = 0,
            amount: float = 1.5,
            text: str = "starter",
            retained: int = 2,
        ):
            records.append((minutes, amount, text, retained))

        def exercise(plan):
            session = runtime.Session()
            session.root = session.form(
                "record",
                (_native.desktop_form(plan), *plan[1:]),
                {},
                clear=["minutes", "amount", "text"],
            )
            form = _native_fixture.send(session, action="open")["root"]
            values = {
                "minutes": "-1",
                "amount": "2.5",
                "text": "draft",
                "retained": "4",
            }

            def submit():
                return _native_fixture.send(
                    session, action="submit", id=form["id"], values=values
                )

            self.assertIn("minutes", submit()["errors"])
            self.assertEqual(records, [])
            values["minutes"] = "30"
            self.assertIn("result", submit())
            values = _native_page_fixture.after_success(form, values)
            self.assertEqual(
                values, {"minutes": "0", "amount": "1.5", "text": "", "retained": "4"}
            )
            self.assertIn("result", submit())
            self.assertEqual(records, [(30, 2.5, "draft", 4), (0, 1.5, "", 4)])

        _worker._fixture_plan(record, "ui", exercise)

    @unittest.skipUnless(importlib.util.find_spec("hug_flutter"), "requires hug[app]")
    def test_examples_in_native_bridge(self):
        sidecar = self.root / "file.quote_shipping.hug.json"
        fixture = json.loads(sidecar.read_text())
        for case in fixture["cases"]:
            if "example" in case:
                case["adapters"] = ["native"]
            else:
                case["native"] = {"weight": case.pop("cli")[0]}
                del case["http"]
        sidecar.write_text(json.dumps(fixture))
        report = self.command("test", TARGET, "--interfaces").stdout
        self.assertEqual(report.count("native: PASS"), 5)
