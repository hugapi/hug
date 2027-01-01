"""The Python core and the Rust binder read and judge the same values alike.

The corpus compares whole interfaces. This compares the rules themselves, on
many more spellings. The core is loaded from its source folder under another name,
as it runs without hug-dev.
"""

import ast
import importlib.util
import json
import random
import sys
import unittest
from datetime import date, datetime, time
from pathlib import Path
from typing import Annotated

import hug
from hug import types

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "packages/core/hug"


def load():
    spec = importlib.util.spec_from_file_location(
        "hug_shared_core",
        SOURCE / "__init__.py",
        submodule_search_locations=[str(SOURCE)],
    )
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    module._dev = None  # The core alone, as without hug-dev.
    return module


core = load()
SPACES = ("\x1c", "\x85", "\xa0", "\u200b", "\u2003", "\ufeff", "\t", " ", "\x00")


def function(hint):
    def probe(*, value) -> str:
        return repr(value)

    probe.__annotations__["value"] = hint
    return probe


class SameRules(unittest.TestCase):
    """Each side says only whether it took the value, and what it became."""

    def compare(self, native, python, values, *, command=False):
        group = hug.Group()
        if command:
            group.cli("probe", output="json")(function(native))
            runner = hug.CliRunner(group)
        else:
            group.post("/probe")(function(native))
            runner = hug.TestClient(group)
            runner.__enter__()
            self.addCleanup(runner.__exit__, None, None, None)
        mine = core.prepare(function(python))
        for value in values:
            try:
                expected = mine.call({"value": value}, "text" if command else "json")
            except core.InputError:
                expected = None
            if command:
                result = runner.invoke(["probe", f"--value={value}"])
                self.assertIn(result.exit_code, (0, 2), (value, result.stderr))
                found = json.loads(result.stdout) if result.exit_code == 0 else None
            else:
                result = runner.post("/probe", json={"value": value})
                self.assertIn(result.status_code, (200, 400), value)
                found = result.data if result.status_code == 200 else None
            self.assertEqual(found, expected, ascii(value))

    def test_addresses(self):
        rng = random.Random(1)
        pieces = ["a", "B9", ".", "..", "-", "@", "é", "+", "_", " ", "example", ".org"]
        values = ["".join(rng.choices(pieces, k=rng.randint(1, 7))) for _ in range(400)]
        values += ["a@b.co", "a.b+c@x-y.example.org", "a@-b.co", "a@b-.co", "a@b"]
        values += ["a" * 64 + "@b.co", "a" * 65 + "@b.co", "a@" + "b" * 63 + ".co"]
        values += ["a@" + "b" * 64 + ".co", "a@" + ".".join(["b" * 50] * 5)]
        mark = Annotated[str, hug.Email()], Annotated[str, core.Email()]
        self.compare(*mark, values)

    def test_blank_text(self):
        rng = random.Random(2)
        values = [*SPACES, "", "a"]
        values += ["".join(rng.choices(SPACES, k=3)) for _ in range(60)]
        mark = Annotated[str, hug.NonEmpty()], Annotated[str, core.NonEmpty()]
        self.compare(*mark, values)

    def test_blank_means_the_same_to_required_if(self):
        for value in (*SPACES, "", "a", "\x1c a"):
            filled = core._rules.Dependency("required_if", "gift", "note")
            note = core.prepare(function(Annotated[str, core.NonEmpty()]))
            try:
                note.call({"value": value}, "json")
                expected = True
            except core.InputError:
                expected = False
            self.assertEqual(filled(gift=True, note=value), expected, ascii(value))

    def test_a_float_accepts_any_whole_number_it_can_reach(self):
        edges = [2**53 + 1, 2**53 + 2, 2**63 - 1, 2**63, 2**64, 2**64 + 1, 2**70 + 1]
        values = [*edges, *(-n for n in edges), 10**22, 10**23, 0.1, 2.0**70]
        self.compare(float, float, values)
        self.compare(float, float, map(repr, values), command=True)
        self.assertEqual(types._float(2**53 + 1), 2.0**53)
        for large in (10**400, -(10**400)):
            self.assertRaises(ValueError, types._float, large)

    def test_length_counts_code_points(self):
        rng = random.Random(3)
        values = ["".join(rng.choices("aé👋\u0301 ", k=n % 9)) for n in range(60)]
        for limits in ({"min": 2}, {"max": 5}, {"min": 2, "max": 5}):
            self.compare(
                Annotated[str, hug.Length(**limits)],
                Annotated[str, core.Length(**limits)],
                values,
            )

    def test_numbers(self):
        values = [-3, 0, 1, 2, 9, 10, 11, 2**53, 2**63 - 1, True, None, "1", 1.5, [1]]
        for limits in ({"ge": 1}, {"gt": 1, "lt": 10}, {"le": 9}, {"ge": -3, "le": 0}):
            for kind in (int, float):
                with self.subTest(limits=limits, kind=kind):
                    self.compare(
                        Annotated[kind, hug.Range(**limits)],
                        Annotated[kind, core.Range(**limits)],
                        values,
                    )

    def test_calendar(self):
        rng = random.Random(4)
        days = [f"{rng.choice((0, 1, 1900, 2000, 2024, 2100)):04}-{rng.randint(0, 13):02}"
                f"-{rng.randint(0, 32):02}" for _ in range(250)]  # fmt: skip
        days += ["2024-2-3", "20240203", "2024-W05-1", "2024-02-03 ", "٢٠٢٤-02-03", ""]
        clocks = ["09:30", "24:00", "9:30", "09:30:15", "09:30:60", "09:30:15.5"]
        clocks += ["09:30:15.123", "09:30:15.1234", "09", "0930", "09:30Z", "09:30:"]
        clocks += ["09:30+01:00", "23:59:59.999", "09:30:15.", "09:30:15,5"]
        both = [f"{day}T{clock}" for day in days[:12] for clock in clocks]
        both += ["2024-02-03 09:30", "2024-02-03", "2024-02-03t09:30"]
        self.compare(date, date, days)
        self.compare(time, time, clocks)
        zones = ["Z", "z", "+01:00", "-00:00", "+24:00", "+0100", "+01:60", "+1:00"]
        both += [f"2024-02-03T{c}{z}" for c in ("09:30", "09:30:15.5") for z in zones]
        both += ["2024-02-03T09:30:15.123456", "2024-02-03T09:30:15.1234567"]
        self.compare(datetime, datetime, both)
        # A typed datetime is local. Neither side accepts an offset there.
        self.compare(datetime, datetime, both, command=True)
        self.compare(time, time, clocks, command=True)

    def test_typed_words(self):
        words = ["true", "YES", "on", "1", "t", "y", "No", "off", "0", "f", "n", "",
                 " true ", "2", "maybe", "TRUE", "ß", "+1", "1e3", "1_0", ".5", "5.",
                 "nan", "inf", "-inf", "1e999", "0x1", "٣", "--1", "1 "]  # fmt: skip
        self.compare(float, float, words, command=True)
        self.compare(bool | None, bool | None, [w for w in words if w], command=True)


