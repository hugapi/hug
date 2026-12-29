"""Check checkout sources or built extension archives without importing them."""

import argparse
import ast
import glob
import tarfile
import zipfile
from importlib.util import resolve_name
from pathlib import Path


def _name(node, aliases):
    if isinstance(node, ast.Name):
        return aliases.get(node.id, node.id)
    if isinstance(node, ast.Attribute):
        return f"{_name(node.value, aliases)}.{node.attr}"
    if isinstance(node, ast.Call):
        function = _name(node.func, aliases)
        if function == "getattr" and len(node.args) >= 2:
            return f"{_name(node.args[0], aliases)}.{_literal(node.args[1])}"
        if function in {"__import__", "import_module", "importlib.import_module"}:
            kwargs = {kw.arg: kw.value for kw in node.keywords}
            name = _literal(node.args[0] if node.args else kwargs.get("name"))
            if name.startswith("."):
                package = _literal(
                    node.args[1] if len(node.args) > 1 else kwargs.get("package")
                )
                if not package:
                    return ""
                try:
                    return resolve_name(name, package)
                except ImportError:
                    return ""
            return name
    return ""


def _literal(node):
    return (
        node.value
        if isinstance(node, ast.Constant) and isinstance(node.value, str)
        else ""
    )


def violations(source):
    tree = ast.parse(source)
    aliases = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                if alias.asname:
                    aliases[alias.asname] = alias.name
        elif isinstance(node, ast.ImportFrom) and node.level == 0:
            for alias in node.names:
                aliases[alias.asname or alias.name] = f"{node.module}.{alias.name}"
        elif isinstance(node, ast.Assign):
            value = _name(node.value, aliases)
            if value == "hug" or value.startswith("hug."):
                for target in node.targets:
                    if isinstance(target, ast.Name):
                        aliases[target.id] = value

    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names = [a.name for a in node.names]
        elif isinstance(node, ast.ImportFrom) and node.level == 0:
            names = [f"{node.module}.{a.name}" for a in node.names]
        elif isinstance(node, (ast.Attribute, ast.Call)):
            names = [_name(node, aliases)]
        else:
            continue
        if any(
            name.startswith("hug.")
            and any(part.startswith("_") for part in name.split("."))
            for name in names
        ):
            yield node.lineno


def _archive(path):
    """Inspect member bytes directly, including generated modules and stubs."""
    if path.name.endswith(".whl"):
        with zipfile.ZipFile(path) as wheel:
            for entry in wheel.infolist():
                if entry.filename.endswith((".py", ".pyi")):
                    yield entry.filename, wheel.read(entry)
    elif path.name.endswith(".tar.gz"):
        with tarfile.open(path, "r|gz") as source:
            for member in source:
                if member.isfile() and member.name.endswith((".py", ".pyi")):
                    with source.extractfile(member) as stream:
                        yield member.name, stream.read()
    else:
        raise SystemExit(f"Expected a wheel or .tar.gz source archive: {path}")


def _sources(root, patterns):
    if not patterns:
        yield "flutter/runtime.py", (root / "flutter/runtime.py").read_bytes()
        for directory in ("designer/hug_studio", "designer/flutter", "extensions"):
            for path in (root / directory).rglob("*"):
                if path.suffix in {".py", ".pyi"} and path.is_file():
                    yield path.relative_to(root), path.read_bytes()
        return
    for pattern in patterns:
        paths = sorted(glob.glob(pattern))
        if not paths:
            raise SystemExit(f"No extension archive matched {pattern}")
        for path in paths:
            found = False
            for name, data in _archive(Path(path)):
                found = True
                yield f"{path}:{name}", data
            if not found:
                raise SystemExit(f"No Python sources in {path}")


def check(root, patterns=()):
    errors = []
    count = 0
    for path, data in _sources(root, patterns):
        count += 1
        for line in sorted(set(violations(data))):
            errors.append(f"{path}:{line} use public Hug APIs")
    if errors:
        raise SystemExit("\n".join(errors))
    print(f"Checked {count} Python files")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "archives", nargs="*", help="wheel or sdist paths or glob patterns"
    )
    check(Path(__file__).resolve().parents[1], parser.parse_args().archives)
