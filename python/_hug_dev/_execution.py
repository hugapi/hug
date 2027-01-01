"""Explicitly selected execution. No Python objects cross the boundary."""

import ast
import hashlib
import json
import os
import re
import subprocess
import sys
from pathlib import Path

from hug._check import GuaranteeError

from . import _native, _worker
from ._signatures import _hide_default

LIMIT = 65536
VERSION = "hug.call/1"
UNKNOWN = (
    "Outcome unknown. Check the destination before trying again. No automatic retry."
)


def encode(data):
    wire = json.dumps(
        data, allow_nan=False, separators=(",", ":"), sort_keys=True
    ).encode()
    if len(wire) > LIMIT:
        raise ValueError("Use a smaller operation. The execution limit is 64 KiB.")
    return wire


def digest(data):
    return hashlib.sha256(data).hexdigest()


def _name(value):
    if (
        not isinstance(value, str)
        or not value.isidentifier()
        or value.startswith("_")
        or len(value) > 128
    ):
        raise ValueError("Select one public function by name.")
    return value


def _inspect(target, cwd, *, examples=False):
    cli = Path(sys.executable).with_name("hug.exe" if os.name == "nt" else "hug")
    result = subprocess.run(
        [cli, "inspect", target, "--json", *(["--examples"] if examples else [])],
        cwd=cwd,
        capture_output=True,
        timeout=15,
        check=False,
    )
    if result.returncode:
        raise ValueError(
            "Check the local function with hug inspect NAME. Use --remote-only to explicitly use a destination without local source."
        )
    return json.loads(result.stdout)


def source(operation, *, nested=False):
    item = _inspect(_name(operation), Path.cwd())
    path = Path(item["target"].rsplit(":", 1)[0])
    root = Path.cwd()
    allowed = (
        path.resolve().is_relative_to(root) if nested else path.resolve().parent == root
    )
    if not item["public"] or path.is_symlink() or not allowed:
        raise ValueError("Choose one ordinary public function in this directory.")
    return path.resolve()


def _field(field, bare, default):
    name = _name(field["name"])
    if _hide_default(name):
        raise ValueError("Keep sensitive inputs out of a shared description.")
    control = field["control"] or ""
    nullable = control.startswith("nullable_")
    control = control.removeprefix("nullable_")
    choices = field["choices"]
    kind = {
        "text": "str",
        "select": "str",
        "checkbox": "bool",
        "date": "date",
        "time": "time",
        "datetime-local": "datetime",
    }.get(control)
    if name in bare:
        kind = "str"
    if control == "number":
        kind = "int" if re.search(r"\bint\b", field["type"] or "") else "float"
    if field.get("validation") in ("nonempty", "email"):
        kind = field["validation"]
    if rule := field.get("bounds"):
        scalar = rule["scalar"]
        limits = json.dumps(rule["limits"], sort_keys=True)
        compiled = _native.ScalarRule(scalar, limits)
        kind = "length_str" if scalar == "str" else "range_" + scalar
        choices = [limits, f"Must be {compiled.requirement()}."]
    if not kind:
        raise ValueError(f"{name}: use a supported scalar input.")
    if not field["required"] and default is None:
        raise ValueError(f"{name}: use a literal default.")
    value = ast.literal_eval(default) if default is not None else None
    if isinstance(value, str) and value and value not in choices:
        raise ValueError(
            f"{name}: keep free text defaults private. Use an empty default."
        )
    return [
        name,
        kind,
        choices,
        value,
        field["binding"] == "keyword_only",
        nullable,
        field["required"],
    ]


def describe(path, operation):
    """Reduce Rust source evidence to a bounded, inert, public contract."""
    path = Path(path)
    name = _name(operation)
    raw = path.read_bytes()
    item = _inspect(f"{path.name}:{name}", path.parent)
    if not item["public"] or item["name"] != name or raw != path.read_bytes():
        raise ValueError("Check that the selected source is public and unchanged.")
    nodes = [
        n
        for n in ast.parse(raw).body
        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.name == name
    ]
    if len(nodes) != 1:
        raise ValueError("Select a single ordinary Python function.")
    node = nodes[0]
    for deco in node.decorator_list:
        if not ast.unparse(deco).startswith(("hug.example(", "hug.require(")):
            raise ValueError(
                "Choose an ordinary function without registered interfaces."
            )
    args = node.args
    params = args.posonlyargs + args.args + args.kwonlyargs
    if (
        args.vararg
        or args.kwarg
        or [p.arg for p in params] != [f["name"] for f in item["fields"]]
    ):
        raise ValueError("Use explicit public scalar inputs without providers.")
    defaults = (
        [None] * (len(params) - len(args.defaults) - len(args.kw_defaults))
        + args.defaults
        + args.kw_defaults
    )
    bare = item.get("selected_text", [])
    fields = [_field(f, bare, d) for f, d in zip(item["fields"], defaults, strict=True)]
    contract = {
        "version": VERSION,
        "name": name,
        "fields": fields,
        "text": bare,
        "doc": (item["doc"] or "").partition(">>>")[0].split("\n\n")[0][:1024],
        "result": digest(encode(item.get("return_type"))),
        "source": digest(raw),
    }
    _validate(contract, name)
    return contract


def _plain(text):
    return (
        type(text) is str
        and len(text) <= 1024
        and all(c.isprintable() or c == "\n" for c in text)
    )


