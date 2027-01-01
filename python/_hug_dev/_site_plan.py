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


def matches(pattern, path):
    """Match path segments only. The HTTP router still validates typed fields."""
    parts = pattern.split("/")
    values = path.split("/")
    return len(parts) == len(values) and all(
        bool(value) if part.startswith("{") and part.endswith("}") else part == value
        for part, value in zip(parts, values, strict=True)
    )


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


def local_references(parts, parameters):
    """Identify individual local reads, respecting expression scopes."""
    local = set()

    def stores(node):
        # Assignments anywhere in a function bind that function's names.
        # Comprehensions and lambdas introduce their own scopes.
        if isinstance(
            node,
            (
                ast.Lambda,
                ast.GeneratorExp,
                ast.ListComp,
                ast.SetComp,
                ast.DictComp,
                ast.FunctionDef,
                ast.AsyncFunctionDef,
                ast.ClassDef,
            ),
        ):
            return
        if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Store):
            parameters.add(node.id)
        for child in ast.iter_child_nodes(node):
            stores(child)

    def visit(node, names):
        if isinstance(node, ast.Name):
            if isinstance(node.ctx, ast.Store) or node.id in names:
                local.add(node)
            return
        if isinstance(node, ast.Lambda):
            visit(node.args, names)
            visit(
                node.body,
                names
                | {
                    a.arg
                    for a in node.args.posonlyargs
                    + node.args.args
                    + node.args.kwonlyargs
                },
            )
            return
        if isinstance(
            node, (ast.GeneratorExp, ast.ListComp, ast.SetComp, ast.DictComp)
        ):
            for clause in node.generators:
                visit(clause.iter, names)
                visit(clause.target, names)
                names = names | {
                    n.id
                    for n in ast.walk(clause.target)
                    if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store)
                }
                for test in clause.ifs:
                    visit(test, names)
            if isinstance(node, ast.DictComp):
                visit(node.key, names)
                visit(node.value, names)
            else:
                visit(node.elt, names)
            return
        for child in ast.iter_child_nodes(node):
            visit(child, names)

    for part in parts:
        stores(part)
    for part in parts:
        visit(part, parameters)
    return local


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
    parameters = set()
    if isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)):
        parameters.update(a.arg for a in fn.args.args + fn.args.kwonlyargs)
        if fn.args.defaults or any(fn.args.kw_defaults):
            return "unverified helper defaults"
    bound = local_references(parts, parameters)
    pure = {
        "hug.heading",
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
    destinations = {
        n.args[1]
        for n in nodes
        if isinstance(n, ast.Call)
        and ast.unparse(n.func) == "hug.link"
        and len(n.args) == 2
    }
    for node in nodes:
        if node in destinations and isinstance(node, ast.Name):
            page = globals_.get(node.id)
            if isinstance(page, (ast.FunctionDef, ast.AsyncFunctionDef)) and any(
                isinstance(d, ast.Call) and ast.unparse(d.func) == "hug.page"
                for d in page.decorator_list
            ):
                continue
        if isinstance(
            node,
            (
                ast.FunctionDef,
                ast.AsyncFunctionDef,
                ast.ClassDef,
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
        if isinstance(node, (ast.Attribute, ast.Subscript)) and isinstance(
            node.ctx, ast.Store
        ):
            return "mutation"
        if isinstance(node, ast.Assign) and any(
            not isinstance(t, ast.Name) for t in node.targets
        ):
            return "mutation"
        if isinstance(node, (ast.Name, ast.Attribute)):
            name = node.id if isinstance(node, ast.Name) else node.attr
            if (
                isinstance(node, ast.Name)
                and node in bound
                and not name.startswith("_")
            ):
                continue
            if re.search(
                r"(^|_)(api_key|actor|request|context|session|cookies?|user|private|secret|password|token|environ|getenv|headers?|auth|current|credentials|store|random|time|now|today|form|table|button|action|effect|write|read|open|save|append|update|remove|delete|execute|fetch|send|print|eval|exec|system|unlink|mkdir|touch|rename|replace_file|pop|clear)(_|$)",
                name.lower(),
            ) or (name.startswith("_") and name != "__file__"):
                return f"private, interactive or effectful dependency {name} at line {node.lineno}"
            if isinstance(node, ast.Name) and not explicit and name not in globals_:
                return f"unverified value {name} at line {node.lineno}. Review and declare static=True only for public data"
        if isinstance(node, ast.Name) and node not in bound and node.id in globals_:
            value = globals_[node.id]
            if value is None:
                continue
            if isinstance(value, ast.alias):
                if not explicit:
                    return f"unverified import {node.id} at line {node.lineno}"
                continue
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


def public_data(node, records):
    """Recognize literal data and frozen records without calling constructors."""
    if isinstance(node, ast.Constant):
        return True
    if isinstance(node, (ast.List, ast.Tuple)):
        return all(public_data(v, records) for v in node.elts)
    if isinstance(node, ast.Dict):
        return all(public_data(v, records) for v in node.keys + node.values)
    return (
        isinstance(node, ast.Call)
        and isinstance(node.func, ast.Name)
        and node.func.id in records
        and all(public_data(v, records) for v in node.args)
        and all(k.arg and public_data(k.value, records) for k in node.keywords)
    )


def declarations(body):
    """Separate explicit helper review from the much smaller automatic subset."""
    known = {}
    automatic = {}
    records = set()
    duplicate = set()
    declarative = True

    def bind(name, value):
        if name in known:
            duplicate.add(name)
        known[name] = value

    for item in body:
        if isinstance(item, (ast.Import, ast.ImportFrom)):
            for alias in item.names:
                name = alias.asname or alias.name.split(".")[0]
                if name == "*":
                    return {}, {}
                trusted = (
                    isinstance(item, ast.Import) and alias.name == name == "hug"
                ) or (
                    isinstance(item, ast.ImportFrom)
                    and not item.level
                    and (item.module, alias.name, name)
                    in {
                        ("datetime", "date", "date"),
                        ("dataclasses", "dataclass", "dataclass"),
                    }
                )
                bind(name, None if trusted else alias)
                if trusted:
                    automatic[name] = None
        elif isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)):
            bind(item.name, item)
            # Registration arguments, defaults and foreign decorators can
            # execute before the first request and change module data.
            if (
                any(isinstance(n, ast.Global) for n in ast.walk(item))
                or any(
                    not isinstance(d, ast.Constant)
                    for d in [*item.args.defaults, *item.args.kw_defaults]
                    if d is not None
                )
                or any(
                    not isinstance(d, ast.Call)
                    or ast.unparse(d.func)
                    not in {
                        "hug.page",
                        "hug.get",
                        "hug.post",
                        "hug.put",
                        "hug.patch",
                        "hug.delete",
                        "hug.head",
                        "hug.options",
                    }
                    or any(isinstance(n, ast.Call) and n is not d for n in ast.walk(d))
                    for d in item.decorator_list
                )
            ):
                declarative = False
        elif isinstance(item, ast.ClassDef):
            bind(item.name, item)
            if (
                not item.bases
                and not item.keywords
                and "dataclass" in automatic
                and [ast.unparse(d) for d in item.decorator_list]
                == ["dataclass(frozen=True)"]
                and all(
                    isinstance(n, ast.AnnAssign)
                    and n.value is None
                    and isinstance(n.target, ast.Name)
                    and ast.unparse(n.annotation) in {"str", "int", "bool", "float"}
                    for n in item.body
                )
            ):
                records.add(item.name)
                automatic[item.name] = item
            else:
                declarative = False
        elif isinstance(item, (ast.Assign, ast.AnnAssign)):
            targets = item.targets if isinstance(item, ast.Assign) else [item.target]
            if (
                len(targets) == 1
                and isinstance(targets[0], ast.Name)
                and item.value is not None
            ):
                name = targets[0].id
                bind(name, item.value)
                if public_data(item.value, records):
                    automatic[name] = item.value
                else:
                    declarative = False
            else:
                declarative = False
        elif isinstance(item, ast.Expr) and (
            isinstance(item.value, ast.Constant)
            or isinstance(item.value, ast.Call)
            and ast.unparse(item.value.func) in ("hug.site", "hug.assets")
        ):
            continue
        else:
            declarative = False
    if not declarative or duplicate:
        automatic = {
            key: value
            for key, value in automatic.items()
            if value is None and key not in duplicate
        }
    else:
        for name in (
            "str",
            "tuple",
            "list",
            "dict",
            "len",
            "range",
            "min",
            "max",
            "sorted",
        ):
            if name not in known:
                automatic[name] = None
    # A callable destination is safe to reference, but not to call. The
    # decorated-helper check still refuses other uses of a page function.
    for name, fn in known.items():
        if (
            name not in duplicate
            and isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef))
            and any(
                isinstance(d, ast.Call) and ast.unparse(d.func) == "hug.page"
                for d in fn.decorator_list
            )
        ):
            automatic[name] = fn
    restrict_mutable_data(body, automatic)
    return known, automatic


