"""Reject private Hug imports and qualified references in distribution sources."""

import ast
from pathlib import Path


def violations(source):
    tree = ast.parse(source)
    modules = set()
    for node in ast.walk(tree):
        names = []
        if isinstance(node, ast.Import):
            names = [a.name for a in node.names]
            modules.update(
                a.asname or "hug"
                for a in node.names
                if a.name == "hug" or a.name.startswith("hug.")
            )
        elif isinstance(node, ast.ImportFrom) and node.level == 0:
            names = [f"{node.module}.{a.name}" for a in node.names]
            if node.module == "hug":
                modules.update(a.asname or a.name for a in node.names)
        elif (
            isinstance(node, ast.Call)
            and node.args
            and (
                ast.unparse(node.func)
                in {"__import__", "import_module", "importlib.import_module"}
                and isinstance(node.args[0], ast.Constant)
                and isinstance(node.args[0].value, str)
            )
        ):
            names = [node.args[0].value]
        if any(
            name.startswith("hug.")
            and any(part.startswith("_") for part in name.split("."))
            for name in names
        ):
            yield node.lineno
    for node in ast.walk(tree):
        if isinstance(node, ast.Attribute) and node.attr.startswith("_"):
            base = node.value
            while isinstance(base, ast.Attribute):
                base = base.value
            if isinstance(base, ast.Name) and base.id in modules:
                yield node.lineno


def check(root):
    paths = [
        root / "flutter/runtime.py",
        *(root / "designer/hug_studio").rglob("*.py"),
        *(root / "extensions").rglob("*.py"),
    ]
    errors = [
        f"{path.relative_to(root)}:{line} use public Hug APIs"
        for path in paths
        for line in sorted(set(violations(path.read_bytes())))
    ]
    if errors:
        raise SystemExit("\n".join(errors))
    print(f"Checked {len(paths)} Python files")


if __name__ == "__main__":
    check(Path(__file__).resolve().parents[1])
