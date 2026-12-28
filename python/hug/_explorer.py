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
        try:
            result = subprocess.run(
                [Path(sys.executable).with_name("hug"), "inspect", target, "--json"],
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.PIPE,
                timeout=15,
                check=False,
            )
        except subprocess.TimeoutExpired:
            raise ValueError(
                "Local function lookup timed out. Choose FILE.py:FUNCTION or browse stdlib."
            ) from None
        if not result.returncode:
            return None
        if not result.stderr.startswith(b"hug: No matching function "):
            raise ValueError(
                "Cannot identify a unique local function. Check hug inspect "
                + target
                + " first."
            )
    if Path(root + ".py").exists() or Path(root).is_dir():
        raise ValueError(
            f"Ambiguous library origin for {root}. Use FILE.py:FUNCTION for local code or browse stdlib."
        )
    return target


def _control(field):
    if field["kind"] in ("VAR_POSITIONAL", "VAR_KEYWORD"):
        return "json"
    hint = field["annotation"].removeprefix("typing.")
    hint = hint.removesuffix(" | None")
    if hint.startswith("Optional["):
        hint = hint[9:-1]
    alternatives = set(hint.split(" | "))
    if "str" in alternatives or hint in (
        "AnyStr",
        "LiteralString",
        "_DecimalNew",
        "StrPath",
    ):
        return "text"
    if alternatives.intersection(
        {"bytes", "bytearray", "ReadableBuffer", "_AsciiBuffer", "Buffer", "memoryview"}
    ):
        return "utf8"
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
    prefix = []
    fields = symbol["parameters"]
    if (
        symbol["kind"] == "property"
        and module == "pathlib"
        and name
        in {
            "PurePath.parts",
            "PurePath.name",
            "PurePath.stem",
            "PurePath.suffix",
            "PurePath.parent",
        }
    ):
        reason = ""
    if not reason and not permitted(module, name):
        reason = (
            "Browse only. This operation has not been reviewed for local execution."
        )
    if not reason and symbol["kind"] in ("method", "property"):
        constructor = symbols.get(name.partition(".")[0])
        if not constructor or constructor["reason"]:
            reason = "Review the constructor before using this method."
        else:
            prefix = [
                dict(p, name="new." + p["name"]) for p in constructor["parameters"]
            ]

    def controls(params):
        fields = []
        for field in prefix + params:
            hint = field["annotation"].removeprefix("typing.")
            if hint.startswith(("Callable[", "type[")) or hint == "None":
                if field["required"]:
                    return {
                        "reason": "This signature needs a Python object. Choose another overload or write a wrapper.",
                        "parameters": [],
                    }
                # Preserve Python defaults. Data-only forms cannot supply classes
                # or callable objects. The full declaration remains visible.
                continue
            fields.append(dict(field, control=_control(field)))
        return {"reason": reason, "parameters": fields}

    form = dict(symbol, **controls(fields))
    variants = form.pop("variants", [])
    if variants and not reason:
        form["variants"] = [
            dict(variant, **controls(variant["parameters"])) for variant in variants
        ]
    return form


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
            or set(message) - {"variant"} != {"action", "module", "symbol", "values"}
            or not self.current
            or self.current[0] != module
        ):
            raise ValueError("Review the module and choose a function before running.")
        form = self.current[1].get(message["symbol"])
        if not form:
            raise ValueError("Choose a listed function.")
        if "variant" in message:
            index = message["variant"]
            choices = form.get("variants", [])
            if type(index) is not int or not 0 <= index < len(choices):
                raise ValueError("Choose a listed overload.")
            form = {**form, **choices[index]}
        if form["reason"]:
            raise ValueError(form["reason"])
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
    call = {key: form[key] for key in ("name", "kind", "parameters")}
    payload = json.dumps([module, origin, call, values]).encode()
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
