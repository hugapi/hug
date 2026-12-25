"""Test the pair checker offline, without Qt, Studio or any active listener."""

import json
import os
import runpy
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
PAIR = runpy.run_path(str(ROOT / "tools/verify_pair.py"))


class PairedInstall(unittest.TestCase):
    def test_only_accept_local_wheel_inputs(self):
        with self.assertRaisesRegex(RuntimeError, "local hug wheel"):
            PAIR["verify"](Path("source.tar.gz"), Path("studio.whl"), [])

    def test_successful_process_exit_does_not_prove_native_readiness(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        project = root / "app"
        project.mkdir()
        with self.assertRaisesRegex(RuntimeError, "did not show"):
            PAIR["launch"](
                [sys.executable, "-I", "-c", "pass"], project, os.environ, native=True
            )

    def test_require_an_inert_preview_for_the_selected_function(self):
        preview = PAIR["web_preview"]
        connect = Mock()
        self.enterContext(patch.dict(preview.__globals__, HTTPConnection=connect))
        for invalid in (
            "http://127.0.0.1:8000/",
            "https://example.org:8000/#sample",
            "http://example.org:8000/#sample",
        ):
            with self.assertRaisesRegex(RuntimeError, "loopback"):
                preview(invalid)
        connect.assert_not_called()
        response = connect.return_value.getresponse.return_value
        response.status = 200
        target = "http://127.0.0.1:8000/#sample"
        inputs = '<input name="weight"><input name="international">'
        valid = {"name": "calculate_shipping", "html": inputs}
        for change in (
            {"name": "another_function"},
            {"html": '<input name="weight">'},
            {"html": f"<form>{inputs}</form>"},
        ):
            response.read.return_value = json.dumps(valid | change)
            with self.assertRaisesRegex(RuntimeError, "inert"):
                preview(target)
        response.read.return_value = json.dumps(valid)
        preview(target)
