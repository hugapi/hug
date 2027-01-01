"""Application declarations record Python objects without changing them."""

import unittest
from dataclasses import FrozenInstanceError
from types import ModuleType

from hug._registry import bindings

import hug


def app(source, **imports):
    module = ModuleType("example")
    vars(module).update(hug=hug, **imports)
    exec(source, vars(module))  # noqa: S102 - local test fixtures only
    return module


class RegistrationTests(unittest.TestCase):
    def test_stacked_decorators_preserve_direct_python_semantics(self):
        module = app("""@hug.ui("/timer")
@hug.cli(defaults={"extra": 5})
@hug.get("/seconds")
def seconds(minutes: int, extra: int = 0):
    return minutes * 60 + extra
""")
        self.assertEqual(module.seconds(2), 120)
        self.assertEqual(vars(module.seconds), {})
        views = {item.kind: item for item in bindings(module)}
        self.assertEqual(set(views), {"cli", "ui", "get"})
        self.assertTrue(all(item.function is module.seconds for item in views.values()))
        self.assertEqual(views["ui"].line, 1)
        self.assertEqual(views["cli"].line, 2)
        self.assertEqual(views["get"].line, 3)
        self.assertEqual(views["cli"].defaults, {"extra": 5})
        self.assertEqual(views["get"].defaults, {})

    def test_external_functions_belong_only_to_the_declaring_app(self):
        reports = app("def get_settings(): raise AssertionError('invoked')")
        function = reports.get_settings
        first = app(
            'same = hug.cli(output="json")(settings)\n'
            'def add_view(): hug.get("/settings")(settings)',
            settings=function,
        )
        snapshot = bindings(first)
        second = app('hug.cli(name="view")(settings)', settings=function)
        first.add_view()
        self.assertIs(first.same, function)
        self.assertEqual(bindings(reports), ())
        self.assertEqual(len(snapshot), 1)
        self.assertEqual(len(bindings(first)), 2)
        self.assertEqual(snapshot[0].name, "get_settings")
        self.assertEqual(snapshot[0].output, "json")
        self.assertEqual(bindings(second)[0].name, "view")
        self.assertIsNone(bindings(second)[0].output)
        self.assertEqual(vars(function), {})

    def test_snapshots_preserve_empty_selections_and_false_defaults(self):
        module = app("""def item(active=True): pass
hug.get("/all")(item)
hug.post("/all", include=[])(item)
fields = ["name"]
hug.get("/names", include=fields)(item)
fields.clear()
options = {"active": False}
hug.cli(defaults=options)(item)
options.clear()
""")
        all_fields, empty, selected, command = bindings(module)
        self.assertIsNone(all_fields.include)
        self.assertEqual(empty.include, ())
        self.assertEqual(selected.include, ("name",))
        self.assertIs(command.defaults["active"], False)
        with self.assertRaises(TypeError):
            command.defaults["active"] = True
        with self.assertRaises(FrozenInstanceError):
            command.name = "renamed"

    def test_duplicates_report_both_sites(self):
        for first, second, method in [
            ("get", "ui", "GET"),
            ("ui", "post", "POST"),
            ("post", "post", "POST"),
            ("cli", "cli", "CLI"),
        ]:
            with self.subTest(first=first, second=second):
                name = "quote" if method == "CLI" else "/quote"
                with self.assertRaisesRegex(
                    ValueError, f"{method} {name} at lines 2 and 4"
                ):
                    app(f"""def f(): pass
hug.{first}("{name}")(f)

hug.{second}("{name}")(f)
""")

    def test_invalid_options_are_rejected_before_registration(self):
        with self.assertRaises(TypeError):
            hug.get("/people", include="name")
        for include in (["name", "name"], ["_private"], [1]):
            with self.subTest(include=include), self.assertRaises(ValueError):
                hug.get("/people", include=include)
        with self.assertRaises(ValueError):
            hug.cli(defaults={"value": []})
        with self.assertRaises(ValueError):
            hug.cli(output="unknown")
        with self.assertRaises(ValueError):
            hug.ui(path="relative")


if __name__ == "__main__":
    unittest.main()
