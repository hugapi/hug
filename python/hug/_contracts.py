"""Conservative, import-free client contracts for public scalar and list operations."""

import ast
import inspect
import math
import re
from dataclasses import dataclass
from datetime import date, datetime, time
from decimal import Decimal
from functools import lru_cache
from pathlib import Path
from uuid import UUID

from ._registry import _HTTP, bindings
from ._signatures import _hide_default
from .types import local_iso

_TYPES = {"int": int, "bool": bool, "str": str, "float": float}
_JSON = {
    int: "integer",
    bool: "boolean",
    str: "string",
    float: "number",
    UUID: "string",
    Decimal: "string",
    date: "string",
    time: "string",
    datetime: "string",
}
_LISTS = {list[t]: t for t in _TYPES.values()}
_FORMATS = {UUID: "uuid", Decimal: "decimal"}
P = inspect.Parameter


_CALENDAR = (date, time, datetime)


@lru_cache(maxsize=3)
def _calendar_input(kind):
    """Use the native field schema so accepted precision matches the host."""
    import json

    from . import _native

    field = ("value", kind.__name__, [], None, False, False, True)
    plan = (None, "calendar", "", [field])
    operation = json.loads(_native.openapi_operation(plan, "post", "/", "{}", None))
    return operation["requestBody"]["content"]["application/json"]["schema"][
        "properties"
    ]["value"]


def _wire(kind, value, name, *, query=False):
    if kind in _LISTS and type(value) is list:
        if len(value) > 128:
            raise TypeError(f"{name}: expected up to 128 items")
        if query and not value:
            raise ValueError(f"{name}: a repeated query requires at least one value")
        value = value.copy()
    _check(kind, value, name)
    if kind in _CALENDAR:
        return local_iso(value, name)
    return str(value) if kind in _FORMATS else value


def _matches(kind, spec, *, result=False, query=False):
    if kind in _LISTS:
        from ._snapshot import _SCALARS

        expected = {"type": "array", "items": _SCALARS[_LISTS[kind]]}
        if not result:
            expected["maxItems"] = 128
            if query:
                expected["minItems"] = 1
        return {
            k: v
            for k, v in spec.items()
            if k not in ("title", "description", "examples")
        } == expected
    if kind in _CALENDAR:
        from ._snapshot import _SCALARS

        expected = _SCALARS[kind] if result else _calendar_input(kind)
        return all(spec.get(k) == v for k, v in expected.items()) and not set(
            spec
        ) - expected.keys() - {"title", "examples", "default"}
    if spec.get("type") != _JSON[kind]:
        return False
    if kind in _FORMATS or kind is str:
        return spec.get("format") == _FORMATS.get(kind)
    return True


@dataclass(frozen=True)
class Operation:
    name: str
    sig: inspect.Signature
    doc: str
    method: str
    path: str

    def bind(self, args, kwargs):
        bound = self.sig.bind(*args, **kwargs)
        bound.apply_defaults()
        for key, value in bound.arguments.items():
            kind = self.sig.parameters[key].annotation
            bound.arguments[key] = _wire(kind, value, key, query=self.method == "get")
        return bound.arguments

    def verify(self, schema, result):
        properties = schema.get("properties", {})
        if properties.keys() != self.sig.parameters.keys() or not _matches(
            self.sig.return_annotation, result, result=True
        ):
            raise ValueError(f"{self.name}: destination contract changed")
        required = set(schema.get("required", ()))
        for key, p in self.sig.parameters.items():
            spec = properties[key]
            default = (
                P.empty if p.default is P.empty else _wire(p.annotation, p.default, key)
            )
            if (
                not _matches(p.annotation, spec, query=self.method == "get")
                or (key in required) != (p.default is P.empty)
                or p.default is not P.empty
                and (
                    type(spec.get("default")) is not type(default)
                    or spec["default"] != default
                )
                or p.annotation not in _CALENDAR
                and p.annotation not in _LISTS
                and set(spec)
                - {"type", "format", "default", "description", "title", "examples"}
            ):
                raise ValueError(f"{self.name}: incompatible field {key}")

    def verify_http(self, description):
        try:
            op = description["paths"][self.path][self.method]
            result = op["responses"]["200"]["content"]["application/json"]["schema"]
            schema = http_fields(self.method, self.path, op)
            # Hug adds its own path grammar to string captures. The native
            # router enforces it. Keep rejecting unrelated schema restrictions.
            for param in op.get("parameters", ()):
                if param["in"] == "path":
                    spec = param["schema"]
                    if (
                        spec.get("type") == "string"
                        and spec.get("minLength") == 1
                        and spec.get("not")
                        == {"pattern": r"^\.{1,2}$|[/\\%\u0000-\u001f\u007f-\u009f]"}
                    ):
                        schema["properties"][param["name"]] = {
                            k: v
                            for k, v in spec.items()
                            if k not in ("minLength", "not")
                        }
            self.verify(schema, result)
        except (KeyError, TypeError, AttributeError) as exc:
            raise ValueError(
                f"{self.name}: expected a described {self.method.upper()} {self.path} with a JSON result"
            ) from exc


