import json
import math
import sys
import tempfile
import unittest
from importlib.util import find_spec
from pathlib import Path
from unittest.mock import patch

from hug._object_description import SelectionError, describe
from hug._objects import ObjectSession, OneTimeRequired, StaleSource

from hug import _installed


class FormTests(unittest.TestCase):
    def setUp(self):
        self.session = ObjectSession()

    def form(self, **selection):
        result = describe(self.session, selection)
        json.dumps(result, allow_nan=False)
        return result

    def test_form_and_grant_lifetime(self):
        s = self.session
        target = {"module": "datetime", "name": "date"}
        form = self.form(**target)
        self.assertEqual(
            [f["name"] for f in form["parameters"]], ["year", "month", "day"]
        )
        self.assertTrue(all(f["control"] == "integer" for f in form["parameters"]))
        self.assertFalse(form["has_grant"])
        day = s.call(
            "datetime",
            "date",
            [2024, 2, 29],
            {},
            approval="session",
            revision=form["revision"],
        )
        self.assertTrue(self.form(**target)["has_grant"])
        method = {"token": day, "name": "replace"}
        replace = self.form(**method)
        self.assertFalse(replace["has_grant"])
        self.assertFalse(replace["requires_once"])
        self.assertEqual(replace["parameters"][0]["name"], "year")
        self.assertFalse(replace["parameters"][0]["required"])
        with self.assertRaises(StaleSource):
            s.invoke(
                day,
                "replace",
                [],
                {"year": 2028},
                approval="once",
                revision=form["revision"],
            )
        leap = s.invoke(
            day,
            "replace",
            [],
            {"year": 2028},
            approval="session",
            revision=replace["revision"],
        )
        self.assertEqual(s.value(leap).year, 2028)
        self.assertTrue(self.form(**method)["has_grant"])
        self.assertFalse(self.form(token=leap, name="replace")["has_grant"])
        s.revoke()
        self.assertFalse(self.form(**method)["has_grant"])
        s.release(day)
        with self.assertRaises(ValueError):
            self.form(**method)

    def test_overloads_and_inherited_methods(self):
        form = self.form(module="collections", name="Counter")
        self.assertEqual(
            form["signature"], form["variants"][form["variant"]]["signature"]
        )
        path = self.session.call(
            "pathlib", "PurePath", ["test.txt"], {}, approval="once"
        )
        suffix = self.form(token=path, name="with_suffix")
        self.assertEqual(suffix["parameters"][0]["control"], "text")
        self.assertIn("suffix", suffix["doc"].lower())

    def test_overload_revision_checks_only_the_selected_shape(self):
        s = self.session
        form = self.form(module="builtins", name="list")
        empty = next(v for v in form["variants"] if not v["parameters"])
        iterable = next(v for v in form["variants"] if v["parameters"])
        with self.assertRaisesRegex(SelectionError, "overload"):
            s.call(
                "builtins",
                "list",
                [[1]],
                {},
                approval="once",
                revision=empty["revision"],
            )
        self.assertEqual(s.history(), [])
        token = s.call(
            "builtins",
            "list",
            [[1]],
            {},
            approval="session",
            revision=iterable["revision"],
        )
        self.assertEqual(s.value(token), [1])
        self.assertTrue(self.form(module="builtins", name="list")["has_grant"])
        s.call("builtins", "list", [], {}, revision=empty["revision"])
        # An explicitly reviewed raw call can use another Python argument shape.
        s.call("builtins", "list", [[1]], {}, revision=form["revision"])

    def test_effects_share_enforcement(self):
        for module, name in (
            ("socket", "gethostname"),
            ("http.client", "HTTPConnection"),
            ("subprocess", "run"),
            ("builtins", "getattr"),
        ):
            with self.subTest(module=module):
                self.assertTrue(self.form(module=module, name=name)["requires_once"])
                with self.assertRaises(OneTimeRequired):
                    self.session.call(module, name, [], {}, approval="session")
        connection = self.session.call(
            "http.client", "HTTPConnection", ["example.invalid"], {}, approval="once"
        )
        self.assertTrue(self.form(token=connection, name="close")["requires_once"])
        with self.assertRaises(OneTimeRequired):
            self.session.invoke(connection, "close", [], {}, approval="session")

    def test_reviewed_and_unknown_are_distinct_from_execution_grants(self):
        s = self.session
        self.assertEqual(self.form(module="datetime", name="date")["replay"], "review")
        target = {"module": "pathlib", "name": "Path"}
        form = self.form(**target)
        self.assertEqual(form["replay"], "unknown")
        self.assertFalse(form["requires_once"])
        path = s.call("pathlib", "Path", ["sample"], {}, approval="session")
        self.assertTrue(self.form(**target)["has_grant"])
        self.assertEqual(
            self.form(token=path, name="symlink_to")["replay"], "consequential"
        )
        day = s.call("datetime", "date", [2024, 2, 29], {}, approval="once")
        self.assertEqual(self.form(token=day, name="weekday")["replay"], "review")
        s.invoke(day, "weekday", [], {}, approval="once")
        self.assertEqual(
            [item["replay"] for item in s.history()], ["unknown", "review", "review"]
        )
        self.assertEqual(s.source().count("# Effects unknown"), 1)

    def test_replaced_grant_not_advertised(self):
        s = self.session
        s.call("math", "sqrt", [4], {}, approval="session")
        with patch.object(math, "sqrt", math.floor):
            self.assertFalse(self.form(module="math", name="sqrt")["has_grant"])
            with self.assertRaises(PermissionError):
                s.call("math", "sqrt", [4], {})

    def test_invalid_selections(self):
        for selection in (
            {},
            {"module": "math", "name": "pi"},
            {"module": "math", "name": "absent"},
            {"module": "math", "token": "bad", "name": "sqrt"},
            {"module": "math", "name": "_private"},
            {"module": "bad..name", "name": "sqrt"},
            {"module": "math", "name": "password"},
        ):
            with self.subTest(selection=selection), self.assertRaises(SelectionError):
                self.form(**selection)

    @unittest.skipUnless(find_spec("PIL"), "requires Pillow")
    def test_image_methods(self):
        s = self.session
        image = s.call("PIL.Image", "new", ["RGB", [4, 4]], {}, approval="once")
        for name, parameter, control in (
            ("crop", "box", "json"),
            ("rotate", "angle", "number"),
            ("resize", "size", "json"),
        ):
            form = self.form(token=image, name=name)
            field = form["parameters"][0]
            self.assertEqual((field["name"], field["control"]), (parameter, control))
            self.assertTrue(form["doc"])
        self.assertTrue(self.form(token=image, name="save")["requires_once"])


