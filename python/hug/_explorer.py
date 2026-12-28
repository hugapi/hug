"""Local standard-library browser shared by terminal and Flutter hosts."""

import json
import subprocess
import sys
from pathlib import Path


def explorer_target(args):
    """Keep explicit paths, project options and local function names local."""
    options = [s for s in args if s in ("--web", "--no-open")]
    names = [s for s in args if s not in options]
    if len(names) != 1 or len(options) != len(set(options)):
        return None
    target = names[0]
    if target == "stdlib":
        return target
    root = target.split(".")[0]
    if (
        root not in sys.stdlib_module_names
        or target.endswith(".py")
        or not all(s.isidentifier() for s in target.split("."))
    ):
        return None
    if "." not in target:
        # A successful local selection has priority over e.g. a module named
        # time. This asks the source reader only, never the runtime loader.
        result = subprocess.run(
            [Path(sys.executable).with_name("hug"), "inspect", target, "--json"],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            check=False,
        )
        if not result.returncode:
            return None
    return target


def _control(field):
    if field["kind"] in ("VAR_POSITIONAL", "VAR_KEYWORD"):
        return "json"
    hint = field["annotation"].removeprefix("typing.")
    hint = hint.removesuffix(" | None")
    if hint.startswith("Optional["):
        hint = hint[9:-1]
    if hint in ("str", "bytes", "AnyStr", "LiteralString") or hint.startswith("str |"):
        return "text"
    if hint in ("int", "SupportsIndex", "_SupportsIndex"):
        return "integer"
    if hint in ("float", "SupportsFloat", "_SupportsFloatOrIndex", "_Float"):
        return "number"
    if hint == "bool" or (not hint and field["default"] in ("True", "False")):
        return "boolean"
    if hint.startswith(("list[", "dict[", "tuple[", "set[", "Mapping[")):
        return "json"
    return "auto"


def _form(module, symbol, symbols):
    from ._explorer_call import permitted

    name = symbol["name"]
    reason = symbol["reason"]
    fields = symbol["parameters"]
    if not reason and not permitted(module, name):
        reason = (
            "Browse only. This operation has not been reviewed for local execution."
        )
    if not reason and symbol["kind"] == "method":
        constructor = symbols.get(name.partition(".")[0])
        if not constructor or constructor["reason"]:
            reason = "Review the constructor before using this method."
        else:
            fields = [
                dict(p, name="new." + p["name"]) for p in constructor["parameters"]
            ] + fields
    return dict(
        symbol, reason=reason, parameters=[dict(p, control=_control(p)) for p in fields]
    )


class Explorer:
    """One catalog per launch. Only the currently displayed module can run."""

    def __init__(self, target="stdlib"):
        from ._stdlib import inventory

        self.modules = {item["name"]: item for item in inventory()}
        self.module = self.symbol = ""
        self.current = None
        if target != "stdlib":
            module = target
            while module and module not in self.modules:
                module = module.rpartition(".")[0]
            if not module:
                raise ValueError("Unknown standard library module.")
            self.module = module
            self.symbol = target[len(module) + 1 :]

    def request(self, message):
        try:
            return self._request(message)
        except (ValueError, TypeError, KeyError, OSError, RecursionError) as exc:
            return {"error": str(exc)[:500] or "Check the selected module and inputs."}

    def _request(self, message):
        from ._stdlib import describe

        if not isinstance(message, dict):
            raise TypeError("Choose an explorer action.")
        if message == {"action": "inventory"}:
            self.current = None
            return {
                "modules": list(self.modules.values()),
                "module": self.module,
                "symbol": self.symbol,
            }
        module = message.get("module")
        item = self.modules.get(module)
        if not item or not item["available"]:
            raise ValueError((item and item["reason"]) or "Choose an available module.")
        if message == {"action": "describe", "module": module}:
            self.current = None
            data = describe(module)
            symbols = {s["name"]: s for s in data["symbols"]}
            forms = [_form(module, s, symbols) for s in data["symbols"]]
            self.current = (module, {s["name"]: s for s in forms})
            return dict(data, symbols=forms)
        if (
            message.get("action") != "run"
            or set(message) != {"action", "module", "symbol", "values"}
            or not self.current
            or self.current[0] != module
        ):
            raise ValueError("Review the module and choose a function before running.")
        form = self.current[1].get(message["symbol"])
        if not form or form["reason"]:
            raise ValueError((form and form["reason"]) or "Choose a listed function.")
        values = message["values"]
        fields = {p["name"] for p in form["parameters"]}
        if (
            not isinstance(values, dict)
            or not fields.issuperset(values)
            or any(type(v) is not str for v in values.values())
            or sum(map(len, values.values())) > 65536
        ):
            raise ValueError("Use only the displayed fields, up to 65536 characters.")
        return _run(module, item["origin"], form, values)


def _run(module, origin, form, values):
    # Fresh interpreter, no project or site packages, no terminal input.
    # A process boundary allows us to stop a stalled call without replay.
    payload = json.dumps([module, origin, form, values]).encode()
    try:
        child = subprocess.run(
            [
                sys.executable,
                "-I",
                "-S",
                "-B",
                str(Path(__file__).with_name("_explorer_call.py")),
            ],
            input=payload,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            timeout=5,
            check=False,
        )
    except subprocess.TimeoutExpired:
        return {"error": "Stopped after five seconds. Try a smaller input."}
    if child.returncode or not child.stdout:
        return {
            "error": "The call stopped before returning a result. Try a smaller input."
        }
    return json.loads(child.stdout)
