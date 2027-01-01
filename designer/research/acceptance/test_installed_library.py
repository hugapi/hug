"""Offline wheel acceptance. Set HUG_STUDIO_WHEELS to a matching wheel pair.

The real 'hug design --web' launcher selects the root and kind. Compare the
returned catalog to the installed native pipe using the independently
located package directory. No display, browser process or Qt is required.
"""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
STUDIO = HERE.parents[1]
sys.path[:0] = [str(HERE), str(STUDIO / "tools"), str(STUDIO / "tests")]
from check_install import companions, environment
from library_explorer_fixture import PACKAGE, build, snapshot
from test_runtime import SUFFIX, api, server, source_argument

SHIPPING = "parcel_ledger.calculate_shipping"


class InstalledLibrary(unittest.TestCase):
    def setUp(self):
        wheels = Path(os.environ["HUG_STUDIO_WHEELS"]).resolve(strict=True)
        (core,) = wheels.glob("hug_dev-*.whl")
        (editor,) = wheels.glob("hug_studio-*.whl")
        base = Path(
            self.enterContext(tempfile.TemporaryDirectory(prefix="Studio library "))
        ).resolve()
        self.project = base / "empty project"
        self.project.mkdir()
        self.fixture = build(base)
        self.source = snapshot(self.fixture.source)
        venv = base / "clean venv"
        self.python, self.env, pip = environment(venv, sys.executable)
        pip(
            "install",
            "--no-index",
            "--no-deps",
            "--no-compile",
            "--quiet",
            *companions(core),
            core,
            editor,
            self.fixture.wheel,
        )
        self.env.update(
            HUG_PYTHON=str(self.python), PARCEL_LEDGER_EVENTS=str(self.fixture.events)
        )
        self.hug = self.python.with_name("hug" + SUFFIX)
        self.studio = self.python.with_name("hug-studio" + SUFFIX)
        self.tag = self.command(self.hug, "--protocol").strip()
        self.assertEqual(self.command(self.studio, "--protocol").strip(), self.tag)
        # Derive all three search roots from this venv without importing a target.
        self.site, self.standard, self.compiled = map(
            Path,
            json.loads(
                self.command(
                    self.python,
                    "-IB",
                    "-c",
                    "import json,sys,sysconfig as c; print(json.dumps(["
                    "c.get_path('purelib'), c.get_path('stdlib'), "
                    "c.get_config_var('DESTSHARED') or sys.base_prefix + '/DLLs']))",
                )
            ),
        )
        # The fixture also writes here if a launcher removes the marker variable.
        self.assertTrue(self.site.resolve(strict=True).is_relative_to(venv))
        self.fallback = self.site.parent / self.fixture.events.name
        self.fallback.mkdir()
        self.inert()

    def command(self, *argv, stdin=None):
        return subprocess.run(
            argv,
            cwd=self.project,
            env=self.env,
            check=True,
            input=stdin,
            capture_output=True,
            encoding="utf-8",
            timeout=20,
        ).stdout

    def unchanged(self):
        self.assertEqual(snapshot(self.fixture.source), self.source)
        self.assertEqual(snapshot(self.site / PACKAGE), snapshot(self.fixture.package))
        self.assertEqual(snapshot(self.project), {})

    def inert(self):
        self.assertEqual(self.fixture.imports(), [])
        self.assertEqual(self.fixture.calls(), [])
        self.assertEqual(snapshot(self.fallback), {})
        self.unchanged()

    def browse(self, target, kind, root, *children):
        views = [{"op": "library", "module": m} for m in (None, *children)]
        denied = [
            {"op": "library", "module": "parcel_ledger_missing"},
            {"op": "library", "module": target.split(".")[0] + ".missing_sibling"},
            {"op": "library", "module": "../escape"},
            {"op": "project"},
            {"op": "rescan"},
        ]
        with (
            patch.dict(os.environ, self.env, clear=True),
            server(
                self.project,
                self.hug,
                "design",
                "--web",
                target,
                "--no-open",
                python=self.python,
            ) as url,
        ):
            web = [api(url, **query) for query in views]
            for query in denied:
                api(url, **query, status=409)
        self.inert()
        self.assertEqual(web[0]["selected"], target.rsplit(".", 1)[-1])
        for page in web:
            self.assertEqual(page["kind"], kind)
            encoded_root = json.dumps(str(root), ensure_ascii=False)[1:-1]
            self.assertNotIn(encoded_root, json.dumps(page, ensure_ascii=False))
        lines = "".join(json.dumps(query) + "\n" for query in views + denied)
        native = self.command(
            self.studio,
            "--studio-native-pipe",
            "--project",
            source_argument(self.project),
            "--library",
            target,
            "--library-root",
            source_argument(root),
            "--library-kind",
            web[0]["kind"],
            "--hug",
            self.hug,
            "--hug-protocol",
            self.tag,
            stdin=lines,
        )
        replies = list(map(json.loads, native.splitlines()))
        self.assertEqual(len(replies), len(views) + len(denied))
        self.assertEqual(
            replies[: len(views)], [{"ok": True, "result": page} for page in web]
        )
        for reply in replies[len(views) :]:
            self.assertFalse(reply["ok"])
        self.inert()
        return web

    def test_installed_package_and_positive_control(self):
        with self.assertRaises(subprocess.CalledProcessError) as missing:
            self.command(
                self.hug, "library", "parcel_ledger.calculate_shiping", "--json"
            )
        self.assertIn("No matching public module", missing.exception.stderr)
        self.inert()
        home, rates, letters, labels, dispatch = self.browse(
            SHIPPING,
            "installed",
            self.site,
            "parcel_ledger.rates",
            "parcel_ledger.rates.letters",
            "parcel_ledger.labels",
            "parcel_ledger.dispatch",
        )
        (quote,) = home["callables"]
        self.assertEqual(quote["target"], SHIPPING)
        self.assertEqual(quote["origin"], "parcel_ledger.rates.parcel.quote")
        self.assertEqual(quote["evidence"], "reexport")
        self.assertEqual(
            {m["name"] for m in rates["modules"]},
            {"parcel_ledger.rates.letters", "parcel_ledger.rates.parcel"},
        )
        self.assertEqual(
            letters["callables"][0]["origin"], "parcel_ledger.rates.letters.quote"
        )
        self.assertEqual(labels["callables"][0]["fields"][0]["stub_type"], "str")
        self.assertEqual(
            [c["name"] for c in dispatch["callables"]], ["combine", "deliver"]
        )
        # Only after both viewers close, deliberately import and call the
        # unmodified installed fixture. This also proves the markers work.
        answer = self.command(
            self.python,
            "-IB",
            "-c",
            "from parcel_ledger import calculate_shipping; print(calculate_shipping(10, international=True))",
        )
        self.assertEqual(float(answer), 45.0)
        self.assertEqual(
            self.fixture.imports(),
            [PACKAGE, "parcel_ledger.rates", "parcel_ledger.rates.parcel"],
        )
        self.assertEqual(self.fixture.calls(), [quote["origin"]])
        self.unchanged()

    def test_standard_library_and_unverified_extension(self):
        for target, root, count in [
            ("calendar.isleap", self.standard, 1),
            ("colorsys.rgb_to_hsv", self.standard, 3),
            ("statistics.mean", self.standard, 1),
            ("math.sqrt", self.compiled, 0),
        ]:
            with self.subTest(target=target):
                (catalog,) = self.browse(target, "stdlib", root)
                (call,) = [c for c in catalog["callables"] if c["target"] == target]
                self.assertEqual(len(call["fields"]), count)
                if target == "calendar.isleap":
                    self.assertIn("year", [s["name"] for s in call["suggestions"]])
                if target == "colorsys.rgb_to_hsv":
                    self.assertEqual(
                        {s["name"] for s in call["suggestions"]}, {"r", "g", "b"}
                    )
                if target == "math.sqrt":
                    self.assertEqual(call["evidence"], "unverified")
                    self.assertIsNone(call["signature"])


if __name__ == "__main__":
    unittest.main()