class Copies(unittest.TestCase):
    """What the separate distributions must agree on."""

    def test_shared_files_are_equal(self):
        for name in ("core", "cli", "http", "mcp"):
            self.assertEqual(
                (ROOT / "packages" / name / "LICENSE").read_bytes(),
                (ROOT / "LICENSE").read_bytes(),
            )

    def test_no_module_has_two_owners(self):
        """All of them join one package, where the first would hide the second."""
        folders = [
            SOURCE,
            ROOT / "python/_hug_dev",
            *ROOT.glob("packages/*/_hug_*/public"),
        ]
        names = [p.stem for folder in folders for p in folder.glob("[!_]*.py")]
        names += [p.stem for folder in folders for p in folder.glob("_[!_]*.py")]
        # hug-http has the part of these that works without hug-dev.
        twice = {name for name in names if names.count(name) > 1}
        self.assertEqual(twice, {"asgi", "wsgi"})

    def test_the_core_lists_what_hug_dev_adds(self):
        """Without hug-dev the core has to know the names, to say what to install."""
        from hug._names import MODULES, OWNERS, PUBLIC

        added = {*PUBLIC, *OWNERS, *MODULES}
        own = {*core._CORE, *core._INTERFACES}
        self.assertEqual(set(core._DEV.split()), added - own)
        # hug-dev has a fuller form of what hug-http and hug-mcp offer, under the same names.
        both = {
            name
            for name, owner in core._INTERFACES.items()
            if owner in ("_hug_http", "_hug_mcp")
        }
        self.assertEqual(own & {*OWNERS, *MODULES}, both, "two owners")
        self.assertLessEqual(own | added, set(dir(hug)))
        for name in sorted(own | added):
            self.assertIsNotNone(getattr(hug, name), name)

    def test_the_core_lists_the_group_settings_of_hug_dev(self):
        import inspect

        from hug import _group, _registry

        given = inspect.signature(_registry._settle).parameters
        self.assertEqual(set(given) - {"group"}, set(_group._SETTINGS))
        source = ast.parse((SOURCE / "_group.py").read_text("utf-8"))
        typed = next(
            node
            for node in ast.walk(source)
            if isinstance(node, ast.ClassDef) and node.name == "_More"
        )
        names = {n.target.id for n in typed.body if isinstance(n, ast.AnnAssign)}
        self.assertEqual(names, set(_group._SETTINGS))
        owned = {n for n, owner in _group._METHODS.items() if owner == "_hug_dev"}
        defined = {n[6:] for n in vars(_registry) if n.startswith("group_")}
        self.assertLessEqual(owned, defined)

    def test_one_copy_of_each_module(self):
        """hug-dev is reachable through hug alone, or a class would exist twice."""
        with self.assertRaises(ImportError):
            importlib.import_module("_hug_dev._registry")

    def test_stubs_follow_the_modules(self):
        """A type checker reads hug-stubs, which has to name what Python has."""
        import runpy

        stubs = runpy.run_path(str(ROOT / "tools/write_stubs.py"))
        self.assertFalse(stubs["main"](True))
        text = (ROOT / "python/hug-stubs/__init__.pyi").read_text("utf-8")
        names = set()
        for node in ast.parse(text).body:
            if isinstance(node, ast.ImportFrom):
                names |= {item.asname for item in node.names}
            elif isinstance(node, ast.Assign):
                names.add(node.targets[0].id)
        missing = {*core._CORE, *core._INTERFACES, *core._DEV.split()} - names
        self.assertEqual(missing, set())

    def test_one_version(self):
        import tomllib

        def version(path):
            return tomllib.loads((ROOT / path).read_text("utf-8"))["project"]["version"]

        expected = version("pyproject.toml")
        cli = ROOT / "packages/cli"
        self.assertEqual(version("packages/core/pyproject.toml"), expected)
        self.assertEqual(version("packages/cli/pyproject.toml"), expected)
        self.assertEqual(core.__version__, expected)
        self.assertIn(f'"{expected}"', (cli / "_hug_cli/__init__.py").read_text())
        self.assertIn(f"hug=={expected}", (cli / "pyproject.toml").read_text())


if __name__ == "__main__":
    unittest.main()
