"""Review row counts alongside a converted export. Uses only the standard library."""

from dataclasses import dataclass
from typing import Literal

from file import _convert


@dataclass
class Export:
    text: str
    source: Literal["comma", "semicolon", "tab"] = "comma"
    trim: bool = False
    header: bool = False


def prepare_export(sheet: Export) -> dict:
    """Keep all rows in the CSV. Select header to count only data records."""
    text, count = _convert(sheet.text, sheet.source, "comma", sheet.trim)
    if sheet.header and count:
        count -= 1
    return {"csv": text, "rows": count}
