"""Installed Flutter library picker with file-only third-party type evidence."""

import os
import runpy
import unittest
from pathlib import Path
from unittest.mock import patch

bridge = runpy.run_path(str(Path(__file__).with_name("test_runtime.py")))
STUB = "def quote(weight: float, international: bool = ...) -> float: ...\n"


class LibraryStubs(unittest.TestCase):
    start = bridge["InstalledBridge"].start
    stop = bridge["InstalledBridge"].stop
    send = bridge["InstalledBridge"].send

    def setUp(self):
        bridge["InstalledBridge"].setUp(self)
        self.enterContext(patch.dict(os.environ, HUG_STUB_PATH=""))
        self.command.extend(["--browse-library", str(self.root)])
        self.package = self.root / "parcel"
        self.package.mkdir()
        self.source = self.package / "__init__.py"
        self.source.write_text(
            'from pathlib import Path\nPath("imported").touch()\n'
            "def quote(weight, international=False):\n"
            '    Path("calls").touch()\n'
            "    return type(weight).__name__\n"
        )
        self.stubs = self.root / "parcel-stubs"
        self.stubs.mkdir()
        self.stub = self.stubs / "__init__.pyi"

    def detail(self):
        return self.send({"action": "browse", "module": "parcel.quote"})["project"][
            "function"
        ]

    def activate(self, detail, **types):
        return self.send(
            {
                "action": "activate",
                "review": detail["ticket"],
                "trusted": True,
                "types": types,
            }
        )

    def test_separate_package_is_advisory_and_never_executes(self):
        self.stub.write_text("raise RuntimeError()\n" + STUB)
        self.start("parcel")
        detail = self.detail()
        self.assertIn("stub-package", detail["stub"])
        self.assertIn("-> float", detail["stub"])
        self.assertEqual([f["suggested"] for f in detail["fields"]], ["float", "bool"])
        self.assertEqual([f["type"] for f in detail["fields"]], [None, None])
        self.assertIn("error", self.activate(detail, weight="float"))
        self.assertFalse((self.root / "imported").exists())
        self.assertIn(
            "root", self.activate(self.detail(), weight="int", international="bool")
        )
        self.assertFalse(self.calls.exists())
        reply = self.send(
            {
                "action": "submit",
                "id": "quote",
                "values": {"weight": "10", "international": False},
            }
        )
        self.assertEqual(reply["result"], "int")

    def test_adjacent_stub_masks_defaults_and_preserves_source_constraints(self):
        self.source.with_suffix(".pyi").write_text(
            "def quote(weight: float, international: str = 'private-canary') -> float: ...\n"
        )
        self.start("parcel")
        detail = self.detail()
        self.assertIn("adjacent", detail["stub"])
        self.assertEqual([f["suggested"] for f in detail["fields"]], ["float", "bool"])
        self.assertIn(
            "error", self.activate(detail, weight="float", international="str")
        )
        self.assertFalse(self.calls.exists())

    def test_invalid_stub_leaves_manual_review_available(self):
        self.stub.write_text("def quote(")
        self.start("parcel")
        project = self.send({"action": "browse", "module": "parcel.quote"})["project"]
        self.assertTrue(any("stub" in warning for warning in project["warnings"]))
        detail = project["function"]
        self.assertIsNone(detail["fields"][0]["suggested"])
        self.assertIn("ticket", detail)
        self.assertFalse((self.root / "imported").exists())

    def test_changed_separate_stub_requires_new_review(self):
        self.stub.write_text(STUB)
        self.start("parcel")
        detail = self.detail()
        self.stub.write_text(STUB.replace("float", "int"))
        result = self.activate(detail, weight="float", international="bool")
        self.assertIn("changed", result["error"])
        self.assertFalse((self.root / "imported").exists())
        self.assertEqual(self.detail()["fields"][0]["suggested"], "int")

    def test_partial_package_falls_back_to_adjacent_module(self):
        self.source.rename(self.package / "rates.py")
        self.source.write_text("from .rates import quote\n")
        self.stub.write_text("from .rates import quote as quote\n")
        (self.stubs / "py.typed").write_text("partial\n")
        (self.package / "rates.pyi").write_text(STUB)
        self.start("parcel")
        detail = self.detail()
        self.assertIn("adjacent", detail["stub"])
        self.assertEqual(detail["origin"], "parcel.rates.quote")
        self.assertEqual(detail["fields"][0]["suggested"], "float")
        self.assertFalse((self.root / "imported").exists())

    def test_mismatches_never_supply_controls(self):
        self.start("parcel")
        for stub in (
            STUB.replace("weight", "mass"),
            STUB.replace("international", "*, international"),
            STUB.replace(" = ...", ""),
            "async " + STUB,
        ):
            with self.subTest(stub=stub):
                self.stub.write_text(stub)
                detail = self.detail()
                self.assertIn("differs", detail["stub"])
                self.assertIsNone(detail["fields"][0]["suggested"])
        self.assertFalse((self.root / "imported").exists())

    def test_overloads_preserve_alternatives_and_inline_types(self):
        self.source.write_text("def quote(weight, international: bool=False): pass\n")
        self.stub.write_text(
            "@overload\n" + STUB + "@overload\n" + STUB.replace("float", "int")
        )
        self.start("parcel")
        detail = self.detail()
        self.assertIn("weight: float", detail["stub"])
        self.assertIn("weight: int", detail["stub"])
        self.assertIsNone(detail["fields"][0]["suggested"])
        self.assertEqual(detail["fields"][1]["type"], "bool")
        self.assertIsNone(detail["fields"][1]["suggested"])


if __name__ == "__main__":
    unittest.main()
