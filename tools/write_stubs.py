"""Write the type stubs that give hug-dev's modules their public hug.* names.

hug-dev, hug-storage and hug-tui keep their files in folders of their own, which the
core adds to hug while Python runs. A type checker cannot follow that, so each public module has a stub
here that points at the real one: python tools/write_stubs.py [--check]
"""

import ast
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
# Each folder that joins hug, and how a type checker imports from it.
SOURCES = {
    ROOT / "python/_hug_dev": "_hug_dev",
    ROOT / "packages/storage/_hug_storage/public": "_hug_storage.public",
    ROOT / "packages/tui/_hug_tui/public": "_hug_tui.public",
}
STUBS = ROOT / "python/hug-stubs"


def public(path):
    """The names a star import leaves out because the module has an __all__."""
    names, listed = set(), None
    for node in ast.parse(path.read_text("utf-8")).body:
        if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef):
            names.add(node.name)
        elif isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Name):
                    names.add(target.id)
                    if target.id == "__all__":
                        listed = set(ast.literal_eval(node.value))
        elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
            names.add(node.target.id)
    if listed is None:
        return []
    return sorted(n for n in names - listed if not n.startswith("_"))


def stubs():
    """Each stub below hug-stubs and its text, apart from the package itself."""
    found = [(path, root) for root in SOURCES for path in root.rglob("*.py")]
    for path, source in sorted(found):
        relative = path.relative_to(source)
        if relative == Path("__init__.py") or any(
            part.startswith("_") and part != "__init__.py" for part in relative.parts
        ):
            continue
        parts = relative.with_suffix("").parts
        name = ".".join((SOURCES[source], *(p for p in parts if p != "__init__")))
        lines = [f"from {name} import *"]
        lines += [f"from {name} import {n} as {n}" for n in public(path)]
        yield STUBS / relative.with_suffix(".pyi"), "\n".join(lines) + "\n"


def main(check):
    expected = dict(stubs())
    present = {
        p
        for p in STUBS.rglob("*.pyi")
        if p not in (STUBS / "__init__.pyi", STUBS / "output_format.pyi")
    }
    wrong = present - set(expected)
    wrong |= {
        path
        for path, text in expected.items()
        if not path.is_file() or path.read_text("utf-8") != text
    }
    if check:
        for path in sorted(wrong):
            print(f"{path.relative_to(ROOT)} is out of date")
        return bool(wrong)
    for path in present - set(expected):
        path.unlink()
    for path, text in expected.items():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, "utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:] == ["--check"]))
