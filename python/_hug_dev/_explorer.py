"""Local Python library browser shared by terminal and Flutter hosts."""

import ast
import json
import os
import subprocess
import sys
from pathlib import Path

from hug import _sensitive as _sensitive_names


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
    if target.endswith(".py") or not all(s.isidentifier() for s in target.split(".")):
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
    if root not in sys.stdlib_module_names:
        if Path(root + ".py").exists() or Path(root).is_dir():
            return None
        from . import _installed

        try:
            _installed.resolve(target)
        except ValueError:
            return None
    if Path(root + ".py").exists() or Path(root).is_dir():
        raise ValueError(
            f"Ambiguous library origin for {root}. Use FILE.py:FUNCTION for local code or browse stdlib."
        )
    return target


def type_details(evidence):
    """Explain the same evidence in sentence fragments on text surfaces."""
    if resolved := evidence.get("resolved"):
        yield f"Resolved {resolved}"
    if choices := evidence.get("choices"):
        yield "Choices " + ", ".join(map(repr, choices))
    for alias in evidence.get("aliases", []):
        yield f"Alias {alias['name']} · {alias['source']}"
    for name, structure in evidence.get("structures", {}).items():
        yield f"{structure['kind']} {name}"
        for field, hint in structure.get("fields", {}).items():
            key = evidence.get("typed_dict", {}).get(field)
            suffix = (
                (" · required" if key["required"] else " · optional") if key else ""
            )
            yield f"  {field} · {hint}{suffix}"
        if members := structure.get("members"):
            yield "  Members " + ", ".join(members)


def _hint(field):
    hint = field.get("resolved") or field["annotation"]
    hint = hint.removeprefix("typing.").removesuffix(" | None")
    if hint.startswith("Optional["):
        hint = hint[9:-1]
    return hint


def _choices(hint):
    if not hint.startswith("Literal["):
        return None
    try:
        values = ast.literal_eval("(" + hint[8:-1] + ",)")
    except (SyntaxError, ValueError, RecursionError):
        return None
    if values and all(isinstance(v, str) and v for v in values):
        return list(values)
    return None


def _alternatives(hint):
    """Only outer union members describe alternatives for the whole input."""
    if "[" not in hint:
        return set(hint.split(" | "))
    if "|" not in hint and not hint.startswith("Union["):
        return {hint}
    try:
        todo = [ast.parse(hint, mode="eval").body]
        names = set()
        while todo:
            match todo.pop():
                case ast.BinOp(left, ast.BitOr(), right):
                    todo.extend((left, right))
                case ast.Subscript(ast.Name("Union"), ast.Tuple(items)):
                    todo.extend(items)
                case ast.Subscript(ast.Name(name), _):
                    names.add(name + "[]")
                case ast.Name(name):
                    names.add(name)
                case _:
                    names.add(hint)
        return names
    except (SyntaxError, RecursionError, ValueError):
        return {hint}


def _control(field):
    if field["kind"] in ("VAR_POSITIONAL", "VAR_KEYWORD"):
        return "json"
    hint = _hint(field)
    if field.get("choices"):
        return "choice"
    if field["annotation"] == "ArrayLike":
        return "json"
    # Nested aliases may mention buffers or strings without making the
    # entire argument a buffer. Keep mixed collection/scalar inputs editable.
    alternatives = _alternatives(hint)
    if hint.startswith(("Sequence[", "Iterable[", "Collection[")) and " | " not in hint:
        return "auto"
    if "str" in alternatives and alternatives.intersection(
        {
            "Mapping[]",
            "dict[]",
            "list[]",
            "Dict[]",
            "List[]",
            "Sequence[]",
            "Iterable[]",
        }
    ):
        return "auto"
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
    if alternatives <= {
        "int",
        "float",
        "SupportsFloat",
        "SupportsIndex",
        "_SupportsFloatOrIndex",
        "_Float",
    }:
        return "number"
    if hint == "bool" or (not hint and field["default"] in ("True", "False")):
        return "boolean"
    if hint.startswith(
        (
            "list[",
            "dict[",
            "tuple[",
            "set[",
            "Mapping[",
            "List[",
            "Dict[",
            "Tuple[",
            "Set[",
        )
    ):
        return "json"
    return "auto"


