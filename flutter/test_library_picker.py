"""Inert module navigation, guarded inspection, one selected library form."""

import calendar
import math
import runpy
import sys
import unittest
from pathlib import Path

bridge = runpy.run_path(str(Path(__file__).with_name("test_runtime.py")))
OPEN = bridge["OPEN"]


class Picker(unittest.TestCase):
    start = bridge["InstalledBridge"].start
    stop = bridge["InstalledBridge"].stop
    send = bridge["InstalledBridge"].send

    def setUp(self):
        bridge["InstalledBridge"].setUp(self)
        self.marker = self.root / "imported"

    def launch(self, target, root=None):
        self.command.extend(
            ["--browse-library", str(root or Path(calendar.__file__).parent)]
        )
        self.start(target)
        return self.send(OPEN)["project"]

    def browse(self, target):
        return self.send({"action": "browse", "module": target})

    def activate(self, detail, **types):
        return self.send(
            {
                "action": "activate",
                "review": detail["ticket"],
                "types": types,
                "trusted": True,
            }
        )

    def submit(self, identifier, **values):
        return self.send({"action": "submit", "id": identifier, "values": values})[
            "result"
        ]

    def test_calendar(self):
        module = self.launch("calendar")
        self.assertIn("isleap", [e["name"] for e in module["callables"]])
        detail = self.browse("calendar.isleap")["project"]["function"]
        self.assertIn("error", self.activate(detail))
        self.assertIn("error", self.activate(detail, year="int"))
        detail = self.browse("calendar.isleap")["project"]["function"]
        self.assertIn("root", self.activate(detail, year="int"))
        self.assertEqual(self.submit("isleap", year="2024"), "true")

    def test_colors(self):
        detail = self.launch("colorsys.rgb_to_hsv")["function"]
        self.assertIn("root", self.activate(detail, r="float", g="float", b="float"))
        self.assertIn("0.08333", self.submit("rgb_to_hsv", r="1", g="0.5", b="0"))

    def test_mode(self):
        detail = self.launch("statistics.mode")["function"]
        self.assertIn("root", self.activate(detail, data="str"))
        self.assertEqual(self.submit("mode", data="abac"), "a")

    @unittest.skipIf(
        "math" in sys.builtin_module_names, "No file-backed math extension"
    )
    def test_inspection_separate_from_activation(self):
        module = self.launch("math", Path(math.__file__).parent)
        self.assertTrue(module["compiled"])
        detail = self.browse("math.sqrt")["project"]["function"]
        self.assertTrue(detail["inspect"])
        self.assertIn("error", self.activate(detail, x="float"))
        detail = self.browse("math.sqrt")["project"]["function"]
        result = self.send(
            {"action": "inspect", "review": detail["ticket"], "trusted": True}
        )
        inspected = result["project"]["function"]
        self.assertTrue(inspected["inspected"])
        self.assertIn("root", self.activate(inspected, x="float"))
        self.assertEqual(self.submit("sqrt", x="81"), "9.0")

    def test_unsupported_inputs_do_not_offer_import(self):
        self.source.write_text(
            'from pathlib import Path\nPath("imported").touch()\n'
            "def guarded(_actor: str, name: str): ...\n"
            'def secret(password: str = "private-canary"): ...\n'
            "def rest(*args): ...\n"
            "def unknown(data: object): ...\n"
            "def nullable(data: str = None): ...\n"
        )
        self.launch("file", self.root)
        for name in ["guarded", "secret", "rest", "unknown", "nullable"]:
            detail = self.browse("file." + name)["project"]["function"]
            self.assertNotIn("ticket", detail)
            self.assertIn("unavailable", detail)
        self.assertFalse(self.marker.exists())

    def test_alias_and_stale_review(self):
        folder = self.root / "parcel"
        folder.mkdir()
        (folder / "__init__.py").write_text("from .cost import quote as shipping\n")
        module = folder / "cost.py"
        self.source.rename(module)
        self.launch("parcel", self.root)
        for wrong in (
            "math.sqrt",
            "parcel._hidden",
            "../file",
            "parcel.cost.__class__",
        ):
            self.assertIn("error", self.browse(wrong))

        def detail():
            return self.browse("parcel.shipping")["project"]["function"]

        self.assertEqual(detail()["origin"], "parcel.cost.quote")
        self.assertIn(
            "error",
            self.send(
                {"action": "activate", "review": detail()["ticket"], "types": {}}
            ),
        )
        self.assertIn("error", self.activate(detail(), weight="int"))
        old = detail()
        module.write_text(module.read_text() + "# changed\n")
        self.assertIn("error", self.activate(old))
        self.assertFalse(self.marker.exists())
        self.assertIn("root", self.activate(detail()))
        self.assertTrue(self.marker.exists())
        self.assertFalse(self.calls.exists())
        self.assertEqual(
            self.submit("shipping", weight="10", international=False), "12.5"
        )


if __name__ == "__main__":
    unittest.main()