def http_fields(method, path, op):
    params = op.get("parameters", [])
    if method not in ("get", "post", "put", "patch", "delete") or any(
        p["in"] not in ("query", "path") for p in params
    ):
        raise ValueError("Unsupported HTTP parameters.")
    for param in params:
        if param["schema"].get("type") == "array" and (
            param["in"] != "query"
            or param.get("explode") is not True
            or param.get("style") != "form"
        ):
            raise ValueError("Expected repeated query parameters.")
    locations = {p["name"] for p in params if p["in"] == "path"}
    if (
        len({p["name"] for p in params}) != len(params)
        or locations != set(re.findall(r"\{([^{}]+)\}", path))
        or any(p["name"] in locations and not p.get("required") for p in params)
    ):
        raise ValueError("Ambiguous or changed HTTP parameter locations.")
    if method in ("post", "put", "patch"):
        if len(locations) != len(params):
            raise ValueError("Mixed query and body inputs need an explicit client.")
        body = op.get("requestBody", {})
        schema = body["content"]["application/json"]["schema"] if body else {}
        properties = schema.get("properties", {})
        if locations.intersection(properties) or (body and "properties" not in schema):
            raise ValueError("Use distinct path parameters and a JSON object body.")
        return {
            "properties": {p["name"]: p["schema"] for p in params} | properties,
            "required": [*locations, *schema.get("required", ())],
        }
    if "requestBody" in op:
        raise ValueError("Use a separate client for this request body.")
    return {
        "properties": {p["name"]: p["schema"] for p in params},
        "required": [p["name"] for p in params if p.get("required")],
    }


def _check(kind, value, name):
    if kind in _LISTS:
        if type(value) is not list or len(value) > 128:
            raise TypeError(f"{name}: expected a list of up to 128 items")
        for item in value:
            _check(_LISTS[kind], item, name)
        return
    if (
        type(value) is not kind
        or kind is Decimal
        and not value.is_finite()
        or kind is float
        and not math.isfinite(value)
        or kind is int
        and not -(2**63) <= value < 2**63
    ):
        raise TypeError(
            f"{name}: expected a finite {kind.__name__} in the supported wire range"
        )


def _annotation(node, types):
    if (
        isinstance(node, ast.Subscript)
        and isinstance(node.value, ast.Name)
        and node.value.id == "list"
        and isinstance(node.slice, ast.Name)
        and node.slice.id in _TYPES
    ):
        return list[_TYPES[node.slice.id]]
    if isinstance(node, ast.Name) and node.id in types:
        return types[node.id]
    raise TypeError("Use supported scalar annotations in the client stub.")


def _stub(path):
    if path.suffix != ".pyi" or path.stat().st_size > 65536:
        raise ValueError("Select a .pyi file up to 64 KiB.")
    types = _TYPES.copy()
    for node in ast.parse(path.read_bytes()).body:
        if isinstance(node, ast.ImportFrom) and not node.level:
            permitted = {
                ("uuid", "UUID"): UUID,
                ("decimal", "Decimal"): Decimal,
                **{("datetime", t.__name__): t for t in _CALENDAR},
            }
            for imported in node.names:
                kind = permitted.get((node.module, imported.name))
                if kind is None or imported.asname is not None:
                    raise ValueError(
                        "Use unaliased UUID, Decimal, date, time or datetime imports in client stubs."
                    )
                types[imported.name] = kind
            continue
        if (
            isinstance(node, ast.Expr)
            and isinstance(node.value, ast.Constant)
            and isinstance(node.value.value, str)
        ):
            continue
        if (
            not isinstance(node, ast.FunctionDef)
            or node.decorator_list
            or node.args.vararg
            or node.args.kwarg
            or getattr(node, "type_params", ())
        ):
            raise ValueError("Use plain function declarations in a client stub.")
        doc = ast.get_docstring(node)
        body = node.body[int(doc is not None) :]
        if body and (
            len(body) != 1
            or not isinstance(body[0], ast.Expr)
            or not isinstance(body[0].value, ast.Constant)
            or body[0].value.value is not Ellipsis
        ):
            raise ValueError("Use an ellipsis for each stub body.")
        a = node.args
        pos = a.posonlyargs + a.args
        defaults = [None] * (len(pos) - len(a.defaults)) + a.defaults + a.kw_defaults
        params = []
        for i, (arg, default) in enumerate(
            zip(pos + a.kwonlyargs, defaults, strict=True)
        ):
            kind = (
                P.POSITIONAL_ONLY
                if i < len(a.posonlyargs)
                else P.POSITIONAL_OR_KEYWORD
                if i < len(pos)
                else P.KEYWORD_ONLY
            )
            params.append(
                P(
                    arg.arg,
                    kind,
                    annotation=_annotation(arg.annotation, types),
                    default=P.empty if default is None else ast.literal_eval(default),
                )
            )
        yield Operation(
            node.name,
            inspect.Signature(
                params, return_annotation=_annotation(node.returns, types)
            ),
            doc or "",
            "post",
            "/" + node.name,
        )