def _form(module, symbol, symbols, *, external=False):
    from ._eligibility import permitted, readable_property, receiver_result
    from ._stdlib_inputs import adapt_field, function_field

    name = symbol["name"]
    reason = symbol["reason"]
    prefix = []
    fields = symbol["parameters"]
    if (
        not external
        and symbol["kind"] == "property"
        and reason == "Instance property. Read only."
        and readable_property(module, name)
    ):
        reason = ""
    if external and reason == "Requires asynchronous execution.":
        symbol = {**symbol, "async": True}
        reason = ""
    if not reason and not external and not permitted(module, name):
        reason = (
            "Browse only. This operation has not been reviewed for local execution."
        )
    if not reason and symbol["kind"] in ("method", "property"):
        constructor = symbols.get(name.partition(".")[0])
        if not constructor or constructor["reason"]:
            reason = "Review the constructor before using this method."
        else:
            # A method on an empty container cannot inspect the user's data.
            # Use the iterable overload only for reviewed collection receivers.
            if (
                module == "builtins"
                and constructor["name"]
                in {"bytes", "bytearray", "set", "frozenset", "list"}
                or module == "collections"
                and constructor["name"] == "deque"
            ):
                constructor = next(
                    (
                        v
                        for v in constructor.get("variants", ())
                        if v["parameters"]
                        and _hint(v["parameters"][0]).startswith("Iterable[")
                    ),
                    constructor,
                )
            prefix = [
                dict(p, name="new." + p["name"]) for p in constructor["parameters"]
            ]

    def controls(params):
        fields = []
        # A minimal form supplies both calls' required operands first. Merge
        # the two leading runs without reordering either Python signature.
        receiver = next(
            (i for i, p in enumerate(prefix) if not p["required"]), len(prefix)
        )
        method = next(
            (i for i, p in enumerate(params) if not p["required"]), len(params)
        )
        for field in (
            prefix[:receiver] + params[:method] + prefix[receiver:] + params[method:]
        ):
            hint = _hint(field)
            if external:
                issue = field.get("input_issue")
                if "typed_dict" in field and field["kind"].startswith("VAR_"):
                    issue = "Variadic TypedDict inputs are unsupported."
                if issue:
                    return {
                        "reason": reason
                        or f"{field['name']} — {issue} Write a wrapper.",
                        "parameters": [],
                    }
            if choices := _choices(hint):
                field = dict(field, choices=choices)
            if hint.startswith(("Callable[", "type[")) or hint == "None":
                # Only the one-shot stdlib catalog supplies these conversions.
                # Object-session descriptions have no constructor catalog.
                if (
                    not external
                    and not reason
                    and name in symbols
                    and symbol.get("source") == "typeshed"
                    and (choice := function_field(module, name, field, hint, params))
                ):
                    fields.append(choice)
                    continue
                if field["required"]:
                    return {
                        "reason": "This signature needs a Python object. Choose another overload or write a wrapper.",
                        "parameters": [],
                    }
                # Preserve Python defaults. Data-only forms cannot supply classes
                # or callable objects. The full declaration remains visible.
                continue
            field = dict(
                field,
                control="json"
                if external and "typed_dict" in field
                else _control(field),
            )
            fields.append(
                field if external or reason else adapt_field(module, name, field)
            )
        return {"reason": reason, "parameters": fields}

    form = dict(symbol, **controls(fields))
    if not external and not form.get("doc"):
        # Extension declarations often have a signature but no prose. Use
        # offline reference text only for an existing standard library symbol.
        from ._stdlib_docs import DOCS

        if doc := DOCS.get((module, name)):
            form.update(doc=doc, doc_source="CPython 3.12")
    if not external and not reason and (projection := receiver_result(module, name)):
        form["receiver_result"] = projection
        form["doc"] = (
            "Each run changes a fresh collection. The preview shows return_value and the updated receiver. "
            "No changes are saved.\n\n" + form["doc"]
        )
    variants = form.pop("variants", [])
    if variants and not reason:
        form["variants"] = [
            dict(variant, **controls(variant["parameters"])) for variant in variants
        ]
    return form


