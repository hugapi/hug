"""The installed Python SDK reads the native catalog without executing a module."""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from contextlib import chdir
from pathlib import Path
from unittest.mock import patch

from hug import docs, library


class LibraryAPI(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.enterContext(chdir(self.root))
        self.enterContext(
            patch.dict(
                os.environ,
                PATH=str(self.root),
                HUG_PYTHON="missing",
                VIRTUAL_ENV="missing",
            )
        )
        self.exe = docs._executable()
        # A PATH search or a relative program name would fail here.
        impostor = self.root / self.exe.name
        impostor.write_text("not an executable")
        impostor.chmod(0o755)

    def test_interpreter_forms_retain_unavailable_and_deny_local_shadowing(self):
        self.assertIn("math", {r["name"] for r in library.forms("stdlib")["modules"]})
        (sqrt,) = library.forms("math.sqrt")["symbols"]
        self.assertEqual(sqrt["parameters"][0]["control"], "number")
        self.assertFalse(sqrt["reason"])
        (system,) = library.forms("os.system")["symbols"]
        self.assertTrue(system["reason"])
        Path("math.py").write_text("raise AssertionError")
        with self.assertRaisesRegex(ValueError, "shadows"):
            library.forms("math.sqrt")
        for name in ("_hidden", "../math", None, "math.__dict__"):
            with self.assertRaises(ValueError):
                library.forms(name)

    def test_browse_nested_project_and_reexport_without_import_or_invocation(self):
        package = self.root / "Local project" / "parcels"
        package.mkdir(parents=True)
        marker = self.root / "canary"
        (package / "__init__.py").write_text(
            f"from pathlib import Path\nPath({str(marker)!r}).touch()\n"
            "from .prices import estimate as quote\n__all__ = ['quote']\n"
        )
        source = package / "prices.py"
        source.write_text(
            "raise RuntimeError()\ndef estimate(weight): return weight / 2\n"
        )
        target = "parcels.quote"
        report = library.browse(target, root=package.parent)
        output = subprocess.check_output(
            [self.exe, "library", target, "--json", "--root", package.parent],
            env=dict(os.environ, HUG_PYTHON=sys.executable),
        )
        self.assertEqual(report, json.loads(output))
        self.assertEqual(report["function"], "quote")
        self.assertEqual(report["modules"][0]["name"], "parcels.prices")
        entry = report["callables"][0]
        self.assertEqual(entry["origin"], "parcels.prices.estimate")
        self.assertIsNone(entry["fields"][0]["type"])
        self.assertEqual(entry["suggestions"][0]["annotation"], "float")
        self.assertNotIn(str(self.root), json.dumps(report))
        source.write_text("def estimate(weight: int, size: str): return weight\n")
        updated = library.browse(target, root="Local project")
        self.assertNotEqual(report["revisions"], updated["revisions"])
        self.assertEqual(
            updated["callables"][0]["signature"], "(weight: int, size: str)"
        )
        self.assertFalse(marker.exists())

    def test_only_returns_one_public_alias_without_sibling_evidence(self):
        Path("prices.py").write_text(
            "from localrates import estimate as quote\n"
            "from unused import estimate as second\n"
        )
        Path("localrates.py").write_text(
            "raise RuntimeError()\ndef estimate(weight): return weight / 2\n"
        )
        Path("unused.py").write_text("def estimate(x): return x\n")
        result = library.browse("prices.quote", root=".", only=True)
        self.assertEqual(result["function"], "quote")
        (item,) = result["callables"]
        self.assertEqual(item["origin"], "localrates.estimate")
        self.assertNotIn("review", item)
        self.assertNotIn("unused", json.dumps(result))
        for target in ("prices", "prices.invalid", "prices._private"):
            with self.subTest(target=target), self.assertRaises(ValueError):
                library.browse(target, root=".", only=True)

    def test_interpreter_roots_and_ambiguity_never_fall_back(self):
        standard = library.browse("calendar.isleap")
        self.assertEqual(standard["kind"], "stdlib")
        Path("calendar.py").write_text("def isleap(value): raise RuntimeError()\n")
        with self.assertRaisesRegex(ValueError, "Multiple library origins") as error:
            library.browse("calendar.isleap")
        self.assertNotIn(str(self.root), str(error.exception))
        self.assertEqual(library.browse("calendar", root=".")["kind"], "project")
        with self.assertRaises(ValueError):
            library.browse("colorsys", root=".")
        with self.assertRaises(ValueError):
            library.browse("calendar.missing", root=".")

    def test_missing_wheel_executable_and_invalid_names_never_search_path(self):
        with patch("hug.library.subprocess.run") as run:
            for name in (
                "--help",
                "",
                "_private",
                "calendar._private",
                "a..b",
                "../file",
                "a()",
            ):
                with self.subTest(name=name), self.assertRaises(ValueError):
                    library.browse(name)
            with (
                patch.object(docs, "__file__", str(self.root / "target/hug/docs.py")),
                self.assertRaises(FileNotFoundError),
            ):
                library.browse("calendar")
            run.assert_not_called()

    def test_malformed_or_wrong_snapshot_is_never_returned(self):
        for data in (
            b"canary",
            b'{"version":2,"target":"calendar","callables":[]}',
            b'{"version":1,"target":"other","callables":[]}',
        ):
            result = subprocess.CompletedProcess([], 0, stdout=data)
            with (
                patch("hug.library.subprocess.run", return_value=result),
                self.assertRaisesRegex(RuntimeError, "Reinstall"),
            ):
                library.browse("calendar")

    def test_timeout_does_not_expose_arguments(self):
        with (
            patch(
                "hug.library.subprocess.run",
                side_effect=subprocess.TimeoutExpired(["private-canary"], 15),
            ),
            self.assertRaises(TimeoutError) as error,
        ):
            library.browse("calendar")
        self.assertNotIn("private-canary", str(error.exception))

    def test_project_catalog_applies_exclusions_to_children_and_aliases(self):
        package = Path("parcels")
        package.mkdir()
        (package / "__init__.py").write_text(
            'from pathlib import Path\nPath("imported").touch()\n'
            "from .rates import price as quote\n"
            "from .build.rates import price as old\n"
            "__all__ = ['quote', 'old']\n"
        )
        (package / "rates.py").write_text("def price(weight: int): return weight\n")
        for name in ("build", "dist", "node_modules", "environment"):
            folder = package / name
            folder.mkdir()
            (folder / "rates.py").write_text("def price(cached_value): pass\n")
        (package / "environment/pyvenv.cfg").touch()

        flags = ["--project", "--root", ".", "--json"]
        report = json.loads(
            subprocess.check_output([self.exe, "library", "parcels", *flags])
        )
        self.assertEqual([m["name"] for m in report["modules"]], ["parcels.rates"])
        (entry,) = report["callables"]
        self.assertEqual(entry["name"], "quote")
        self.assertEqual(entry["origin"], "parcels.rates.price")
        self.assertNotIn("cached_value", json.dumps(report))
        selected = json.loads(
            subprocess.check_output([self.exe, "library", "parcels.rates", *flags])
        )
        self.assertIsNone(selected["function"])
        self.assertRegex(selected["module_review"], r"^[0-9a-f]{16}$")
        ordinary = library.browse("parcels", root=".")
        self.assertEqual({c["name"] for c in ordinary["callables"]}, {"old", "quote"})
        for target in (
            "parcels.build.rates",
            "parcels.environment.rates",
            "parcels.quote",
        ):
            with self.subTest(target=target):
                result = subprocess.run(
                    [self.exe, "library", target, *flags],
                    capture_output=True,
                    check=False,
                )
                self.assertEqual(result.returncode, 2)
                self.assertFalse(result.stdout)
        self.assertFalse(Path("imported").exists())

    def _offers(self, source, *, project=True):
        Path("offers.py").write_text(
            'from pathlib import Path\nPath("imported").touch()\n' + source
        )
        flags = ["--project"] if project else []
        data = json.loads(
            subprocess.check_output(
                [self.exe, "library", "offers", "--root", ".", "--json", *flags]
            )
        )
        self.assertFalse(Path("imported").exists())
        self.assertNotIn("canary", json.dumps(data))
        return {item["name"]: item for item in data["callables"]}

    def test_only_project_catalog_groups_direct_public_registrations(self):
        Path("rates.py").write_text(
            "import hug\n@hug.get('/rates-canary')\ndef public(): pass\n"
        )
        source = """
import hug
from rates import public as imported
__all__ = ['submit', 'view', 'quote_form', 'quote', 'imported', 'plain', 'dynamic', 'events']

@hug.get("/route-canary")
@hug.post("/write-canary", provide={"_actor": _provider_canary})
@hug.get("/second-canary")
async def submit(weight: int, *, _actor): return weight

hug.cli("command-canary")(submit)
hug.cli("extra-canary")(submit)
quote = submit

@hug.page("/page-canary", provide={"_actor": _provider_canary})
def view(*, _actor): return hug.text("Hi")

@hug.stream("/events-canary")
def events(): yield 1

@hug.ui("/ui-canary")
def quote_form(): pass

def plain(): pass
def dynamic(): pass
if enabled:
    hug.ui("/dynamic-canary")(dynamic)

@hug.get("/private-canary")
def _staff_canary(): pass

@hug.get("/omitted-canary")
def unlisted_canary(): pass
"""
        entries = self._offers(source)
        self.assertEqual(
            set(entries),
            {
                "submit",
                "view",
                "quote_form",
                "quote",
                "imported",
                "plain",
                "dynamic",
                "events",
            },
        )
        self.assertNotIn("_actor", json.dumps(entries))
        self.assertEqual(entries["quote"]["evidence"], "alias")
        self.assertEqual(entries["imported"]["evidence"], "reexport")
        surfaces = {
            name: entry["authored_surfaces"]
            for name, entry in entries.items()
            if "authored_surfaces" in entry
        }
        self.assertEqual(
            surfaces,
            {
                "submit": ["get", "post", "cli"],
                "view": ["page"],
                "quote_form": ["ui"],
                "events": ["stream"],
            },
        )
        ordinary = self._offers(source, project=False)
        self.assertEqual(ordinary.keys(), entries.keys())
        for entry in ordinary.values():
            self.assertNotIn("authored_surfaces", entry)

    def test_dynamic_hug_binding_does_not_imply_registration(self):
        entries = self._offers(
            "import hug\n@hug.cli()\ndef _hidden_canary(): pass\n"
            "if enabled: hug = other\n"
            "@hug.cli('command-canary')\ndef charge(): pass\n"
        )
        self.assertNotIn("authored_surfaces", entries["charge"])

    def test_only_project_catalog_marks_a_reviewed_local_alias_for_a_form(self):
        source = (
            "def calculate_rate(distance: int): return 2 * distance\n"
            "delivery = calculate_rate\n__all__ = ['delivery']\n"
        )
        entry = self._offers(source)["delivery"]
        self.assertEqual(entry["origin"], "offers.calculate_rate")
        self.assertTrue(entry["review"])
        self.assertIs(entry["alias_form"], True)
        self.assertNotIn("alias_form", self._offers(source, project=False)["delivery"])
        entries = self._offers(
            "def price(zone: str, weight: float, express: bool = False): return weight\n"
            "delivery = price\n"
        )
        self.assertIs(entries["delivery"]["alias_form"], True)
        self.assertFalse(entries["price"].get("alias_form"))

        # Large catalogs omit individual review tokens until a focused lookup.
        many = "def rate(distance: int): return distance\n" + "".join(
            f"delivery{i} = rate\n" for i in range(128)
        )
        entries = self._offers(many)
        self.assertEqual(len(entries), 129)
        self.assertNotIn("review", entries["delivery0"])
        self.assertFalse(entries["delivery0"].get("alias_form"))

    def test_project_alias_form_requires_an_export_and_plain_local_scalar_inputs(self):
        plain = "def quote(distance: int): return distance"
        Path("rates.py").write_text(plain)
        for source in (
            "def quote(distance): return distance",
            "def quote(distance=1): return distance",
            "def quote(distance: Distance): return distance",
            "def quote(distance: list[str]): return distance",
            "def quote(access_token: str): return 0",
            "def quote(distance: int, *, _actor): return distance",
            "def quote(distance: int, *, _internal=True): return distance",
            "import hug\n@hug.cli()\n" + plain,
            "import hug\n@hug.cli()\ndef command(): return 1\n" + plain,
            "import hug\n@hug.page('/')\ndef home(): return hug.text('Hi')\n" + plain,
            "from rates import quote",
        ):
            with self.subTest(source=source):
                entry = self._offers(
                    source + "\ndelivery = quote\n__all__ = ['delivery']\n"
                )["delivery"]
                self.assertTrue(entry["review"])
                self.assertFalse(entry.get("alias_form"))
        entries = self._offers(plain + "\ndelivery = quote\n__all__ = ['quote']\n")
        self.assertNotIn("delivery", entries)
        self.assertFalse(entries["quote"].get("alias_form"))

    def test_project_catalog_requires_explicit_root_and_source_only_mode(self):
        Path("rates.py").write_text(
            'from pathlib import Path\nPath("imported").touch()\n'
            "def price(weight): return weight\n"
        )
        for flags in (
            (),
            ("--root", ".", "--only"),
            ("--root", ".", "--inspect"),
            ("--root", ".", "--trust-library"),
            ("--root", ".", "--trust-library", "--inspect"),
            ("--root", ".", "--builtin"),
            ("--root", ".", "--library-review", "unused"),
        ):
            with self.subTest(flags=flags):
                result = subprocess.run(
                    [self.exe, "library", "rates.price", "--project", "--json", *flags],
                    env=dict(os.environ, HUG_PYTHON=sys.executable),
                    check=False,
                    capture_output=True,
                    text=True,
                )
                self.assertEqual(result.returncode, 2)
                self.assertEqual(result.stdout, "")
                self.assertIn("--project --root", result.stderr)
                self.assertFalse(Path("imported").exists())

    def test_search_is_import_free_and_keeps_module_identity(self):
        for region in ("west", "east"):
            folder = self.root / "parcel" / region
            folder.mkdir(parents=True)
            (folder / "rates.py").write_text(
                'from pathlib import Path\nPath("imported").touch()\n'
                'def quote(weight: float):\n    """Estimate postage."""\n    return weight\n'
                "def _private(): pass\n",
                encoding="utf-8",
            )
        report = library.search("POSTAGE")
        self.assertEqual(report["version"], 1)
        self.assertFalse(report["truncated"])
        self.assertEqual(
            [m["module"] for m in report["matches"]],
            ["parcel.east.rates", "parcel.west.rates"],
        )
        self.assertEqual(library.search("_private")["matches"], [])
        self.assertEqual(
            report,
            json.loads(
                subprocess.check_output(
                    [self.exe, "library", "--search", "quote", "--json"]
                )
            ),
        )
        for unsafe in ("--inspect", "--trust-library", "--builtin", "--only"):
            result = subprocess.run(
                [self.exe, "library", "--search", "quote", unsafe],
                check=False,
                capture_output=True,
            )
            self.assertEqual(result.returncode, 2)
        self.assertFalse((self.root / "imported").exists())

    def test_search_rejects_malformed_queries_before_launch(self):
        with patch("hug.library.subprocess.run") as run:
            for query in ("", "   ", "x" * 129, "one\ntwo"):
                with self.assertRaises(ValueError):
                    library.search(query)
            run.assert_not_called()