def _validate(contract, name):
    encode(contract)
    if (
        set(contract)
        != {"version", "name", "fields", "text", "doc", "result", "source"}
        or contract["version"] != VERSION
        or contract["name"] != _name(name)
        or not _plain(contract["doc"])
        or not isinstance(contract["fields"], list)
        or len(contract["fields"]) > 64
        or type(contract["text"]) is not list
        or any(
            not re.fullmatch("[a-f0-9]{64}", contract[k]) for k in ("result", "source")
        )
    ):
        raise ValueError("Unsupported destination description.")
    fields = []
    for entry in contract["fields"]:
        key, kind, choices, value, keyword, nullable, required = entry
        if (
            _hide_default(_name(key))
            or kind
            not in (
                "str",
                "int",
                "float",
                "bool",
                "date",
                "time",
                "datetime",
                "email",
                "nonempty",
                "range_float",
                "range_int",
                "length_str",
            )
            or type(choices) is not list
            or len(choices) > 128
            or not all(_plain(c) for c in choices)
            or type(value) not in (str, bool, int, float, type(None))
            or isinstance(value, str)
            and not _plain(value)
            or any(type(b) is not bool for b in (keyword, nullable, required))
        ):
            raise ValueError("Invalid public input description.")
        fields.append(tuple(entry))
    if not set(contract["text"]) <= {f[0] for f in fields if f[1] == "str"}:
        raise ValueError("Invalid text inputs.")
    _native.check_plan((lambda: None, name, "", fields), False)
    return fields


def _same_fields(left, right):
    def normalized(fields):
        for key, kind, choices, *rest in fields:
            if kind in ("range_int", "range_float", "length_str"):
                choices = json.loads(choices[0])
            yield [key, kind, choices, *rest]

    return encode(list(normalized(left))) == encode(list(normalized(right)))


def _prepare(path, contract):
    from ._adaptive import select

    if digest(path.read_bytes()) != contract["source"]:
        raise ValueError("Source changed. Restart the destination.")
    name = contract["name"]
    (definition,) = (
        node
        for node in ast.parse(path.read_bytes()).body
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
        and node.name == name
    )
    first = (definition.decorator_list or [definition])[0].lineno
    module = _worker._load(path)
    fn = select(module, [name])[0]
    if (
        fn.__code__.co_firstlineno != first
        or Path(fn.__code__.co_filename).resolve() != path
        or hasattr(fn, "__signature__")
        or hasattr(fn, "__wrapped__")
        or digest(path.read_bytes()) != contract["source"]
    ):
        raise ValueError("Operation changed while loading. Review the source.")
    signature = _worker.resolved_signature(fn)
    if contract["text"]:
        signature = _worker.selected_signature(
            fn,
            path,
            name,
            (first, [f[0] for f in contract["fields"]], contract["text"]),
        )
    if _worker.registered(module):
        raise ValueError("Select an operation without a registered lifespan.")
    return fn, signature


def _dispatch(path, contract, event, generation, loaded):
    name = contract["name"]
    identity = digest(encode([contract, generation]))
    denied = {"status": "refused"}
    try:
        encode(event)
        if event == {"action": "describe", "name": name}:
            return {"contract": contract, "id": identity}
        if (
            type(event) is not dict
            or set(event) != {"action", "name", "id", "values"}
            or event["name"] != name
            or event["action"] != "invoke"
            or event["id"] != identity
            or type(event["values"]) is not dict
        ):
            return denied
        if digest(path.read_bytes()) != contract["source"]:
            return denied
        if identity not in loaded:
            loaded.clear()
            loaded[identity] = _prepare(path, contract)
        fn, signature = loaded[identity]
    except Exception:  # noqa: BLE001 - withhold private project errors
        return denied

    def execute(aw):
        plan = _worker._handler(fn, signature, "serve", None, aw)
        if not _same_fields(plan[3], contract["fields"]):
            return denied
        return json.loads(_native.invoke_json(plan, encode(event["values"]).decode()))

    try:
        reply = _worker._async_worker(execute)
        encode(reply)
        return reply
    except GuaranteeError:
        return {"status": "output_failed"}
    except Exception:  # noqa: BLE001 - withhold private project errors
        return {"status": "failed"}


_loaded = {}


def handle(filename, operation, event, contract):
    """AWS handler entry. The deployed package fixes the target before any event."""
    if operation != contract["name"]:
        return {"status": "refused"}
    path = Path(__file__).resolve().parents[1] / filename
    return _dispatch(
        path,
        contract,
        event,
        os.environ.get("AWS_LAMBDA_FUNCTION_VERSION", "local"),
        _loaded,
    )


def main(argv):
    try:
        if argv[0] in ("deploy", "status", "rollback", "undeploy"):
            from . import _aws

            return _aws.main(argv)
        from ._destination import run

        return run(argv)
    except KeyboardInterrupt:
        return 130
    except (
        TypeError,
        RecursionError,
        OverflowError,
        SyntaxError,
        subprocess.TimeoutExpired,
    ):
        print(
            "Cannot prepare this operation. Check the source and supported scalar fields.",
            file=sys.stderr,
        )
        return 2
    except (ValueError, RuntimeError, OSError, _native.PlanError) as exc:
        print(str(exc), file=sys.stderr)
        return 2


if __name__ == "__main__":
    _worker._handshake(sys.argv[1])
    sys.exit(main(sys.argv[2:]))
