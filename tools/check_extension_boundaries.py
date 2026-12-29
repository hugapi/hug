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
    if isinstance(node, ast.NamedExpr):
        return _name(node.value, aliases)
    if isinstance(node, ast.Attribute):
        return f"{_name(node.value, aliases)}.{node.attr}"
    if isinstance(node, ast.Call):
        function = _name(node.func, aliases)
        if function in {"getattr", "builtins.getattr"} and len(node.args) >= 2:
            return f"{_name(node.args[0], aliases)}.{_literal(node.args[1])}"
        if function in {
            "__import__",
            "builtins.__import__",
            "import_module",
            "importlib.import_module",
        }:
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


class _Boundary(ast.NodeVisitor):
    """Follow literal bindings in source order, isolating function parameters."""

    def __init__(self):
        self.aliases = {}
        self.errors = []

    def inspect(self, node, name):
        if name.startswith("hug.") and any(
            part.startswith("_") and part not in {"__name__", "__doc__", "__module__"}
            for part in name.split(".")
        ):
            self.errors.append(node.lineno)

    def visit_Import(self, node):
        for alias in node.names:
            self.inspect(node, alias.name)
            if alias.asname:
                self.aliases[alias.asname] = alias.name
            else:
                root = alias.name.partition(".")[0]
                self.aliases[root] = root

    def visit_ImportFrom(self, node):
        if not node.level:
            for alias in node.names:
                name = f"{node.module}.{alias.name}"
                self.inspect(node, name)
                self.aliases[alias.asname or alias.name] = name

    def visit_FunctionDef(self, node):
        # Defaults, annotations and decorators see the enclosing bindings.
        for field, value in ast.iter_fields(node):
            if field != "body":
                for item in value if isinstance(value, list) else [value]:
                    if isinstance(item, ast.AST):
                        self.visit(item)
        outer = self.aliases
        self.aliases = outer.copy()
        for arg in ast.iter_child_nodes(node.args):
            if isinstance(arg, ast.arg):
                self.aliases[arg.arg] = ""
        if isinstance(node, ast.Lambda):
            self.visit(node.body)
        else:
            for statement in node.body:
                self.visit(statement)
        self.aliases = outer

    visit_AsyncFunctionDef = visit_FunctionDef
    visit_Lambda = visit_FunctionDef

    def visit_Assign(self, node):
        self.generic_visit(node)
        value = _name(node.value, self.aliases)
        targets = node.targets if isinstance(node, ast.Assign) else [node.target]
        for target in targets:
            if isinstance(target, ast.Name) and node.value is not None:
                self.aliases[target.id] = value

    visit_AnnAssign = visit_Assign
    visit_NamedExpr = visit_Assign

    def visit_Attribute(self, node):
        self.inspect(node, _name(node, self.aliases))
        self.generic_visit(node)

    visit_Call = visit_Attribute


def violations(source):
    visitor = _Boundary()
    visitor.visit(ast.parse(source))
    return visitor.errors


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
