"""Bounded syntax-only evidence for local functions and sibling modules."""

import ast
import json


def _name(node):
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        return _name(node.value) + "." + node.attr
    return "?"


def analyze(path, name):
    root = path.parent
    report = {
        "declared": [],
        "inferred": [],
        "observed": None,
        "unknown": [],
        "handlers": {},
    }
    modules = {}
    visited = set()
    work = 0

    def load(module):
        if module in modules:
            return modules[module]
        file = root.joinpath(*module.split(".")).with_suffix(".py")
        if (
            len(modules) >= 64
            or not file.is_file()
            or file.resolve() != file
            or not file.is_relative_to(root)
            or file.stat().st_size > 1024 * 1024
        ):
            return {}, {}
        functions, aliases = {}, {}
        for node in ast.parse(file.read_bytes()).body:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                functions[node.name] = node
            elif isinstance(node, ast.ImportFrom) and node.module and node.level <= 1:
                for item in node.names:
                    aliases[item.asname or item.name] = node.module + "." + item.name
            elif isinstance(node, ast.Import):
                for item in node.names:
                    aliases[item.asname or item.name] = item.name
        modules[module] = functions, aliases
        return functions, aliases

    def resolve(module, ref):
        functions, aliases = load(module)
        head, dot, tail = ref.partition(".")
        if head in aliases:
            return aliases[head] + dot + tail
        if head in functions:
            return module + "." + ref
        return ref

    def lookup(key):
        module, _, local = key.rpartition(".")
        fn = load(module)[0].get(local) if module else None
        decorators = {}
        if fn:
            for d in fn.decorator_list:
                if isinstance(d, ast.Call):
                    decorators[resolve(module, _name(d.func))] = d
        return module, fn, decorators

    def evidence(key, via, category):
        _module, _, decorators = lookup(key)
        marker = decorators.get("hug.effect")
        if marker is None:
            report["unknown"].append(via)
            return
        options = {k.arg: k.value for k in marker.keywords}

        def literal(key, default):
            if key not in options:
                return default
            node = options[key]
            return (
                node.value
                if isinstance(node, ast.Constant) and type(node.value) in (str, bool)
                else "unknown"
            )

        report[category].append(
            {
                "operation": key,
                "via": via,
                "kind": literal("kind", "write"),
                "approval": literal("approval", False),
            }
        )
        report["handlers"][key] = {
            k: _name(options[k]) for k in ("default", "simulate") if k in options
        }

    def walk(key, chain):
        nonlocal work
        work += 1
        module, fn, decorators = lookup(key)
        if not fn or key in visited or len(chain) > 32 or work > 256:
            report["unknown"].append(chain)
            return
        visited.add(key)
        for decorator in fn.decorator_list:
            expr = decorator.func if isinstance(decorator, ast.Call) else decorator
            label = resolve(module, _name(expr))
            if label == "hug.inject" and isinstance(decorator, ast.Call):
                for kw in decorator.keywords:
                    target = kw.value
                    if (
                        isinstance(target, ast.Call)
                        and resolve(module, _name(target.func)) == "hug.bind"
                        and target.args
                    ):
                        target = target.args[0]
                    callee = resolve(module, _name(target))
                    walk(callee, [*chain, f"{key}:{decorator.lineno}", callee])
                continue
            if label not in ("hug.effects", "hug.effect"):
                report["unknown"].append(
                    [*chain, f"{key}:{decorator.lineno}", "@" + label]
                )
        if not chain and "hug.effects" in decorators:
            for arg in decorators["hug.effects"].args:
                evidence(resolve(module, _name(arg)), [key], "declared")
        for statement in fn.body:
            for node in ast.walk(statement):
                if not isinstance(node, ast.Call):
                    continue
                callee = resolve(module, _name(node.func))
                via = [*chain, f"{key}:{node.lineno}", callee]
                _, helper, markers = lookup(callee)
                if "hug.effect" in markers:
                    evidence(callee, via, "inferred")
                elif helper:
                    walk(callee, via)
                else:
                    report["unknown"].append(via)

        visited.remove(key)

    walk(f"{path.stem}.{name}", [])
    report["limits"] = (
        "No runtime observations. Dynamic calls, imports, providers and raw I/O can have unknown effects."
    )
    return report


def inspect_effects(path, name, machine):
    report = analyze(path, name)
    if machine:
        print(json.dumps(report, sort_keys=True))
    else:
        for key, value in report.items():
            print(
                key.capitalize(),
                json.dumps(value) if value is not None else "not collected",
            )
    return 0
