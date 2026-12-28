"""Exercise the installed terminal host without accessing a live project."""

import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock

from hug.tui import Application, clean


class TerminalTests(unittest.TestCase):
    def setUp(self):
        self.reader = {
            "kind": "table",
            "columns": ["Quantity"],
            "refresh": "record",
            "title": "History",
            "id": "history",
        }
        self.form = {
            "kind": "form",
            "title": "Record",
            "button": "Record",
            "id": "record",
            "fields": [],
            "clear_on_success": ["note"],
        }
        self.events = []
        self.screen = Mock()
        self.key = (None, "record")
        self.reply = {"result": "Saved"}
        self.app = Application(self)
        self.values = {"note": "007", "quantity": "12"}

    def respond(self, data):
        self.events.append(data["action"])
        if data["action"] == "open":
            return {"root": {"kind": "column", "children": [self.form, self.reader]}}
        if data["action"] == "read":
            return {"error": "Read failed"} if "submit" in self.events else {"rows": []}
        self.assertEqual(data["values"]["note"], "007")
        return self.reply

    def test_failed_refresh_never_replays_a_write(self):
        self.app.render(self.screen)
        self.app.render(self.screen)
        self.assertEqual(self.events, ["open", "read"])
        self.app.submit(self.screen, self.form, self.key, self.values)
        self.assertEqual(self.values, {"quantity": "12"})
        self.assertIn("Saved", self.screen.message)
        self.app.read(self.reader)
        self.assertEqual(self.events, ["open", "read", "submit", "read", "read"])

    def test_denial_and_invalid_input_retain_drafts(self):
        self.form["confirmation"] = "Continue?"
        self.screen.confirm.return_value = False
        self.app.submit(self.screen, self.form, self.key, self.values)
        self.assertEqual(self.events, ["open", "read"])
        self.screen.confirm.return_value = True
        self.reply = {"error": "Invalid", "errors": {"note": "Check note"}}
        self.app.submit(self.screen, self.form, self.key, self.values)
        self.assertEqual(self.values["note"], "007")
        self.assertEqual(self.events, ["open", "read", "submit"])

    def test_nonterminal_refused_before_import(self):
        with tempfile.TemporaryDirectory() as root:
            marker = Path(root) / "opened"
            (Path(root) / "file.py").write_text(
                "from pathlib import Path\nPath('opened').touch()\ndef hello(name: str): return name\n"
            )
            cmd = Path(sys.executable).with_name("hug")
            result = subprocess.run(
                [cmd, "tui", "file.py"],
                cwd=root,
                env=dict(os.environ, HUG_PYTHON=sys.executable),
                capture_output=True,
                timeout=8,
                check=False,
            )
            self.assertNotEqual(result.returncode, 0)
            self.assertIn(b"interactive terminal", result.stderr)
            self.assertFalse(marker.exists())

    def test_terminal_control_characters_are_inert(self):
        self.assertEqual(clean("Hi\x1b[2J\n"), "Hi [2J ")


if __name__ == "__main__":
    unittest.main()