def restrict_mutable_data(body, automatic):
    """Only infer mutable literals when every use is in a public read."""
    mutable = {
        name
        for name, value in automatic.items()
        if isinstance(value, ast.expr)
        and any(isinstance(n, (ast.List, ast.Dict)) for n in ast.walk(value))
    }
    if not mutable:
        return
    for item in body:
        reads = {
            n
            for n in ast.walk(item)
            if isinstance(n, ast.Name)
            and isinstance(n.ctx, ast.Load)
            and n.id in mutable
        }
        if not reads:
            continue
        if (
            isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef))
            and len(item.decorator_list) == 1
        ):
            dec = item.decorator_list[0]
            if (
                isinstance(dec, ast.Call)
                and ast.unparse(dec.func) == "hug.page"
                and dec.args
                and isinstance(dec.args[0], ast.Constant)
                and isinstance(dec.args[0].value, str)
                and not any(k.arg in ("static", "generate") for k in dec.keywords)
                and not reason(item, dec, dec.args[0].value, automatic)
            ):
                for statement in item.body:
                    reads.difference_update(ast.walk(statement))
        for ref in reads:
            automatic.pop(ref.id, None)


def plan(path):
    rows = []
    body = ast.parse(path.read_bytes(), filename=str(path)).body
    globals_, automatic = declarations(body)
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
                "options",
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
            reviewed = any(k.arg in ("static", "generate") for k in dec.keywords)
            why = (
                reason(fn, dec, url, globals_ if reviewed else automatic)
                if url
                else "nonliteral route"
            )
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
