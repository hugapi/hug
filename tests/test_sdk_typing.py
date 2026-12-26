"""Check installed SDK signatures, optionally with mypy in the same environment."""

import importlib.util
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from typing import get_type_hints

import hug


class SDKTyping(unittest.TestCase):
    def test_public_options_match_supported_inputs(self):
        self.assertEqual(
            get_type_hints(hug.File), {"max_bytes": int, "accept": str | None}
        )
        names = list[str] | tuple[str, ...]
        table = get_type_hints(hug.table)
        self.assertEqual(table["columns"], names | None)
        self.assertEqual(table["filters"], names)
        self.assertEqual(get_type_hints(hug.form)["clear_on_success"], names)
        with self.assertRaises(TypeError):
            hug.table(str, filters="category")

    @unittest.skipUnless(importlib.util.find_spec("mypy"), "optional mypy")
    def test_installed_sdk_with_strict_mypy(self):
        # Strict mode rejects an unused ignore, so each negative example
        # must actually produce the specified diagnostic.
        source = """from pathlib import Path
from typing import Annotated, Literal, assert_type
import hug

upload = hug.File(max_bytes=24_000, accept="image/png")
assert_type(upload.max_bytes, int)
assert_type(upload.accept, str | None)

def preview(data: Annotated[bytes, upload]) -> str:
    return data.hex()

def save(name: str) -> None:
    pass

def recent(*, category: Literal["all", "books"] = "all") -> list[dict[str, str]]:
    return [{"name": category}]

writer = hug.form(save, clear_on_success=["name"])
view = hug.table(recent, columns=["name"], filters=("category",), refresh_on=writer.success)
assert_type(view.filters, tuple[str, ...])
assert_type(hug.table(recent, filters=["category"]).columns, tuple[str, ...] | None)
assert_type(hug.docs.build(output="site"), Path)

from dataclasses import dataclass

@dataclass
class Note:
    text: str

@dataclass(slots=True)
class Batch:
    items: list[Note]
    next_cursor: str | None

def history(*, cursor: str | None, limit: int) -> Batch:
    return Batch([], None)

hug.table(history, columns=["text"])

async def receipt(value: int) -> str:
    return f"Saved {value}"

@hug.cli(output=receipt)
def count() -> int:
    return 1

assert_type(count(), int)
hug.cli(output=lambda value: str(value))
hug.cli(output="json")
hug.cli(output="yaml")  # type: ignore[arg-type]
hug.cli(output=lambda: "empty")  # type: ignore[arg-type,misc]
hug.cli(output=lambda value: 1)  # type: ignore[arg-type,return-value]

notes = hug.store.memory().collection("notes", Note)
assert_type(notes.recent(), hug.Page[Note])
notes.add("typo")  # type: ignore[arg-type]

hug.File(20)  # type: ignore[call-arg]
hug.File(max_bytes="20")  # type: ignore[arg-type]
hug.File(max_bytes=20, accept=5)  # type: ignore[arg-type]
hug.table("recent")  # type: ignore[arg-type]
hug.table(recent, filters="category")  # type: ignore[arg-type]
hug.table(recent, columns="name")  # type: ignore[arg-type]
hug.form(save, clear_on_success="name")  # type: ignore[arg-type]
hug.tabel(recent)  # type: ignore[attr-defined]
"""
        with tempfile.TemporaryDirectory() as folder:
            (Path(folder) / "app.py").write_text(source, encoding="utf-8")
            result = subprocess.run(
                [sys.executable, "-IB", "-m", "mypy", "--strict", "app.py"],
                cwd=folder,
                check=False,
                capture_output=True,
                text=True,
                timeout=60,
            )
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