class CatalogTests(unittest.TestCase):
    def setUp(self):
        self.session = ObjectSession()
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(_installed, "_roots", return_value=(root,)))
        self.enterContext(patch.object(sys, "path", [str(root), *sys.path]))
        self.module = "formfixture"
        self.addCleanup(sys.modules.pop, self.module, None)
        self.file = root / "formfixture.py"
        self.marker = root / "loaded"
        self.file.write_text(f"""
from pathlib import Path
Path({str(self.marker)!r}).touch()
def create(value: int=2):
    '''Return an object.'''
    return Child()
class Parent:
    def __getattribute__(self,name):
        raise AssertionError("bound a method")
    @property
    def prop(self):
        raise AssertionError("evaluated property")
    @classmethod
    def select(cls, x: 'explode()', /, *, n: int=1):
        '''Choose one.'''
        raise AssertionError("called method")
    @staticmethod
    def join(first, api_key="do-not-display"):
        raise AssertionError("called static method")
class Child(Parent):
    pass
""")

    def test_static_discovery_and_stale_selection_before_import(self):
        s = self.session
        form = describe(s, {"module": self.module, "name": "create"})
        self.assertEqual(form["doc"], "Return an object.")
        self.assertEqual(form["parameters"][0]["default"], "2")
        with self.assertRaises(PermissionError):
            s.call(self.module, "create", [], {})
        with self.assertRaises(SelectionError):
            s.call(self.module, "unlisted", [], {}, approval="once")
        self.file.write_text(self.file.read_text() + "\n# new revision")
        with self.assertRaises(StaleSource):
            s.call(
                self.module,
                "create",
                [],
                {},
                approval="once",
                revision=form["revision"],
            )
        self.assertFalse(self.marker.exists())
        self.assertNotIn(self.module, sys.modules)
        self.assertEqual(s.history(), [])

    def test_recheck_evidence_across_import(self):
        stub = self.file.with_suffix(".pyi")
        stub.write_text("def create(value: int = ...) -> int: ...")
        self.file.write_text(f"""
from pathlib import Path
Path({str(stub)!r}).write_text("def create(value: str = ...) -> str: ...")
def create(value=2):
    Path({str(self.marker)!r}).touch()
    return value
""")
        form = describe(self.session, {"module": self.module, "name": "create"})
        with self.assertRaises(StaleSource):
            self.session.call(
                self.module,
                "create",
                [],
                {},
                approval="once",
                revision=form["revision"],
            )
        self.assertIn(self.module, sys.modules)
        self.assertFalse(self.marker.exists())

    def test_shadowing_refused_before_import(self):
        other = Path(self.enterContext(tempfile.TemporaryDirectory()))
        (other / self.file.name).write_text(self.file.read_text())
        sys.path.insert(0, str(other))
        with self.assertRaises(StaleSource):
            self.session.call(self.module, "create", [], {}, approval="once")
        self.assertFalse(self.marker.exists())

    def test_inert_method_descriptions(self):
        s = self.session
        token = s.call(self.module, "create", [], {}, approval="once")
        self.assertTrue(self.marker.exists())
        form = describe(s, {"token": token, "name": "select"})
        self.assertEqual(form["doc"], "Choose one.")
        self.assertEqual(
            [p["kind"] for p in form["parameters"]], ["POSITIONAL_ONLY", "KEYWORD_ONLY"]
        )
        self.assertIn("explode()", form["signature"])
        static = describe(s, {"token": token, "name": "join"})
        self.assertEqual(static["parameters"][0]["name"], "first")
        self.assertNotIn("do-not-display", json.dumps(static))
        with self.assertRaises(SelectionError):
            describe(s, {"token": token, "name": "prop"})
        self.assertEqual(len(s.history()), 1)

    def test_shape_uses_actual_entry_point_without_unwrapping(self):
        self.file.write_text("""
from functools import wraps
def strict(value):
    raise AssertionError
@wraps(strict)
def create(*args, **kwargs):
    return Child()
class Child:
    def __init__(self, *, enabled=True):
        self.enabled = enabled
    def act(self, a, /, *, flag):
        raise TypeError("private body text")
""")
        s = self.session
        with self.assertRaisesRegex(TypeError, "not run"):
            s.call(self.module, "Child", [1], {}, approval="once")
        self.assertEqual(s.history(), [])
        t = s.call(self.module, "create", [], {}, approval="once")
        with self.assertRaisesRegex(TypeError, "not run"):
            s.invoke(t, "act", [], {"a": 1, "flag": True}, approval="once")
        self.assertIn(".create()", s.source())
        with self.assertRaisesRegex(RuntimeError, "raised TypeError"):
            s.invoke(t, "act", [1], {"flag": True}, approval="once")
        with self.assertRaises(RuntimeError):
            s.source()
        self.assertNotIn("private body text", s.source(prefix=True))

    def test_explicit_dynamic_export_is_once_only(self):
        self.file.write_text("""__all__ = ["factory"]
def __getattr__(name):
    if name == "factory":
        return lambda: 123
    raise AttributeError(name)
""")
        s = self.session
        form = describe(s, {"module": self.module, "name": "factory"})
        self.assertTrue(form["requires_once"])
        self.assertIn("reason", form)
        with self.assertRaises(OneTimeRequired):
            s.call(self.module, "factory", [], {}, approval="session")
        self.assertNotIn(self.module, sys.modules)
        token = s.call(
            self.module, "factory", [], {}, approval="once", revision=form["revision"]
        )
        self.assertEqual(s.value(token), 123)
