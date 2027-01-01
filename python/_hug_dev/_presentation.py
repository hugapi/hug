"""Read the same validated settings used by the native static preview."""

import json
from pathlib import Path

from . import _native


def load(source: Path, name: str, fields: list[str]) -> dict:
    return json.loads(_native.presentation(source, name, fields))
