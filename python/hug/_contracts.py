"""Conservative, import-free client contracts for public scalar operations."""

import ast
import inspect
import math
import re
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path
from uuid import UUID

from ._registry import _HTTP, bindings
from ._signatures import _hide_default

_TYPES = {"int": int, "bool": bool, "str": str, "float": float}
_JSON = {
    int: "integer",
    bool: "boolean",
    str: "string",
    float: "number",
    UUID: "string",
    Decimal: "string",
}
_FORMATS = {UUID: "uuid", Decimal: "decimal"}
P = inspect.Parameter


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
            _check(kind, value, key)
            if kind in _FORMATS:
                bound.arguments[key] = str(value)
        return bound.arguments

    def verify(self, schema, result):
        properties = schema.get("properties", {})
        if (
            properties.keys() != self.sig.parameters.keys()
            or result.get("type") != _JSON[self.sig.return_annotation]
            or self.sig.return_annotation in _FORMATS
            and result.get("format") != _FORMATS[self.sig.return_annotation]
            or self.sig.return_annotation is str
            and result.get("format") is not None
        ):
            raise ValueError(f"{self.name}: destination contract changed")
        required = set(schema.get("required", ()))
        for key, p in self.sig.parameters.items():
            spec = properties[key]
            if (
                spec.get("type") != _JSON[p.annotation]
                or p.annotation in _FORMATS
                and spec.get("format") != _FORMATS[p.annotation]
                or p.annotation is str
                and spec.get("format") is not None
                or (key in required) != (p.default is P.empty)
                or p.default is not P.empty
                and (
                    type(spec.get("default")) is not type(p.default)
                    or spec["default"] != p.default
                )
                or set(spec)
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
    if isinstance(node, ast.Name) and node.id in types:
        return types[node.id]
    raise TypeError("Use supported scalar annotations in the client stub.")


def _stub(path):
    if path.suffix != ".pyi" or path.stat().st_size > 65536:
        raise ValueError("Select a .pyi file up to 64 KiB.")
    types = _TYPES.copy()
    for node in ast.parse(path.read_bytes()).body:
        if isinstance(node, ast.ImportFrom) and not node.level and len(node.names) == 1:
            imported = node.names[0]
            kind = {("uuid", "UUID"): UUID, ("decimal", "Decimal"): Decimal}.get(
                (node.module, imported.name)
            )
            if kind and imported.asname is None:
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
        sig = signature(fn)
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
        if op.sig.return_annotation not in _JSON:
            raise TypeError(f"{op.name}: unsupported return contract")
        for k, p in op.sig.parameters.items():
            if (
                k.startswith("_")
                or _hide_default(k)
                or k in ("url", "method", "headers", "url_params", "self")
                or p.annotation not in _JSON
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
            if op.sig.return_annotation in _FORMATS:
                from .types import convert

                if type(result) is not str:
                    raise TypeError("Expected a textual result.")
                result = convert(op.sig.return_annotation, result)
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
