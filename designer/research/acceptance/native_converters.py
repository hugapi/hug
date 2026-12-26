"""Author spreadsheet and PNG converters in hug studio, then compare installed UIs."""

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import tomllib
import unittest
from base64 import b64decode
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import patch

from hug._desktop_file import FilePicker
from PySide6.QtCore import QEvent
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QFileDialog,
    QLabel,
    QPlainTextEdit,
    QPushButton,
)

from hug_studio.desktop import Studio
from hug_studio.session import Session

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parents[1] / "tests")]
import qt_desktop
from native_converter_runtime import BAD_PNG, FILE
from test_runtime import (
    EXAMPLES,
    HUG,
    SUFFIX,
    environment,
    protocol_args,
    server,
    source_argument,
)

ICON = re.search(
    r"hug run png_to_text (\S+)",
    (EXAMPLES / "image_tool/README.md").read_text(encoding="utf-8"),
)[1]


class Converters(unittest.TestCase):
    wait = qt_desktop.Desktop.wait
    type_text = qt_desktop.Desktop.type_text
    review = qt_desktop.Desktop.review

    @classmethod
    def setUpClass(cls):
        if os.getenv("QT_QPA_PLATFORM") != "offscreen":
            raise RuntimeError("Use QT_QPA_PLATFORM=offscreen")
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.root = Path(
            self.enterContext(tempfile.TemporaryDirectory(prefix="Catalog tools "))
        ).resolve()

    def files(self):
        return {p.name: p.read_bytes() for p in self.root.iterdir() if p.is_file()}

    @contextmanager
    def native(self):
        args = [
            "--source",
            source_argument(self.root / "app.py"),
            "--function",
            self.name,
            "--hug",
            str(HUG),
            *protocol_args(),
        ]
        with Session(
            HUG.with_name("hug-studio" + SUFFIX), args, native=True
        ) as session:
            w = self.window = Studio(session)
            w.show()
            try:
                self.wait(lambda: w.draft and not w.pending)
                self.assertEqual(w.draft.opened["name"], self.name)
                yield w
            finally:
                w.watch.stop()
                w.preview_timer.stop()
                w.hide()
                w.pool.waitForDone()
                w.deleteLater()
                self.app.sendPostedEvents(None, QEvent.Type.DeferredDelete)

    def inert(self, label, result_label):
        canvas = self.window.canvas
        self.assertFalse(canvas.findChild(QPushButton, "submit").isEnabled())
        result = canvas.findChild(QPlainTextEdit, "result")
        self.assertEqual(result.accessibleName(), result_label)
        self.assertEqual(result.lineWrapMode(), QPlainTextEdit.LineWrapMode.NoWrap)
        if self.kind == "csv":
            field = canvas.findChild(QPlainTextEdit, "text")
            for name, expected in (("source", "tab"), ("target", "comma")):
                control = canvas.findChild(QComboBox, name)
                self.assertFalse(control.isEnabled())
                self.assertEqual(control.currentText(), expected)
        else:
            field = canvas.findChild(FilePicker, "png")
            hints = " ".join(w.text() for w in field.findChildren(QLabel))
            self.assertIn("24000 bytes", hints)
            self.assertIn("image/png", hints)
            choose, clear = field.findChildren(QPushButton)
            for button in choose, clear:
                self.assertFalse(button.isEnabled())
                button.click()
        self.assertFalse(field.isEnabled())
        self.assertEqual(field.accessibleName(), label)

    def design(self, labels, result_label):
        key, label = next(iter(labels.items()))
        # Put a tripwire on each disposable Python module for both editors.
        original = self.files()
        for path in self.root.glob("*.py"):
            wire = b'from pathlib import Path\nPath(__file__).with_name("imported").touch()\n'
            path.write_bytes(wire + original[path.name])
        guarded = self.files()
        settings = "app.hug.toml"
        expected = tomllib.loads(original[settings].decode())
        values = expected[self.name]
        with (
            patch.object(QFileDialog, "getOpenFileName") as choose,
            patch("hug._desktop_file._read") as read,
            self.native() as w,
        ):
            self.inert(values["fields"][key]["label"], values["result_label"])
            self.assertEqual(w.selection, key)
            for name, caption in labels.items():
                w.select(name)
                self.type_text("label", caption)
            w.select("@result")
            self.type_text("result_label", result_label)
            self.inert(label, result_label)
            self.review(label, accept=False)
            self.assertEqual(self.files(), guarded)
            self.review(result_label)
            self.wait(lambda: not w.pending and not w.draft.dirty)
            choose.assert_not_called()
            read.assert_not_called()
        changed = (self.root / settings).read_bytes()
        for name, caption in labels.items():
            values["fields"][name]["label"] = caption
        values["result_label"] = result_label
        self.assertEqual(tomllib.loads(changed.decode()), expected)
        with self.native():
            self.inert(label, result_label)
        self.browser("design")
        self.assertEqual(self.files(), guarded | {settings: changed})
        for path in self.root.glob("*.py"):
            path.write_bytes(original[path.name])
        self.assertEqual(self.files(), original | {settings: changed})

    def run_native(self):
        # Trust only the original Python and the reviewed companion. As in Hug's
        # own desktop tests the temporary package initializer starts the driver.
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            package = root / "file"
            package.mkdir()
            shutil.copyfile(self.root / "app.py", root / "app.py")
            shutil.copyfile(self.root / "app.hug.toml", root / "app.hug.toml")
            shutil.copyfile(self.root / "file.py", package / "file.py")
            shutil.copyfile(
                HERE / "native_converter_runtime.py", package / "observe.py"
            )
            exports = "InvalidCSV, convert_csv"
            if self.kind == "png":
                exports = "InvalidSize, InvalidPNG, render_png, png_to_text"
                (root / FILE).write_bytes(b64decode(ICON, validate=True))
            (package / "__init__.py").write_text(
                f"from .file import {exports}\nfrom .observe import schedule\n_app = schedule('{self.kind}')\n",
                encoding="utf-8",
            )
            env = environment(sys.executable)
            for name in ("DISPLAY", "WAYLAND_DISPLAY", "PYTHONOPTIMIZE"):
                env.pop(name, None)
            job = subprocess.run(
                [HUG, "ui", "--native", f"app.py:{self.name}"],
                cwd=root,
                env=env,
                timeout=20,
                check=False,
                capture_output=True,
                text=True,
            )
            self.assertEqual(job.returncode, 0, job.stderr)
            self.assertNotIn(FILE, job.stdout + job.stderr)
            self.assertNotIn(BAD_PNG.decode(), job.stdout + job.stderr)
            self.assertTrue((root / "native.json").exists(), job.stderr)
            return json.loads((root / "native.json").read_text(encoding="utf-8"))

    def browser(self, mode):
        python = os.environ.get("HUG_STUDIO_BROWSER_PYTHON", sys.executable)
        with server(
            self.root, HUG, mode, "--web", "--no-open", self.name, python=sys.executable
        ) as url:
            job = subprocess.run(
                [python, "-IB", HERE / "native_converter_web.py"],
                input=json.dumps(
                    {
                        "url": url.geturl(),
                        "mode": mode,
                        "kind": self.kind,
                        "icon": ICON if mode == "ui" and self.kind == "png" else "",
                    }
                ),
                timeout=45,
                check=False,
                capture_output=True,
                text=True,
            )
            error = (
                job.stderr.replace(url.fragment, "[session]")
                if url.fragment
                else job.stderr
            )
            self.assertEqual(job.returncode, 0, error)
            return json.loads(job.stdout)

    def compare(self, expected):
        trusted = self.files()
        copied = self.run_native()
        self.assertEqual(copied, expected)
        self.assertEqual(self.browser("ui"), [v.replace("\r\n", "\n") for v in copied])
        self.assertEqual(self.files(), trusted)

    def prepare(self, example, kind, name):
        self.kind = kind
        self.name = name
        for pattern in ("*.py", "*.hug.toml"):
            for path in (EXAMPLES / example).glob(pattern):
                shutil.copyfile(path, self.root / path.name)

    def test_catalog(self):
        self.prepare("csv_tool", "csv", "spreadsheet_to_csv")
        self.design(
            {"text": "Catalog rows", "trim": "Trim outer spaces"}, "Converted catalog"
        )
        self.compare(
            [
                '001\tOak, Inc.\tpaid\r\n002\t"Birds\nand Bees"\t=1+2',
                '001,"Oak, Inc.",paid\r\n002,"Birds\nand Bees",=1+2',
            ]
        )

    def test_thumbnail(self):
        self.prepare("image_tool", "png", "upload_thumbnail")
        self.design({"png": "Local icon", "size": "Maximum side"}, "Printable icon")
        self.compare(
            [
                "    @@\n    @@\n@@@@@@@@@@\n    @@\n    @@",
                "@@@@  @@@@\n@@@@  @@@@\n\n@@@@  @@@@\n@@@@  @@@@",
            ]
        )


if __name__ == "__main__":
    unittest.main()
