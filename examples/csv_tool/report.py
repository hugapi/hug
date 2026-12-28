"""Review row counts alongside a converted export. Uses only the standard library."""

import csv
from dataclasses import dataclass
from io import StringIO
from typing import Literal

from file import convert_csv


@dataclass
class Export:
    text: str
    source: Literal["comma", "semicolon", "tab"] = "comma"
    trim: bool = False


def prepare_export(sheet: Export) -> dict:
    """Return CSV and a record count including the header, if present."""
    text = convert_csv(sheet.text, source=sheet.source, target="comma", trim=sheet.trim)
    rows = csv.reader(StringIO(text, newline=""))
    return {"csv": text, "rows": sum(1 for _ in rows)}
