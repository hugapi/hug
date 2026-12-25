"""Compare runtime evidence without serializing state or running handlers."""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from test_runtime import HUG

APP = """
from __future__ import annotations
from dataclasses import dataclass
from typing import Literal
import hug
print("secret-import-message")

@dataclass
class Address:
    city: str
    _note: str

@dataclass
class Member:
    name: str
    address: Address
    _salary: int

def identify(request):
    raise AssertionError("provider called")

@hug.get("/full", provide={"_actor":identify})
@hug.get("/compact", include=["name"], provide={"_actor":identify})
@hug.get("/empty", include=[], provide={"_actor":identify})
def members(*, _actor, group:str="hidden", role:Literal["owner","reader"]="reader") -> list[Member]:
    raise AssertionError("handler called")

@hug.get("/opaque")
def data() -> dict:
    return {}

@hug.cli()
def run(password:int=123456) -> bool:
    return False
"""


class SnapshotTests(unittest.TestCase):
    def test_nested_selections_and_sensitive_defaults(self):
        with tempfile.TemporaryDirectory() as root:
            Path(root, "app.py").write_text(APP)

            def snapshot(*args):
                output = subprocess.run(
                    [HUG, "inspect", "--runtime", "app.py", *args, "--json"],
                    cwd=root,
                    env=dict(os.environ, HUG_PYTHON=sys.executable),
                    capture_output=True,
                    check=True,
                    text=True,
                    timeout=10,
                ).stdout
                for text in (
                    "secret-import-message",
                    "123456",
                    "hidden",
                    "_note",
                    "_salary",
                    "_actor",
                ):
                    self.assertNotIn(text, output)
                result = json.loads(output)
                self.assertEqual(result["evidence"], "runtime")
                return {b["name"]: b for b in result["bindings"]}

            records = snapshot()
            self.assertEqual(records, snapshot())
            self.assertEqual(set(snapshot("members")), {"/full", "/compact", "/empty"})
            full = records["/full"]
            self.assertEqual(full["output_kind"], "list[record]")
            self.assertEqual(full["output"], ["address", "address.city", "name"])
            self.assertEqual(full["providers"], 1)
            self.assertIsNone(full["inputs"][0]["default"])
            self.assertEqual(full["inputs"][1]["choices"], ["owner", "reader"])
            self.assertEqual(full["inputs"][1]["default"], "reader")
            self.assertEqual(records["/compact"]["output"], ["name"])
            self.assertEqual(records["/empty"]["output"], [])
            self.assertIsNone(records["/opaque"]["output"])
            self.assertIsNone(records["run"]["inputs"][0]["default"])
