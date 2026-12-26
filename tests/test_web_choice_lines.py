"""A browser must not turn one declared line ending into a different choice."""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from enum import Enum
from pathlib import Path

from hug import _native, _worker
from test_runtime import HUG, api_request, request, server

SOURCE = r"""from pathlib import Path
from typing import Literal

Path("imported").touch()

def convert(ending: Literal["private-canary", "\n", "\r\n"]):
    Path("called").touch()
    return ending.encode().hex()
"""


class WebChoiceLines(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.source = self.root / "file.py"
        self.source.write_text(SOURCE)

    def command(self, *args):
        return subprocess.run(
            [HUG, *args],
            cwd=self.root,
            env=dict(os.environ, HUG_PYTHON=sys.executable),
            text=True,
            capture_output=True,
            timeout=10,
            check=False,
        )

    def test_preview_and_web_refuse_before_serving(self):
        for flag in ("--preview", "--web"):
            result = self.command("ui", flag, "--no-open", "convert")
            self.assertEqual(result.returncode, 2, result)
            self.assertNotIn("http://", result.stdout)
            self.assertIn("ending: web form choices", result.stderr)
            self.assertIn("'lf' and 'crlf'", result.stderr)
            self.assertNotIn("private-canary", result.stderr)
            self.assertEqual((self.root / "imported").exists(), flag == "--web")
        self.assertFalse((self.root / "called").exists())

    def test_runtime_check_rejects_registered_ui_without_calling_it(self):
        self.source.write_text(SOURCE + '\nimport hug\nhug.ui("/")(convert)\n')
        result = self.command("check", "--runtime", "file.py")
        self.assertEqual(result.returncode, 1, result)
        self.assertIn("HUG-PLAN-001", result.stdout + result.stderr)
        self.assertIn("'lf' and 'crlf'", result.stdout + result.stderr)
        self.assertNotIn("private-canary", result.stdout + result.stderr)
        self.assertFalse((self.root / "called").exists())

    def test_composed_page_stops_before_writer_or_reader(self):
        self.source.write_text(
            SOURCE
            + """
import hug

def records():
    Path("read").touch()
    return []

@hug.page("/")
def home():
    return hug.column(hug.table(records, columns=["body"]), hug.form(convert))
"""
        )
        log = self.root / "errors.log"
        with server(self.root, "file.py", dev=True, stderr_path=log) as host:
            status, _, body = request(host)
        self.assertEqual(status, 500)
        self.assertNotIn("<form", body)
        self.assertNotIn("private-canary", body)
        self.assertIn("web form choices", log.read_text())
        self.assertFalse((self.root / "read").exists())
        self.assertFalse((self.root / "called").exists())

    def test_line_break_inside_enum_refused_only_for_browser(self):
        class Line(Enum):
            CUSTOM = "left\rright"

        def select(ending: Line):
            return ending.value

        plan = _worker._handler(
            select, _worker.resolved_signature(select), "ui", None, lambda value: value
        )
        with self.assertRaisesRegex(ValueError, "web form choices"):
            _native.fixture_ui(plan)
        native = _native.desktop_form(plan)
        self.assertEqual(
            native.submit({"ending": Line.CUSTOM.value}),
            {"status": "ok", "value": Line.CUSTOM.value},
        )

    def test_raw_choices_survive_cli_and_json(self):
        result = self.command("run", "convert", "\n")
        self.assertEqual(result.returncode, 0, result)
        self.assertEqual(result.stdout.strip(), "0a")
        with server(self.root, "convert", api=True) as host:
            for ending in ("\n", "\r\n"):
                status, body = api_request(
                    host, "/convert", json.dumps({"ending": ending})
                )
                self.assertEqual(status, 200)
                self.assertEqual(json.loads(body), ending.encode().hex())

    def test_filter_does_not_allow_a_line_break(self):
        self.source.write_text(r"""from typing import Literal
from pathlib import Path
import hug

def records(*, ending: Literal["all", "one\ntwo"] = "all"):
    Path("read").touch()
    return []

@hug.page("/")
def home():
    return hug.table(records, columns=["name"], filters=["ending"])
""")
        result = self.command("check", "--strict", "file.py")
        self.assertIn("HUG-TABLE-006", result.stdout + result.stderr)
        with server(self.root, "file.py", dev=True) as host:
            self.assertEqual(request(host)[0], 500)
        self.assertFalse((self.root / "read").exists())