class Explorer:
    """One catalog per launch. Only the currently displayed module can run."""

    def __init__(self, target="stdlib", *, local_results=False):
        self.local_results = local_results
        self.module = self.symbol = ""
        self.current = None
        self.external = (
            target != "stdlib"
            and target.partition(".")[0] not in sys.stdlib_module_names
        )
        if self.external:
            from . import _installed

            self.module, self.symbol = _installed.resolve(target)
            entries = _installed.inventory(self.module)
            self.describe = _installed.describe
        else:
            from . import _stdlib

            entries = _stdlib.inventory()
            self.describe = _stdlib.describe
        self.modules = {item["name"]: item for item in entries}
        if target != "stdlib" and not self.external:
            module = target
            while module and module not in self.modules:
                module = module.rpartition(".")[0]
            if not module:
                raise ValueError("Unknown standard library module.")
            self.module = module
            self.symbol = target[len(module) + 1 :]

    def catalog(self):
        """Select all or one declaration through the same review as the UI."""
        module = self.module
        data = self.request({"action": "describe", "module": module})
        if "error" in data:
            raise ValueError(data["error"])
        target = module
        if self.symbol:
            target += "." + self.symbol
            symbols = [s for s in data["symbols"] if s["name"] == self.symbol]
            if not symbols:
                raise ValueError(
                    data.get("reason")
                    or f"No static declaration for {target}. Browse {module} or write an explicit wrapper."
                )
            data = {**data, "symbols": symbols}
        children = []
        if not self.symbol and self.external:
            children = [name for name in self.modules if name.startswith(module + ".")]
        return {
            "version": 2,
            "children": children,
            "target": target,
            "module": module,
            "external": self.external,
            "origin": data["origin"],
            "revision": data.get("revision"),
            "diagnostics": data.get("diagnostics", []),
            "symbols": data["symbols"],
        }

    def request(self, message):
        try:
            return self._request(message)
        except (ValueError, TypeError, KeyError, OSError, RecursionError) as exc:
            return {"error": str(exc)[:500] or "Check the selected module and inputs."}

    def _request(self, message):

        if not isinstance(message, dict):
            raise TypeError("Choose an explorer action.")
        if message == {"action": "inventory"}:
            from ._eligibility import reviewed_names

            self.current = None
            return {
                "modules": list(self.modules.values()),
                "reviewed": {} if self.external else reviewed_names(self.modules),
                "external": self.external,
                "module": self.module,
                "symbol": self.symbol,
            }
        module = message.get("module")
        item = self.modules.get(module)
        if not item or not item["available"]:
            raise ValueError((item and item["reason"]) or "Choose an available module.")
        if message == {"action": "describe", "module": module}:
            self.current = None
            data = self.describe(module)
            if self.external:
                if data["origin"] != item["origin"]:
                    raise ValueError("Package origin changed. Reopen the explorer.")
                if data["kind"] in ("package", "namespace"):
                    from . import _installed

                    children = [
                        child
                        for child in _installed.inventory(module)
                        if child["name"].rpartition(".")[0] == module
                    ]
                    self.modules.update((child["name"], child) for child in children)
                    data["children"] = children
            symbols = {s["name"]: s for s in data["symbols"]}
            forms = [
                _form(module, s, symbols, external=self.external)
                for s in data["symbols"]
            ]
            self.current = (module, {s["name"]: s for s in forms}, data)
            return dict(data, symbols=forms)
        if (
            message.get("action") != "run"
            or set(message) - {"variant", "trust"}
            != {"action", "module", "symbol", "values"}
            or not self.current
            or self.current[0] != module
        ):
            raise ValueError("Review the module and choose a function before running.")
        if self.external and message.get("trust") is not True:
            raise ValueError(
                "Review the origin and trust this package before importing it. Python imports and calls can have effects."
            )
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
        fields = {p["name"]: p for p in form["parameters"]}
        if (
            not isinstance(values, dict)
            or any(
                key not in fields
                or (
                    fields[key]["required"] if value is None else type(value) is not str
                )
                for key, value in values.items()
            )
            or sum(len(v) for v in values.values() if v is not None) > 65536
        ):
            raise ValueError("Use only the displayed fields, up to 65536 characters.")
        if self.external:
            from ._typed_dict import convert

            for field in form["parameters"]:
                if "typed_dict" not in field:
                    continue
                key = field["name"]
                raw = values.get(key)
                if raw is not None or field["required"]:
                    try:
                        convert(raw or "", field["typed_dict"])
                    except ValueError as exc:
                        return {"error": f"{key} — {exc}", "input_field": key}
        data = self.current[2]
        reply = _run(
            module,
            data["origin"],
            form,
            values,
            data["revision"] if self.external else None,
            local_results=self.local_results,
        )

        if self.external and reply.get("truncated"):
            preview = f"hug adapt {module}.{form['name']} --preview"
            if form["kind"] in ("method", "property"):
                preview += " --construct"
            if form.get("variants"):
                preview += f" --overload {message.get('variant', form['variant']) + 1}"
            reply["guidance"] = (
                "For a custom result, review a wrapper with "
                + preview
                + ". Choose a public attribute with --field NAME or review --result text before sharing."
            )
        return reply


def _run(module, origin, form, values, revision=None, *, local_results=False):
    # Only an explicitly trusted installed selection needs site packages.
    # A process boundary allows us to stop a stalled call without replay.
    call = {key: form[key] for key in ("name", "kind", "parameters")}
    command = [sys.executable, "-I", "-B"]
    env = None
    if revision is None:
        # A glibc locale archive can consume the worker's 256 MiB address
        # space before main(). CPython uses UTF-8 mode in the C locale.
        if sys.platform.startswith("linux"):
            env = {**os.environ, "LC_ALL": "C"}
        core = Path(_sensitive_names.__file__).parent
        command.extend(
            ["-S", str(Path(__file__).with_name("_explorer_call.py")), str(core)]
        )
    else:
        # Avoid creating a large native thread pool for tiny previews.
        env = {**os.environ, "OPENBLAS_NUM_THREADS": "1", "OMP_NUM_THREADS": "1"}
        command.extend(["-m", "hug._installed_call"])
        if local_results:
            command.append("--local-results")
        call["revision"] = revision
    payload = json.dumps([module, origin, call, values]).encode()
    try:
        child = subprocess.run(
            command,
            input=payload,
            env=env,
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
