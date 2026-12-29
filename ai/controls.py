"""Hand-labelled acceptable snippets. Print every warning, including false positives."""

import json
import subprocess
import sys
import tempfile
from pathlib import Path

CONTROLS = {
    "constructor": "def load(number): return Article(number)",
    "predicate": "def may_edit(actor): return actor.role == 'owner' or actor.is_admin",
    "read": "def exists(db, valid): return valid and db.execute('SELECT 1')",
    "dispatcher": "def choose(n):\n    if n==1: return 'red'\n    elif n==2: return 'blue'\n    elif n==3: return 'green'",
    "projection": "def summary(row): return {'name': row.name}",
    "formula": "def area(x, y): return x * y",
    "immutable": "def total(values=()): return sum(values)+0",
    "empty": "def start(rows):\n    if not rows: return []\ndef end(rows):\n    if not rows: return []",
    "optional": "def read(x):\n    if x is None: return None\ndef write(x):\n    if x is None: return None",
    "distinct": "def stop(cursor):\n    if cursor is None: return\ndef start(cursor):\n    if cursor is None: return 0",
    "public_adapter": "@hug.get('/health')\ndef health(request): return status(request)",
    "public_dataclass": "def public_coordinates(point): return asdict(point)",
    "unit_conversion": "def to_decimal(amount): return decimal(amount)",
    "validation": "def check(units):\n    if units < 1: raise ValueError",
}


def measure():
    with tempfile.TemporaryDirectory() as directory:
        for name, source in CONTROLS.items():
            (Path(directory) / (name + ".py")).write_text(source + "\n")
        result = subprocess.run(
            [
                Path(sys.executable).with_name("hug"),
                "check",
                ".",
                "--readability",
                "--json",
            ],
            check=True,
            capture_output=True,
            text=True,
            cwd=directory,
        )
        report = json.loads(result.stdout)
        flagged = {row["path"] for row in report["findings"]}
        return {
            "negative_files": report["files"],
            "flagged_files": len(flagged),
            "warnings": report["findings"],
        }


if __name__ == "__main__":
    print(json.dumps(measure(), indent=2))
