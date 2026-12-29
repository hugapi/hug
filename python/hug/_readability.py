"""Questions about syntax. Never resolve a name by importing the application."""

import ast
import io
import os
import re
import tokenize
from functools import cache
from itertools import pairwise
from pathlib import Path

from .authoring import explain

FUNCTION = (ast.FunctionDef, ast.AsyncFunctionDef)
EFFECTS = {
    "write",
    "save",
    "commit",
    "delete",
    "send",
    "update",
    "charge",
    "append",
    "execute",
    "publish",
    "insert",
}
POLICY = {
    "authorized",
    "allowed",
    "admin",
    "role",
    "owner",
    "permission",
    "is_admin",
    "can_edit",
    "can_write",
}
PRIVATE = {"secret", "password", "token", "api_key", "private_key"}


def name(node):
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        return node.attr
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    return ""


def possible_write(node):
    if not isinstance(node, ast.Call) or name(node.func) not in EFFECTS:
        return False
    return not (
        name(node.func) == "execute"
        and node.args
        and name(node.args[0]).lstrip().upper().startswith("SELECT ")
    )


def dependency_chain(tree):
    """Follow only directly named, local @hug.inject providers."""
    graph = {}
    for fn in tree.body:
        if isinstance(fn, FUNCTION):
            graph[fn.name] = [
                k.value.id
                for dec in fn.decorator_list
                if isinstance(dec, ast.Call) and name(dec.func) == "inject"
                for k in dec.keywords
                if isinstance(k.value, ast.Name)
            ]

    @cache
    def deep(key, remaining):
        if remaining == 0:
            return True
        return any(deep(child, remaining - 1) for child in graph.get(key, ()))

    return {key for key in graph if deep(key, 4)}


def suppressed(source):
    result = {}
    for token in tokenize.generate_tokens(io.StringIO(source).readline):
        if token.type == tokenize.COMMENT and (
            m := re.search(
                r"# hug: ignore\[(HFR\d{3}(?:, *HFR\d{3})*)\](?: |$)", token.string
            )
        ):
            result[token.start[0]] = {code.strip() for code in m[1].split(",")}
    return result


def duplicate_outputs(node):
    """Check adjacent statements only. Printing to a named stream may be intentional."""
    for _, block in ast.iter_fields(node):
        if not isinstance(block, list):
            continue
        for statement, result in pairwise(block):
            if not (
                isinstance(statement, ast.Expr)
                and isinstance(result, ast.Return)
                and isinstance(result.value, (ast.Name, ast.Constant))
            ):
                continue
            call = statement.value
            if (
                isinstance(call, ast.Call)
                and isinstance(call.func, ast.Name)
                and call.func.id == "print"
                and not call.keywords
                and len(call.args) == 1
                and ast.dump(call.args[0]) == ast.dump(result.value)
            ):
                yield statement


def analyze(path, source):
    try:
        return analyze_source(path, source.removeprefix("\ufeff"))
    except RecursionError:
        return [
            {
                "id": "HFR010",
                "path": str(path),
                "line": 1,
                "column": 1,
                **explain("HFR010"),
                "confidence": "high",
                "why": "Source exceeds the analyzer nesting limit.",
                "fix": "Inspect this file manually and simplify deep expressions.",
            }
        ]


