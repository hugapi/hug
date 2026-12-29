"""Installed Core handoff for structured returns that Studio cannot store."""

import json
import subprocess
import tempfile
import unittest
from contextlib import chdir
from pathlib import Path

from hug._example_flutter import Session


class StructuredReturn(unittest.TestCase):
    def test_preserve_assertion_across_stub_drift(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(chdir(root))
        source = Path("app.py")
        stub = Path("app.pyi")
        fixture = Path("app.resize_sample.hug.json")
        marker = root / "imported"
        code = f"""from pathlib import Path
Path({str(marker)!r}).touch()
def resize_sample(width, height):
    raise AssertionError("authoring must not call this function")
"""
        source.write_text(code)
        signature = "def resize_sample(width: int, height: int) -> list: ...\n"
        stub.write_text(signature)
        target = "app.py:resize_sample"
        expected = ["RGB", [37, 53], [65, 105, 225]]

        def open_case(index):
            session = Session(target)
            self.addCleanup(session.pages.close)
            page = session.respond({"action": "open"})["example_author"]
            self.assertEqual(page["page"], "browse", page)
            if index:
                self.assertEqual(page["options"][index], "Interfaces / Portrait")

            def send(action, kind, **data):
                nonlocal page
                page = session.respond({"action": action, "step": page["step"], **data})
                self.assertEqual(page["page"], kind, page)
                self.assertFalse(marker.exists())
                return page

            return send, send("choose", "edit", index=index)

        send, _ = open_case(0)
        values = {
            "0": "Portrait",
            "1": "37",
            "2": "53",
            "3": json.dumps(expected),
            "4": "ALL",
        }
        review = send("review", "review", values=values)
        self.assertEqual(json.loads(review["expected"]), expected)
        self.assertNotIn("observed", review)
        send("approve", "save", confirm="APPROVE")
        self.assertFalse(fixture.exists())
        send("save", "done", confirm="SAVE")
        saved = fixture.read_bytes()
        (case,) = json.loads(saved)["cases"]
        self.assertEqual(case["expect"], expected)
        self.assertEqual(len(case["adapters"]), 7)

        send, edit = open_case(1)
        fields = {field["key"]: field["value"] for field in edit["fields"]}
        self.assertEqual(json.loads(fields["2"]), expected)
        send("review", "review", values=fields)
        send("approve", "save", confirm="APPROVE")
        stub.write_text(signature.replace("width: int", "width: str"))
        error = send("save", "error", confirm="SAVE")
        self.assertIn("changed", error["message"])

        def plan():
            return subprocess.run(
                ["hug", "test", target, "--interfaces", "--plan"],
                check=False,
                capture_output=True,
                text=True,
                timeout=15,
            )

        self.assertEqual(plan().returncode, 2)
        stub.write_text(signature)
        restored = plan()
        self.assertEqual(restored.returncode, 0, restored.stderr)
        self.assertFalse(json.loads(restored.stdout)["executed"])
        self.assertEqual(source.read_text(), code)
        self.assertEqual(fixture.read_bytes(), saved)
        self.assertFalse(Path("app.resize_sample.examples.json").exists())
        self.assertFalse(marker.exists())


if __name__ == "__main__":
    unittest.main()
