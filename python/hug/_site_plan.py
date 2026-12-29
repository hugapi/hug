"""Source classification. This module never loads an application."""

import ast
import re
from pathlib import Path


def entry(target):
    path = Path(target)
    if path.is_symlink():
        raise ValueError("Choose a real site path")
    if path.is_dir():
        files = sorted(path.glob("*.py"))
        path = (
            path / "app.py"
            if (path / "app.py").exists() or len(files) != 1
            else files[0]
        )
    if path.is_symlink() or not path.is_file() or path.suffix != ".py":
        raise ValueError("Choose an app.py or a single Python file")
    return path.resolve()


def local(path):
    if path != "/" and (
        not path.startswith("/")
        or any(
            not re.fullmatch(r"[\w-][\w.-]*", part) or part.endswith(".")
            for part in path[1:].split("/")
        )
    ):
        raise ValueError(f"Unsafe website path {path!r}")
    return path


def reason(fn, dec, path, globals_):
    opts = {k.arg: k.value for k in dec.keywords}
    if ast.unparse(dec.func) not in ("hug.page", "page"):
        return "HTTP operation"
    if len(fn.decorator_list) != 1 or "provide" in opts or None in opts:
        return "provider or additional decorator"
    if "static" in opts and ast.unparse(opts["static"]) != "True":
        return "static disabled or unknown"
    params = set(re.findall(r"{(\w+)}", path))
    args = fn.args
    if (
        args.vararg
        or args.kwarg
        or args.posonlyargs
        or args.defaults
        or any(args.kw_defaults)
        or {a.arg for a in args.args + args.kwonlyargs} != params
        or any(p.startswith("_") for p in params)
    ):
        return "request parameters"
    if params and "generate" not in opts:
        return "no finite generator"
    explicit = "static" in opts or "generate" in opts
    return inspect_body(fn, explicit, globals_, set())


def inspect_body(fn, explicit, globals_, seen):
    # Follow local helpers and module data, including generators. Never
    # evaluate an annotation, call an initializer or resolve an import.
    if fn in seen:
        return ""
    seen.add(fn)
    if isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)):
        parts = list(fn.body)
    else:
        parts = [fn]
    nodes = [node for part in parts for node in ast.walk(part)]
    bound = {
        node.id
        for node in nodes
        if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Store)
    }
    bound.update(node.arg for node in nodes if isinstance(node, ast.arg))
    if isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)):
        bound.update(a.arg for a in fn.args.args + fn.args.kwonlyargs)
    pure = {
        "hug.heading",
        "hug.collection",
        "Path",
        "range",
        "tuple",
        "list",
        "dict",
        "hug.column",
        "hug.row",
        "hug.text",
        "hug.link",
        "hug.image",
        "hug.html",
        "hug.markdown",
        "hug.card",
        "hug.section",
        "sorted",
        "min",
        "max",
        "len",
        "str",
        "date.fromisoformat",
    }
    for node in nodes:
        if isinstance(
            node,
            (
                ast.Global,
                ast.Nonlocal,
                ast.Delete,
                ast.AugAssign,
                ast.With,
                ast.Import,
                ast.ImportFrom,
                ast.NamedExpr,
                ast.Await,
            ),
        ):
            return "runtime dependency"
        if isinstance(node, ast.Assign) and any(
            not isinstance(t, ast.Name) for t in node.targets
        ):
            return "mutation"
        if isinstance(node, (ast.Name, ast.Attribute)):
            name = node.id if isinstance(node, ast.Name) else node.attr
            if re.search(
                r"(^|_)(actor|request|context|session|cookies?|user|private|secret|password|token|environ|getenv|headers?|auth|current|credentials|store|random|time|now|today|form|table|button|action|effect|write|read|open|save|append|update|remove|delete|execute|fetch|send|print|eval|exec|system|unlink|mkdir|touch|rename|replace_file|pop|clear)(_|$)",
                name.lower(),
            ) or (name.startswith("_") and name != "__file__"):
                return "private, interactive or effectful dependency"
        if isinstance(node, ast.Name) and node.id not in bound and node.id in globals_:
            value = globals_[node.id]
            if isinstance(value, ast.ClassDef):
                if any(
                    not isinstance(n, (ast.AnnAssign, ast.Pass)) for n in value.body
                ):
                    return "unverified constructor"
            elif (
                isinstance(value, (ast.FunctionDef, ast.AsyncFunctionDef))
                and value.decorator_list
            ):
                return "decorated helper"
            elif why := inspect_body(value, explicit, globals_, seen):
                return why
        if isinstance(node, ast.Call):
            name = ast.unparse(node.func)
            if isinstance(globals_.get(name), ast.ClassDef):
                continue
            if name not in pure and not name.endswith(".strftime") and not explicit:
                return "review helper and declare static=True"
    return ""


def plan(path):
    rows = []
    body = ast.parse(path.read_bytes(), filename=str(path)).body
    globals_ = {
        item.name: item
        for item in body
        if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))
    }
    for item in body:
        if isinstance(item, (ast.Assign, ast.AnnAssign)):
            for target in (
                item.targets if isinstance(item, ast.Assign) else [item.target]
            ):
                if isinstance(target, ast.Name) and item.value:
                    globals_[target.id] = item.value
    for fn in body:
        if not isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        for dec in fn.decorator_list:
            if not isinstance(dec, ast.Call) or ast.unparse(dec.func).split(".")[
                -1
            ] not in [
                "page",
                "get",
                "post",
                "put",
                "delete",
                "patch",
                "head",
                "stream",
                "ui",
            ]:
                continue
            route = dec.args[0] if dec.args else None
            url = (
                route.value
                if isinstance(route, ast.Constant) and type(route.value) is str
                else ""
            )
            why = reason(fn, dec, url, globals_) if url else "nonliteral route"
            for kw in dec.keywords:
                if not why and kw.arg == "generate":
                    generator = globals_.get(ast.unparse(kw.value))
                    if (
                        not isinstance(generator, ast.FunctionDef)
                        or generator.decorator_list
                    ):
                        why = "use a local undecorated public generator"
                    else:
                        why = inspect_body(generator, True, globals_, set())
            rows.append(
                {
                    "path": url,
                    "function": fn.name,
                    "line": dec.lineno,
                    "reason": why,
                    "mode": "dynamic"
                    if why
                    else "generated"
                    if "{" in url
                    else "static",
                }
            )
    return rows