def analyze_source(path, source):
    rows = []
    ignore = {}

    def ask(code, node):
        line = node.lineno or 1
        if code in ignore.get(line, ()):
            return
        if isinstance(node, SyntaxError):
            offset = max(0, (node.offset or 1) - 1)
            column = len((node.text or "")[:offset].encode("utf8")) + 1
        else:
            column = node.col_offset + 1
        rows.append(
            {
                "id": code,
                "path": str(path),
                "line": line,
                "column": column,
                **explain(code),
                "confidence": "high" if code in {"HFR006", "HFR010"} else "possible",
            }
        )

    try:
        tree = ast.parse(source)
    except SyntaxError as error:
        ask("HFR010", error)
        return rows
    ignore = suppressed(source)
    guards = {}
    chains = dependency_chain(tree)

    def visit(node, func=None, depth=0, calls=0):
        if isinstance(node, FUNCTION):
            if node.name in chains:
                ask("HFR009", node)
            func = node
            depth = 0
            if node.name in {
                "do",
                "do_it",
                "process_data",
                "handle_data",
                "func",
                "foo",
            }:
                ask("HFR005", node)
            for default in node.args.defaults + node.args.kw_defaults:
                if isinstance(default, (ast.Dict, ast.List, ast.Set)):
                    ask("HFR006", default)
            body = node.body
            if (
                len(body) == 1
                and not node.decorator_list
                and isinstance(body[0], ast.Return)
            ):
                call = body[0].value
                params = node.args
                if (
                    isinstance(call, ast.Call)
                    and isinstance(call.func, ast.Name)
                    and not call.func.id[0].isupper()
                    and not call.keywords
                    and not (
                        params.vararg
                        or params.kwarg
                        or params.kwonlyargs
                        or params.defaults
                    )
                    and call.args
                    and all(isinstance(arg, ast.Name) for arg in call.args)
                    and [a.arg for a in params.posonlyargs + params.args]
                    == [a.id for a in call.args]
                ):
                    ask("HFR008", node)
        if func and not func.name.startswith("_"):
            for statement in duplicate_outputs(node):
                ask("HFR011", statement)
        if (
            isinstance(node, ast.If)
            and func
            and (
                isinstance(node.body[0], ast.Raise)
                or (
                    isinstance(node.body[0], ast.Return)
                    and isinstance(node.body[0].value, ast.Constant)
                    and node.body[0].value.value
                    in ("denied", "forbidden", "unauthorized")
                )
            )
        ):
            guard = (ast.dump(node.test), ast.dump(node.body[0]))
            if guards.setdefault(guard, func) is not func:
                ask("HFR003", node)
        if isinstance(node, (ast.If, ast.For, ast.While, ast.Match)):
            depth += 1
            if depth == 3:
                ask("HFR007", node)
        if isinstance(node, (ast.BoolOp, ast.IfExp)) and any(
            possible_write(n) for n in ast.walk(node)
        ):
            ask("HFR001", node)
        if isinstance(node, ast.Return):
            value = node.value
            if (
                isinstance(value, (ast.IfExp, ast.BoolOp))
                and not (
                    func and func.name.startswith(("can_", "may_", "is_", "allows_"))
                )
                and any(name(n) in POLICY for n in ast.walk(value))
            ):
                ask("HFR002", node)
            if (
                (isinstance(value, ast.Attribute) and value.attr == "__dict__")
                or (
                    isinstance(value, ast.Call)
                    and name(value.func) in {"vars", "asdict", "model_dump"}
                )
                or (
                    isinstance(value, ast.Dict)
                    and any(name(k).lower() in PRIVATE for k in value.keys)
                )
            ):
                ask("HFR004", node)
        calls = calls + 1 if isinstance(node, ast.Call) else 0
        if calls == 4:
            ask("HFR009", node)
        for child in ast.iter_child_nodes(node):
            # An elif belongs to the same decision.
            branch = (
                isinstance(node, ast.If)
                and isinstance(child, ast.If)
                and child in node.orelse
                and child.col_offset == node.col_offset
            )
            visit(child, func, depth - int(branch), calls)

    visit(tree)
    return sorted(rows, key=lambda r: (r["line"], r["column"], r["id"]))


def sources(path):
    if path.is_symlink():
        raise ValueError("Choose a regular source path")
    if path.is_dir():
        for root, dirs, files in os.walk(path, onerror=raise_error):
            dirs[:] = sorted(
                d
                for d in dirs
                if not d.startswith(".")
                and d not in {"venv", "node_modules", "target", "build", "__pycache__"}
            )
            for file in sorted(files):
                candidate = Path(root) / file
                if file.endswith(".py") and not candidate.is_symlink():
                    yield candidate
    elif path.suffix == ".py":
        yield path
    else:
        raise ValueError("Choose a Python file or project")


def raise_error(error):
    raise error


def options(config):
    strict = config.get("strict", False)
    ignore = config.get("ignore", [])
    if type(strict) != bool or not isinstance(ignore, list):
        raise ValueError("Use a boolean strict and a list of known ignore IDs")
    for code in ignore:
        explain(code)
    return strict, ignore


def project(path, config):
    from ._authoring import read_local

    strict, ignore = options(config)
    rows = []
    count = 0
    for file in sources(path):
        text = read_local(file, scan=True)
        if text is None:
            raise ValueError(f"Missing {file}")
        rows.extend(r for r in analyze(file, text) if r["id"] not in ignore)
        count += 1
    return {"files": count, "findings": rows}, bool(rows) and strict
