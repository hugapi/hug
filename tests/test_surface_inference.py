"""The installed CLI and Python API project the same public form."""

import json
import os
import subprocess
import sysconfig
import tempfile
import unittest
from pathlib import Path

from hug.surface import apply_style, bounds, from_inspection, inferred, save
from hug.surface.distribution import build

CLI = Path(sysconfig.get_path("scripts")) / ("hug.exe" if os.name == "nt" else "hug")
SOURCE = '''from pathlib import Path
Path("imported").touch()
raise AssertionError("Never import")
def print_run(memo: str, taxable: bool, cost: float, count: int=25, rush:bool=False, note: str="HIDDEN"):
    """Do not copy this docstring."""
    raise AssertionError("Never call")
from datetime import date, datetime, time
def pickup(day:date, at:time, /, *, until:datetime|None=None, next_day:date=date(2024,2,29)): pass
def plain(message): pass
def hidden(item:str, _private:str): pass
def secret(password:str="HIDDEN"): pass
def unsafe(value:bytes): pass
from typing import Annotated, Literal
from enum import Enum
class Finish(Enum):
    matte="Matte"
    satin="Satin"
def paper(stock:Literal["Recycled","Gloss"], finish:Finish=Finish.matte): pass
def nullable(stock:Literal["yes","no"]|None=None): pass
def altered(stock:Literal["\\ud800","b"]): pass
def empty(stock:Literal["","plain"]): pass
def restricted(api_key:Literal["HIDDEN"]="HIDDEN"): pass
import hug
@hug.requires_positive("minutes", field="alarm", message="Set minutes first.")
def timer(minutes:int,alarm:bool=False): pass
@hug.required_if("rush",field="reason",message="Add a reason.")
def order(rush:bool,reason:str=""): pass
def timed(n:Annotated[int,hug.Duration("minutes")]): pass
def counted(n:Annotated[int,hug.Range(ge=1,le=5)]): pass
def limits(title:Annotated[str,hug.Length(min=2,max=18)], price:Annotated[float,hug.Range(gt=0.5,lt=20)], quantity:Annotated[int,hug.Range(ge=1,le=5)]=3): pass
def options(note:str|None, quantity:Annotated[int,hug.Range(ge=1)]|None, price:float|None, flag:bool|None, stock:Literal["default","none"]|None="none", active:bool|None=False, label:str|None="HIDDEN"): pass
def nonempty(n:Annotated[str,hug.NonEmpty()]): pass
def notes(n:Annotated[str,hug.TextArea(rows=5)]): pass
'''
SETTINGS = """[print_run]
title = "Estimate"
button = "Review"
order = ["count", "cost", "taxable", "rush", "memo", "note"]
[print_run.fields.memo]
label = "Print instructions"
hint = "Paper or ink"
rows = 5
"""


