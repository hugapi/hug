"""The last eligible form keeps examples unless the launch uses a scoped review."""

import json
import unittest

import test_web_command
from test_runtime import request


class ImplicitExamples(unittest.TestCase):
    setUp = test_web_command.WebCommand.setUp
    launch = test_web_command.WebCommand.launch
    command = test_web_command.WebCommand.command

    def test_only_the_selected_form_gets_its_examples(self):
        (self.root / "file.py").write_text("""
from pathlib import Path
import hug

def unsupported(data): return data

@hug.example(weight=10).named("Parcel").returns("unseen-answer")
def shipping(weight: float):
    Path("called").touch()
    return weight * 1.25
""")
        catalog = json.loads(
            self.command("library", "file", "--root", ".", "--json", expected=0)
        )
        reviewed = ("--project-review", catalog["module_review"], "file.py")
        case = {
            "id": "local",
            "name": "Nearby",
            "inputs": {"weight": 1},
            "expectation": {"kind": "input"},
        }
        (self.root / "file.shipping.examples.json").write_text(
            json.dumps({"version": 1, "cases": [case]})
        )
        for target in (("shipping",), ("file.py",), (".",), reviewed):
            with (
                self.subTest(target=target),
                self.launch("web", "--no-open", *target) as host,
            ):
                status, _, form = request(host)
                self.assertEqual(status, 200)
                self.assertEqual("Parcel" in form, target != reviewed)
                self.assertEqual("Nearby" in form, target != reviewed)
                self.assertNotIn("unseen-answer", form)
                self.assertFalse((self.root / "called").exists())