def _module(module, version):
    from ._signatures import signature

    entries = bindings(module)
    if not entries and version is None:
        for name in vars(module).get("__all__", ()):
            fn = vars(module).get(name)
            if (
                not inspect.isfunction(fn)
                or fn.__module__ != module.__name__
                or fn.__name__ != name
            ):
                raise ValueError("Use explicit public functions in a module contract.")
            yield Operation(
                name, signature(fn), inspect.getdoc(fn) or "", "post", "/" + name
            )
        return
    for entry in entries:
        if entry.kind not in _HTTP or entry.version != version:
            continue
        fn = entry.function
        if (
            entry.inputs
            or entry.defaults
            or entry.output
            or entry.kind not in ("get", "post")
        ):
            raise ValueError("Use a separate contract for custom HTTP bindings.")
        sig = signature(fn, entry)
        params = [
            p
            for p in sig.parameters.values()
            if p.name not in entry.provide
            and not getattr(p.annotation, "directive", False)
        ]
        yield Operation(
            fn.__name__,
            sig.replace(parameters=params),
            inspect.getdoc(fn) or "",
            entry.kind,
            entry.name,
        )


def from_execution(client, contract):
    from ._execution import digest, encode

    params = []
    for key, kind, choices, default, keyword, nullable, required in contract["fields"]:
        if kind not in _TYPES or choices or nullable:
            raise ValueError(f"Unsupported execution field {key}")
        params.append(
            P(
                key,
                P.KEYWORD_ONLY if keyword else P.POSITIONAL_OR_KEYWORD,
                annotation=_TYPES[kind],
                default=P.empty if required else default,
            )
        )
    results = [
        kind
        for name, kind in _TYPES.items()
        if digest(encode(name)) == contract["result"]
    ]
    if not results:
        raise ValueError("Use a scalar execution return type.")
    op = Operation(
        contract["name"],
        inspect.Signature(params, return_annotation=results[0]),
        contract["doc"],
        "post",
        "/" + contract["name"],
    )
    return _method(client, op)


def install(client, interface, version=None):
    if interface is None:
        return
    operations = (
        _stub(Path(interface))
        if isinstance(interface, (str, Path))
        else _module(interface, version)
    )
    selected = {}
    for op in operations:
        if (
            not op.name.isidentifier()
            or op.name.startswith("_")
            or op.name in selected
            or inspect.getattr_static(client, op.name, None) is not None
        ):
            raise ValueError(f"Ambiguous or reserved client operation {op.name!r}.")
        if (
            op.sig.return_annotation not in _JSON
            and op.sig.return_annotation not in _LISTS
        ):
            raise TypeError(f"{op.name}: unsupported return contract")
        for k, p in op.sig.parameters.items():
            if (
                k.startswith("_")
                or _hide_default(k)
                or k in ("url", "method", "headers", "url_params", "self")
                or (
                    p.annotation not in _JSON
                    and (p.annotation not in _LISTS or p.default is not P.empty)
                )
                or p.kind in (P.VAR_POSITIONAL, P.VAR_KEYWORD)
            ):
                raise TypeError(f"{op.name}: unsupported parameter {k}")
            if p.default is not P.empty:
                _check(p.annotation, p.default, k)
        if version is not None and not op.path.startswith(f"/v{version}/"):
            raise ValueError("Choose an explicitly versioned module contract.")
        selected[op.name] = op
    if not selected:
        raise ValueError("No matching public operations in the selected contract.")
    for name, op in selected.items():
        setattr(client, name, _method(client, op))


def _method(client, op):
    def invoke(*args, **kwargs):
        values = op.bind(args, kwargs)
        response = client._invoke(op, values)
        if response.status_code != 200:
            from .use import ServiceError

            raise ServiceError(response)
        try:
            result = response.data
            if (
                op.sig.return_annotation in _FORMATS
                or op.sig.return_annotation in _CALENDAR
            ):
                from .types import convert

                if type(result) is not str:
                    raise TypeError("Expected a textual result.")
                result = convert(op.sig.return_annotation, result)
                if (
                    type(result) is datetime
                    and result.utcoffset() is None
                    or type(result) is time
                    and result.tzinfo is not None
                ):
                    raise TypeError("Expected an aware timestamp or a local time.")
            _check(op.sig.return_annotation, result, "result")
        except (TypeError, ValueError, ArithmeticError) as exc:
            raise TypeError(
                "Unexpected result. Check effects before trying again."
            ) from exc
        return result

    invoke.__name__ = op.name
    invoke.__doc__ = op.doc
    invoke.__signature__ = op.sig
    invoke.__annotations__ = {k: p.annotation for k, p in op.sig.parameters.items()} | {
        "return": op.sig.return_annotation
    }
    return invoke
