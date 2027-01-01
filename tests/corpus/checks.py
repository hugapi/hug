"""Compare how interfaces describe a function, present a result and hide a name."""

import ast
import io
import json
import re
import subprocess
import sys
import sysconfig
import tempfile
from contextlib import redirect_stderr, redirect_stdout
from importlib.util import find_spec
from pathlib import Path

import adapters
from adapters import ADAPTERS, HERE
from cases import CASES, DESCRIPTIONS, OUTPUTS, Case
from differences import DESCRIBED, PRESENTED, RULE_TEXT, RULES

ROOT = HERE.parents[1]
LIMITS = {"minimum": "ge", "maximum": "le", "minLength": "min", "maxLength": "max"}
STATIC = {"int": "integer", "str": "string", "bool": "boolean"}


def hug(*args, cwd=HERE):
    """Run the installed native tool, which never imports these files."""
    program = Path(sysconfig.get_path("scripts")) / "hug"
    if sys.platform == "win32":
        program = program.with_suffix(".exe")
    result = subprocess.run(
        [program, *args],
        check=False,
        cwd=cwd,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=60,
    )
    assert result.returncode == 0, result.stderr
    return result.stdout


def field(kind, required, default=None, choices=(), limits=None):
    result = {"type": kind}
    if required:
        result["required"] = True
    if default is not None:
        result["default"] = default
    if choices:
        result["choices"] = list(choices)
    if limits:
        result["limits"] = limits
    return result


def json_fields(schema):
    """Read JSON Schema as published by HTTP, MCP and the small packages."""
    return {
        name: field(
            item["type"],
            name in schema.get("required", ()),
            item.get("default"),
            item.get("enum", ()),
            {short: item[key] for key, short in LIMITS.items() if key in item},
        )
        for name, item in schema["properties"].items()
    }


def static_fields(function):
    return {
        item["name"]: field(
            STATIC.get(item["type"], "string"),
            item["required"],
            None if item["default"] is None else ast.literal_eval(item["default"]),
            item["choices"],
            item.get("bounds", {}).get("limits"),
        )
        for item in function["fields"]
    }


def core_fields(description):
    """Read the plain data that the shared core gives every interface."""
    words = {"int": "integer", "str": "string", "bool": "boolean"}
    return {
        item["name"]: field(
            words[item["kind"]],
            item["required"],
            item.get("default"),
            item.get("choices", ()),
            item.get("limits"),
        )
        for item in description["inputs"]
    }


def core(module, function):
    """A description must survive JSON and name no value the source hides."""
    adapter = ADAPTERS["core"](adapters.implementation(ADAPTERS["core"]))
    found = adapter.hug.describe(adapter.function(module, function))
    assert json.loads(json.dumps(found)) == found
    return found


def published(name, module, function):
    """Return a schema and all public text about a function, or None if refused."""
    adapter = ADAPTERS[name](adapters.implementation(ADAPTERS[name]))
    try:
        target = adapter.function(module, function)
        try:
            bound = adapter.bind(target)
        except (TypeError, ValueError):
            return None
        adapter.bound[module, function] = bound
        with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
            if name == "http":
                document = bound.get("/openapi.json").data
                operation = document["paths"]["/corpus"]["post"]
                schema = operation["requestBody"]["content"]["application/json"]
                return schema["schema"], json.dumps(operation, ensure_ascii=False)
            if name == "mcp":
                (tool,) = adapter.session(bound, lambda c: c.list_tools())
                return tool.inputSchema, tool.model_dump_json()
            if name == "hug-http":
                _, data = adapter.request(bound, "GET", "/schema")
                return data["input"], json.dumps(data)
        case = Case(module, function, None, {})
        (listing,) = adapter.exchange(case, ("tools/list", {}))
        (tool,) = listing["tools"]
        return tool["inputSchema"], json.dumps(tool)
    finally:
        adapter.close()


def descriptions(names):
    """Every interface that accepts a function describes its inputs alike."""
    problems = []
    static = {}
    if "cli" in names:
        for module in ("plain", "rules"):
            report = json.loads(hug("inspect", str(HERE / f"{module}.py"), "--json"))
            static.update({(module, f["name"]): f for f in report["functions"]})
    alone = find_spec("hug") is None
    for key, expected in DESCRIPTIONS.items():
        if alone and key[0] != "plain":
            continue
        views = {}
        for name in ("http", "mcp", "hug-http", "hug-mcp"):
            if name in names and (found := published(name, *key)):
                views[name] = json_fields(found[0])
        if "core" in names:
            views["core"] = core_fields(core(*key))
        if static:
            views["static"] = static_fields(static[key])
        for name, view in views.items():
            known = DESCRIBED.get((name, key[1]), expected)
            if view != known:
                problems.append(f"{name} describes {key[1]} as {view}, not {known}")
    for function, text in RULES.items():
        for name in ("http", "mcp", "static", "core"):
            if name == "core" and name in names:
                public = json.dumps(core("rules", function), ensure_ascii=False)
            elif name == "static" and static:
                public = json.dumps(static["rules", function], ensure_ascii=False)
            elif name in names:
                public = published(name, "rules", function)[1]
            else:
                continue
            if (text in public) != (name in RULE_TEXT.get(function, ())):
                problems.append(f"{name}: description of {function} changed: {text!r}")
    return problems


