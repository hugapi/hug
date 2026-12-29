import csv
from pathlib import Path

import hug


def convert(source: str):
    try:
        with Path(source).open(encoding="utf-8", newline="") as rows:
            return list(csv.DictReader(rows))
    except FileNotFoundError:
        raise hug.InputError("source", "File not found.") from None
