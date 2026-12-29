"""Reject private Hug imports in distribution runtime code."""

import ast
from pathlib import Path

root = Path(__file__).resolve().parents[1]
paths = [
    root / "flutter/runtime.py",
    *(root / "designer/hug_studio").rglob("*.py"),
    *(root / "extensions").glob("*/*/*.py"),
]
errors = []
for path in paths:
    for node in ast.walk(ast.parse(path.read_bytes())):
        names = []
        if isinstance(node, ast.Import):
            names = [a.name for a in node.names]
        if isinstance(node, ast.ImportFrom) and node.level == 0:
            names = [f"{node.module}.{a.name}" for a in node.names]
        if any(
            name.startswith("hug.")
            and any(part.startswith("_") for part in name.split("."))
            for name in names
        ):
            errors.append(f"{path.relative_to(root)}:{node.lineno} use public Hug APIs")
if errors:
    raise SystemExit("\n".join(errors))
print(f"Checked {len(paths)} Python files")