def outputs(names):
    problems = []
    for name in ("cli", "http", "mcp"):
        if name not in names:
            continue
        adapter = ADAPTERS[name](adapters.implementation(ADAPTERS[name]))
        try:
            for function in OUTPUTS:
                outcome, ran = adapter.observe(Case("outputs", function, None, {}))
                result = "presented" if outcome.kind == "ok" else outcome.kind
                if outcome.kind == "ok" and "children" in str(outcome.detail):
                    result = "structure"
                if result != PRESENTED[function][name] or not ran:
                    problems.append(f"{name}: {function} is now {result}: {outcome}")
        finally:
            adapter.close()
    return problems


def examples():
    """A declared example is a corpus case, so every interface runs it."""
    report = json.loads(
        hug("inspect", str(HERE / "rules.py") + ":double", "--examples", "--json")
    )
    known = [(case.inputs, case.expect.detail) for case in CASES]
    return [
        f"example {item} has no matching case"
        for item in report["examples"]["cases"]
        if (item["inputs"], item["expectation"]["value"]) not in known
    ]


def spelling():
    """The reader sees the same options as the live command, without importing it."""
    module = adapters.load("plain", adapters.implementation(ADAPTERS["command"]))
    names = [name for name in vars(module) if name in functions("plain")]
    source = (HERE / "plain.py").read_text("utf-8")
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "app.py"
        bindings = "".join(f"c_{name} = hug.Command({name})\n" for name in names)
        path.write_text(source + "\n\n" + bindings, "utf-8")
        report = json.loads(
            hug("inspect", str(path), "--commands", "--json", cwd=folder)
        )
    problems = []
    read = {item["name"]: item["parameters"] for item in report["commands"]}
    if set(read) != set(names):
        problems.append(f"static commands: {sorted(read)}")
    for name, parameters in read.items():
        live = module.hug.Command(getattr(module, name))
        found = {flag: item["name"] for item in parameters for flag in item["names"]}
        expected = {flag: item for flag, item in live.flags.items() if item != "help"}
        needed = {item["name"] for item in parameters if item["required"]}
        if found != expected or needed != {
            item["name"] for item in live.plan["items"] if item.get("required")
        }:
            problems.append(f"static {name}: {found} {needed}, live: {expected}")
    return problems


def functions(module):
    tree = ast.parse((HERE / f"{module}.py").read_text("utf-8"))
    return [node.name for node in tree.body if isinstance(node, ast.FunctionDef)]


def sensitive_words():
    """Compare the two word lists where they are written."""

    def python(path):
        tree = ast.parse(path.read_text("utf-8"))
        rule = next(n for n in tree.body if getattr(n, "name", "") == "_sensitive")
        inside, whole = (
            {item.value for item in node.elts}
            for node in ast.walk(rule)
            if isinstance(node, ast.Tuple)
        )
        return inside, whole

    text = (ROOT / "crates/hug-source/src/parse.rs").read_text("utf-8")
    body = re.search(r"\nfn redaction\(.*?\n}\n", text, re.DOTALL)[0]
    inside = re.search(r"let blocked = \[(.*?)\]", body, re.DOTALL)[1]
    whole = re.search(r"matches!\(word, (.*?)\)", body)[1]
    rust = tuple(set(re.findall(r'"(\w+)"', part)) for part in (inside, whole))
    mine = python(ROOT / "packages/core/hug/_sensitive.py")
    if min(map(len, (*rust, *mine))) < 3:
        return ["could not read the sensitive names"]
    return [] if rust == mine else [f"sensitive names differ: {mine} and {rust}"]


def sensitive_names():
    """The same names stay hidden in Python and in the native reader."""
    from hug._sensitive import _hide_default

    names = [
        *("password", "db_password", "Passphrase", "apikey", "api_key", "token_count"),
        *("pin", "user_pin", "spin", "pinned", "otp", "opt", "pwd", "secretary"),
        *("key", "sort_key", "keyboard", "monkey", "credentials", "passcode", "name"),
    ]
    # The reader always hides text defaults. A number is shown unless its name matters.
    source = "".join(f"def f{i}({n}: int = 98765): ...\n" for i, n in enumerate(names))
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "names.py"
        path.write_text(source, "utf-8")
        report = json.loads(hug("inspect", str(path), "--json"))
    problems = []
    for name, function in zip(names, report["functions"], strict=True):
        hidden = "98765" not in json.dumps(function)
        if hidden != _hide_default(name):
            problems.append(f"{name}: native hidden={hidden}, Python disagrees")
    return problems