class FormProjection(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        (self.root / "sample.py").write_text(SOURCE)
        (self.root / "sample.hug.toml").write_text(SETTINGS)

    def inspect(self, name, *options):
        result = subprocess.run(
            [CLI, "inspect", f"sample.py:{name}", *options],
            check=False,
            cwd=self.root,
            env={**os.environ, "HUG_PYTHON": str(self.root / "missing")},
            capture_output=True,
            text=True,
            timeout=10,
        )
        self.assertFalse((self.root / "imported").exists())
        return result

    def test_same_inert_controls(self):
        for name in ("plain", "print_run"):
            raw = self.inspect(name, "--surface")
            self.assertEqual(raw.returncode, 0, raw.stderr)
            facts = json.loads(self.inspect(name, "--presentation", "--json").stdout)
            doc = from_inspection(facts)
            self.assertEqual(doc, json.loads(raw.stdout))
            self.assertNotIn("HIDDEN", raw.stdout)
            self.assertNotIn("docstring", raw.stdout)
            self.assertNotIn("sample.py", raw.stdout)
            form = doc["root"]["children"][1]
            self.assertIsNone(form["action"])
            self.assertEqual(inferred(facts), form)
            save(doc, self.root / "surface.json")
        self.assertEqual(doc["title"], "Estimate")
        self.assertEqual(form["button"], "Review")
        self.assertEqual(
            [f["control"] for f in form["fields"]],
            ["number", "number", "select", "select", "textarea", "text"],
        )
        self.assertEqual(form["fields"][0]["numericHint"], 25)
        self.assertEqual(form["fields"][4]["hint"], "Paper or ink")
        self.assertEqual(form["fields"][4]["rows"], 5)
        self.assertEqual(form["fields"][4]["label"], "Print instructions")
        with self.assertRaisesRegex(ValueError, "same-origin"):
            inferred(facts, action="https://elsewhere.invalid/post")
        form["action"] = "/api/print"
        save(doc, self.root / "surface.json")
        with self.assertRaisesRegex(ValueError, "connected form"):
            build(self.root, "linux", self.root / "out")
        self.assertFalse((self.root / "out").exists())

    def test_local_calendar_and_clock_controls(self):
        raw = self.inspect("pickup", "--surface")
        self.assertEqual(raw.returncode, 0, raw.stderr)
        self.assertNotIn("2024", raw.stdout)
        facts = json.loads(self.inspect("pickup", "--json", "--presentation").stdout)
        model = from_inspection(facts)
        self.assertEqual(model, json.loads(raw.stdout))
        fields = model["root"]["children"][1]["fields"]
        self.assertEqual(
            [(f["type"], f["control"], f["required"]) for f in fields],
            [
                ("date", "date", True),
                ("time", "time", True),
                ("datetime", "datetime-local", False),
                ("date", "date", False),
            ],
        )
        self.assertTrue(fields[2]["nullable"])
        edit = {"label": "Pickup deadline", "hint": "Local time"}
        style = {
            "tokens": {},
            "version": model["version"],
            "fields": {"pickup.until": edit},
        }
        apply_style(model, style)
        self.assertEqual(fields[2]["label"], "Pickup deadline")
        edit["control"] = "text"
        with self.assertRaises(ValueError):
            apply_style(model, style)
        facts["fields"][2]["control"] = "date"
        with self.assertRaises(ValueError):
            from_inspection(facts)
        fields[2]["control"] = "date"
        with self.assertRaises(ValueError):
            save(model, self.root / "surface.json")

    def test_public_text_choices_and_locked_binding(self):
        model = json.loads(self.inspect("paper", "--surface").stdout)
        raw = json.loads(self.inspect("paper", "--json", "--presentation").stdout)
        self.assertEqual(model, from_inspection(raw))
        fields = model["root"]["children"][1]["fields"]
        self.assertEqual(fields[0]["choices"], ["Recycled", "Gloss"])
        self.assertEqual(fields[1]["choices"], ["Matte", "Satin"])
        self.assertFalse(fields[1]["required"])
        self.assertNotIn("default", fields[1])
        style = {
            "tokens": {},
            "version": model["version"],
            "fields": {"paper.finish": {"label": "Texture"}},
        }
        apply_style(model, style)
        self.assertEqual(fields[1]["label"], "Texture")
        style["fields"]["paper.finish"]["control"] = "textarea"
        with self.assertRaises(ValueError):
            apply_style(model, style)
        raw["fields"][0]["choices"] = ["Cafe\u0301", "Matte"]
        self.assertEqual(
            from_inspection(raw)["root"]["children"][1]["fields"][0]["choices"],
            ["Cafe\u0301", "Matte"],
        )
        for options in [
            None,
            [],
            ["", "a"],
            ["a", "a"],
            [1],
            ["a\n"],
            ["\u200b"],
            ["\u202eabc"],
            ["\ufffd"],
            ["\u115f"],
            ["\u2800"],
            [" \u3164\u034f"],
            ["\u034f"],
        ]:
            fields[0]["choices"] = options
            raw["fields"][0]["choices"] = options
            with self.assertRaises(ValueError):
                save(model, self.root / "bad.json")
            with self.assertRaises(ValueError):
                from_inspection(raw)
        for name in ("empty", "restricted", "altered"):
            with self.subTest(name=name):
                result = self.inspect(name, "--surface")
                self.assertNotEqual(result.returncode, 0)
                self.assertNotIn("HIDDEN", result.stdout + result.stderr)

    def test_nullable_controls_preserve_default_and_public_limits(self):
        for name in ("nullable", "options"):
            model = json.loads(self.inspect(name, "--surface").stdout)
            facts = json.loads(self.inspect(name, "--json", "--presentation").stdout)
            self.assertEqual(model, from_inspection(facts))
            self.assertNotIn("HIDDEN", json.dumps(model))
            fields = model["root"]["children"][1]["fields"]
            self.assertTrue(all(f["nullable"] is True for f in fields))
        self.assertEqual([f["required"] for f in fields], [True] * 4 + [False] * 3)
        self.assertEqual(fields[1]["bounds"], bounds("int", ge=1))
        self.assertEqual(fields[4]["choices"], ["default", "none"])
        apply_style(
            model,
            {
                "version": model["version"],
                "tokens": {},
                "fields": {"options.note": {"control": "textarea", "label": "Message"}},
            },
        )
        self.assertEqual(fields[0]["control"], "textarea")
        self.assertIs(fields[0]["nullable"], True)
        for bad in [0, 1, "true", None]:
            fields[0]["nullable"] = bad
            with self.assertRaises(ValueError):
                save(model, self.root / "bad.json")

    def test_journal_cannot_queue_null_transactions(self):
        form = inferred(
            json.loads(self.inspect("options", "--json", "--presentation").stdout)
        )
        form.update(kind="register", items=[], action="/api/record")
        form["fields"] = [
            {
                "name": "label",
                "label": "Item",
                "type": "str",
                "required": True,
                "control": "text",
            },
            {
                "name": "cents",
                "label": "Amount",
                "type": "int",
                "required": True,
                "control": "number",
                "nullable": True,
            },
        ]
        model = json.loads(self.inspect("notes", "--surface").stdout)
        model["root"]["children"][1] = form
        with self.assertRaisesRegex(ValueError, "Register entries"):
            save(model, self.root / "invalid.json")
        form["fields"][1]["nullable"] = False
        save(model, self.root / "valid.json")

    def test_denials_without_source_values(self):
        for name, flags in (
            ("hidden", []),
            ("secret", []),
            ("unsafe", []),
            ("plain", ["--examples"]),
            ("plain", ["--data"]),
        ):
            with self.subTest(name=name, flags=flags):
                result = self.inspect(name, "--surface", *flags)
                self.assertNotEqual(result.returncode, 0)
                self.assertEqual(result.stdout, "")
                self.assertNotIn("HIDDEN", result.stderr)
                self.assertNotIn("_private", result.stderr)
        facts = json.loads(self.inspect("print_run", "--json", "--presentation").stdout)
        facts["presentation"]["order"]["value"].pop()
        with self.assertRaises(ValueError):
            from_inspection(facts)

    def test_rules_are_preserved_or_refused_by_both_paths(self):
        for name in ("hidden", "timed", "nonempty", "timer", "order"):
            with self.subTest(name=name):
                self.assertNotEqual(self.inspect(name, "--surface").returncode, 0)
                raw = self.inspect(name, "--json", "--presentation").stdout
                self.assertNotIn('"_private"', raw)
                with self.assertRaises(ValueError):
                    inferred(json.loads(raw), action="/api/sample")
        model = json.loads(self.inspect("notes", "--surface").stdout)
        self.assertEqual(model["root"]["children"][1]["fields"][0]["rows"], 5)

    def test_bounds_share_the_binder_and_survive_layout_overrides(self):
        explicit = [
            bounds("str", min=2, max=18),
            bounds("float", gt=0.5, lt=20),
            bounds("int", ge=1, le=5),
        ]
        source = self.inspect("limits", "--surface")
        self.assertEqual(source.returncode, 0, source.stderr)
        model = json.loads(source.stdout)
        facts = json.loads(self.inspect("limits", "--json", "--presentation").stdout)
        self.assertEqual(from_inspection(facts), model)
        fields = model["root"]["children"][1]["fields"]
        self.assertEqual([field["bounds"] for field in fields], explicit)
        self.assertEqual(fields[-1]["numericHint"], 3)
        style = {
            "version": model["version"],
            "tokens": {},
            "fields": {"limits.title": {"label": "Paper", "control": "textarea"}},
        }
        apply_style(model, style)
        self.assertEqual(fields[0]["control"], "textarea")
        self.assertEqual(fields[0]["bounds"], explicit[0])
        style["fields"]["limits.title"]["bounds"] = {}
        with self.assertRaises(ValueError):
            apply_style(model, style)
        for bad in [
            {**explicit[0], "requirement": "anything"},
            {**explicit[0], "limits": {"min": 8, "max": 1}},
            {**explicit[0], "limits": {"min": True}},
            explicit[1],
        ]:
            fields[0]["bounds"] = bad
            with self.assertRaises(ValueError):
                save(model, self.root / "bad.json")
        for bad in [{"ge": 1, "lt": 1}, {"gt": 2**53}, {"ge": True}, {"lt": 1.5}]:
            with self.assertRaises(ValueError):
                bounds("int", **bad)
        facts["fields"][0]["bounds"]["limits"]["max"] = 2**53
        with self.assertRaises(ValueError):
            from_inspection(facts)

    def test_native_grants_require_exact_reviewed_routes(self):
        from hug.surface.distribution import _form_endpoints

        route = "/api/print"
        url = "https://orders.example:8443" + route
        local = "http://127.0.0.1:8731" + route
        for endpoint in (url, local):
            self.assertEqual(_form_endpoints({route}, [endpoint]), {route: endpoint})
        for urls in (
            [],
            [url, url],
            [url, local],
            [url + "/extra"],
            [url + "?password=no"],
            [url + "#fragment"],
            ["http://example.org" + route],
            ["http://127.0.0.1" + route],
            ["https://user:secret@example.org" + route],
            ["https://example.org:65536" + route],
            ["https://example.org/api/other"],
            ["https://example.org/../api/print"],
        ):
            with self.subTest(urls=urls), self.assertRaises(ValueError):
                _form_endpoints({route}, urls)
        save(
            json.loads(self.inspect("plain", "--surface").stdout),
            self.root / "surface.json",
        )
        for platform in ("web", "linux"):
            with self.assertRaises(ValueError):
                build(self.root, platform, self.root / "out", trusted_actions=[url])
            self.assertFalse((self.root / "out").exists())

    def test_reject_invalid_background_before_native_staging(self):
        from hug.surface import document, node

        model = document(
            "scene",
            "Scene",
            node("column"),
            tokens={"backgroundImage": "sky.png"},
            app_id="org.hugtrial.scene",
        )
        save(model, self.root / "surface.json")
        with self.assertRaisesRegex(ValueError, "regular asset"):
            build(self.root, "linux", self.root / "runner")
        (self.root / "sky.png").write_bytes(b"not an image")
        with self.assertRaisesRegex(ValueError, "signature"):
            build(self.root, "linux", self.root / "runner")
        self.assertFalse((self.root / "runner").exists())

    def test_journal_requires_granted_action_even_with_a_matching_feed(self):
        ledger = Path(__file__).resolve().parents[1] / "examples/unique/ledger"
        for grants in ({}, {"trusted_feeds": ["http://127.0.0.1:8731/api/record"]}):
            with self.assertRaisesRegex(ValueError, "--trusted-action"):
                build(ledger, "linux", self.root / "out", **grants)
            self.assertFalse((self.root / "out").exists())

    def test_feed_and_form_grants_are_separate(self):
        from hug.surface import document, node
        from hug.surface.distribution import _form_endpoints

        route = "/api/sample"
        local = "http://127.0.0.1:8732" + route
        save(
            document(
                "pulse",
                "Pulse",
                node("feed", action=route, unit="Load"),
                app_id="org.hugtrial.pulse",
            ),
            self.root / "surface.json",
        )
        self.assertEqual(_form_endpoints({route}, [local], feed=True), {route: local})
        with self.assertRaisesRegex(ValueError, "scale"):
            document(
                "pulse",
                "Pulse",
                node("feed", action=route, unit="Load", scale="unknown"),
            )
        for options in (
            {},
            {"trusted_actions": [local]},
            {"trusted_feeds": [local, local]},
            {"trusted_feeds": [local + "?key=secret"]},
            {"trusted_feeds": ["http://example.test" + route]},
        ):
            with self.subTest(options=options), self.assertRaises(ValueError):
                build(self.root, "linux", self.root / "out", **options)
            self.assertFalse((self.root / "out").exists())
        with self.assertRaisesRegex(ValueError, "same-origin"):
            build(self.root, "web", self.root / "out", trusted_feeds=[local])
        result = subprocess.run(
            [CLI, "build", ".", "--platform", "linux", "--output", "out"],
            check=False,
            cwd=self.root,
            text=True,
            capture_output=True,
        )
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("--trusted-feed", result.stderr + result.stdout)
        self.assertFalse((self.root / "out").exists())
        self.assertFalse((self.root / "imported").exists())

    def test_overrides_cannot_change_binding_or_route(self):
        base = json.loads(self.inspect("print_run", "--surface").stdout)

        def style(options):
            return {
                "version": base["version"],
                "tokens": {},
                "fields": {"print_run.memo": options},
            }

        for options in (
            {"action": "/api/other"},
            {"control": "currency"},
            {"type": "int"},
            {"required": False},
            {"name": "password"},
            {"label": " "},
        ):
            with self.assertRaises(ValueError):
                apply_style(base, style(options))
        updated = apply_style(
            base, style({"label": "Note", "hint": "Paper", "control": "text"})
        )
        form = updated["root"]["children"][1]
        self.assertIsNone(form["action"])
        memo = form["fields"][4]
        self.assertNotIn("rows", memo)
        self.assertEqual(
            (memo["label"], memo["control"], memo["type"]), ("Note", "text", "str")
        )
