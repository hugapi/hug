"""Carry real shipping quotes through both installed editors and both runtimes."""

import json
import os
import subprocess
import sys
import tempfile
import tomllib
import unittest
from pathlib import Path

from PySide6.QtWidgets import QApplication, QComboBox, QPushButton

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / "tests"))
import qt_desktop
from test_runtime import EXAMPLES, HUG, NAME, SUFFIX, environment, server


class Shipping(unittest.TestCase):
    wait = qt_desktop.Desktop.wait
    type_text = qt_desktop.Desktop.type_text
    review = qt_desktop.Desktop.review

    @classmethod
    def setUpClass(cls):
        if os.getenv("QT_QPA_PLATFORM") != "offscreen":
            raise RuntimeError("Set QT_QPA_PLATFORM=offscreen.")
        cls.app = QApplication.instance() or QApplication([])
        if cls.app.platformName() != "offscreen":
            raise RuntimeError("Run in a fresh offscreen process.")
        cls.python = os.environ.get("GUIBUILDER_HUG_ONLY_PYTHON", sys.executable)
        cls.hug = Path(cls.python).with_name("hug" + SUFFIX)
        if cls.hug.read_bytes() != HUG.read_bytes():
            raise RuntimeError("Use the same hug wheel in both environments.")

    def browser(self, url, mode):
        process = subprocess.run(
            [
                os.getenv("HUG_STUDIO_BROWSER_PYTHON", sys.executable),
                "-IB",
                HERE / "native_shipping_web.py",
                mode,
                self.example,
            ],
            input=url.geturl(),
            text=True,
            capture_output=True,
            timeout=45,
            check=False,
        )
        error = process.stderr
        if url.fragment:
            error = error.replace(url.fragment, "[session]")
        self.assertEqual(process.returncode, 0, error)

    def edit(self):
        w = qt_desktop.Desktop.open(self, self.example + "/file.py", NAME)
        self.addCleanup(w.watch.stop)
        self.addCleanup(w.preview_timer.stop)
        self.assertFalse(w.canvas.findChild(QPushButton, "submit").isEnabled())
        if self.example == "express":
            speed = w.canvas.findChild(QComboBox, "speed")
            self.assertFalse(speed.isEnabled())
            self.assertEqual(speed.currentText(), "standard")
        self.type_text("label", "Weight (kg)")
        self.type_text("hint", "Include packaging.")
        w.select("@form")
        self.type_text("title", "Parcel costs")
        settings = self.path.with_suffix(".hug.toml")
        self.review("Include packaging.", False)
        self.assertTrue(w.draft.dirty)
        self.assertFalse(settings.exists())
        self.review("Parcel costs")
        authored = {
            "title": "Parcel costs",
            "fields": {
                "weight": {"label": "Weight (kg)", "hint": "Include packaging."}
            },
        }
        self.assertEqual(tomllib.loads(settings.read_text()), {NAME: authored})
        with server(
            self.path.parent,
            HUG,
            "design",
            "--web",
            "--no-open",
            NAME,
            python=sys.executable,
        ) as url:
            self.browser(url, "edit")
        authored.update(button="Get quote", result_label="Quote <USD>")
        self.wait(lambda: not w.pending and w.draft.overrides == authored)
        self.assertEqual(w.rows["@button"].text(0), "Get quote")
        self.assertEqual(w.rows["@result"].text(0), "Quote <USD>")
        self.assertEqual(tomllib.loads(settings.read_text()), {NAME: authored})
        self.assertEqual(self.path.read_bytes(), self.original)
        self.assertEqual(set(self.path.parent.iterdir()), {self.path, settings})
        return settings.read_bytes()

    def replay(self, package):
        """Check the authored settings independently with both fixture adapters."""
        fixture = package / f"file.{NAME}.hug.json"
        abroad = {"weight": "10", "international": True}
        quotes = [({"weight": "10"}, 12.5), (abroad, 45)]
        if self.example == "express":
            quotes.append(({**abroad, "speed": "express"}, 53))
        original = {p: p.read_bytes() for p in package.iterdir()}
        for renderer, python in (
            ("native", self.python),
            ("browser", os.getenv("HUG_STUDIO_BROWSER_PYTHON", sys.executable)),
        ):
            cli = Path(python).with_name("hug" + SUFFIX)
            self.assertEqual(cli.read_bytes(), HUG.read_bytes())
            cases = [{renderer: values, "expect": answer} for values, answer in quotes]
            cases.append(
                {
                    renderer: {"weight": ""},
                    "error": {"field": "weight", "code": "required"},
                }
            )
            fixture.write_text(
                json.dumps({"version": 1, "cases": cases}), encoding="utf-8"
            )
            run = subprocess.run(
                [cli, "test", NAME, "--interfaces"],
                cwd=package,
                check=False,
                env=environment(python),
                capture_output=True,
                text=True,
                timeout=60,
            )
            self.assertEqual(run.returncode, 0, run.stderr + run.stdout)
            for index in range(1, len(cases) + 1):
                self.assertIn(f"case {index} {renderer}: PASS", run.stdout)
            fixture.unlink()
            self.assertEqual({p: p.read_bytes() for p in package.iterdir()}, original)

    def run_quotes(self, example):
        self.example = example
        settings = self.edit()
        source = (EXAMPLES / example / "file.py").read_bytes()
        self.assertEqual(self.original, qt_desktop.MARKER + source)
        with tempfile.TemporaryDirectory(prefix="Quote ") as directory:
            root = Path(directory)
            package = root / "parcel"
            package.mkdir()
            module = package / "file.py"
            module.write_bytes(source)
            companion = package / "file.hug.toml"
            companion.write_bytes(settings)
            self.replay(package)
            with server(
                root, self.hug, "ui", "--web", "--no-open", NAME, python=self.python
            ) as url:
                self.browser(url, "live")
            self.assertEqual(module.read_bytes(), source)
            self.assertEqual(companion.read_bytes(), settings)
            (package / "__init__.py").write_bytes(
                (HERE / "native_shipping_window.py").read_bytes()
            )
            process = subprocess.run(
                [self.hug, "ui", "--native", NAME],
                cwd=root,
                env=environment(self.python),
                capture_output=True,
                text=True,
                check=False,
                timeout=20,
            )
            self.assertEqual(process.returncode, 0, process.stderr)
            self.assertEqual(module.read_bytes(), source)
            self.assertEqual(companion.read_bytes(), settings)
            reports = json.loads((root / "observed.json").read_text(encoding="utf-8"))
        return reports

    def test_shipping(self):
        self.assertEqual(self.run_quotes("shipping"), [])

    def test_express(self):
        reports = self.run_quotes("express")
        self.assertEqual(
            reports[0], ["escape", "express", "standard", [], "standard", "45.0"]
        )
        self.assertEqual(
            reports[-1], ["keyboard", "express", "standard", [1], "express", "53.0"]
        )
        for detail in reports:
            print("popup, current row, old value, activation, value, result", detail)


if __name__ == "__main__":
    unittest.main()
