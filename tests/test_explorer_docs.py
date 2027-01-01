"""Labels use declared prose. No example or library code runs on selection."""

import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from hug._doc_label import parts
from hug._explorer import Explorer
from hug._flutter_explorer import _Session
from hug._tui_explorer import Library

from hug import _installed


class ExplorerDocs(unittest.TestCase):
    def test_extension_reference_in_both_hosts(self):
        with patch("hug._explorer.subprocess.run") as launch:
            app = Explorer("math.sqrt")
            result = _Session(app).respond({"action": "describe", "module": "math"})
            sqrt = next(s for s in result["symbols"] if s["name"] == "sqrt")
            self.assertEqual(sqrt["doc"], "Return the square root of x.")
            self.assertEqual(sqrt["doc_source"], "CPython 3.12")
            screen = Mock(rows=[])
            Library(app).render(screen)
            screen.paragraph.assert_any_call(sqrt["doc"])
            launch.assert_not_called()

    def test_installed_documentation_without_import_or_execution(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.enterContext(patch.object(_installed, "_roots", return_value=(root,)))
            (root / "docdemo.py").write_text(
                '''raise RuntimeError("never import")
def sqrt(x):
    """Explain the package's own operation.

    >>> sqrt(4)
    2

    More information.
    """
    raise AssertionError
'''
            )
            (root / "docdemo.pyi").write_text("def sqrt(x: int) -> int: ...")
            app = Explorer("docdemo.sqrt")
            message = {"action": "describe", "module": "docdemo"}
            (form,) = _Session(app).respond(message)["symbols"]
            self.assertEqual(
                form["doc"], "Explain the package's own operation.\n\nMore information."
            )
            self.assertEqual(form["doc_examples"], ">>> sqrt(4)\n2")
            self.assertNotIn("doc_source", form)
            self.assertIn(">>>", app.catalog()["symbols"][0]["doc"])
            self.assertIn(
                "error",
                app.request(
                    dict(message, action="run", symbol="sqrt", values={"x": "4"})
                ),
            )

    def test_sections_and_transcripts(self):
        for example in (
            "Examples:\n    print(x)",
            "Examples\n--------\n>>> call()\n... # more\n42",
            "## Examples\n```python\ncall()\n```",
            ">>> call()\nTraceback (most recent call last):\nValueError",
        ):
            with self.subTest(example=example):
                doc = f"Use >>> as text.\n\n{example}\n\nNotes\n-----\nKeep this."
                self.assertEqual(
                    parts(doc),
                    ("Use >>> as text.\n\nNotes\n-----\nKeep this.", example),
                )
        self.assertEqual(parts(">>> 1 + 2\n3"), ("", ">>> 1 + 2\n3"))
        self.assertEqual(parts(""), ("", ""))
