"""Generate an OpenAPI 3 description without adding public routes."""

import re

from hug import types


def _schema(annotation):
    for converter, name in (
        (int, "integer"),
        (types.number, "integer"),
        (float, "number"),
        (types.float_number, "number"),
        (bool, "boolean"),
        (types.boolean, "boolean"),
        (types.smart_boolean, "boolean"),
        (dict, "object"),
        (str, "string"),
        (types.text, "string"),
    ):
        if annotation is converter:
            return {"type": name}
    origin = getattr(annotation, "__origin__", None)
    if (
        annotation in (list, tuple)
        or origin in (list, tuple)
        or isinstance(annotation, (types.Multiple, types.DelimitedList))
    ):
        args = getattr(annotation, "__args__", ())
        return {"type": "array", "items": _schema(args[0]) if args else {}}
    if origin is dict or hasattr(annotation, "load"):
        return {"type": "object"}
    if isinstance(annotation, str):
        return {"description": annotation}
    return {}


def _operation(handler, method, path):
    function = handler.interface.spec
    annotations = function.__annotations__
    operation = {"responses": {"default": {"description": "API response"}}}
    if function.__doc__:
        operation["description"] = function.__doc__.strip()
    fields = re.findall(r"{([^{}]+)}", path)
    params = []
    body = {}
    required = []
    for name in fields:
        params.append(
            {
                "name": name,
                "in": "path",
                "required": True,
                "schema": _schema(annotations.get(handler.map_params.get(name, name), str)),
            }
        )
    for name in handler.parameters:
        if (
            name in fields
            or name in handler.directives
            or name in ("request", "response", "api_version", "self")
        ):
            continue
        schema = _schema(annotations.get(handler.map_params.get(name, name), str))
        if method in ("post", "put", "patch") and handler.parse_body:
            body[name] = schema
            if name in handler.required:
                required.append(name)
        else:
            params.append(
                {
                    "name": name,
                    "in": "query",
                    "required": name in handler.required,
                    "schema": schema,
                }
            )
    if params:
        operation["parameters"] = params
    if body:
        if "body" in body:
            schema = body["body"] if "body" in annotations else {}
        else:
            schema = {"type": "object", "properties": body}
            if required:
                schema["required"] = required
        media = "application/octet-stream" if handler.parse_body == "raw" else "application/json"
        operation["requestBody"] = {
            "required": bool(required),
            "content": {media: {"schema": schema}},
        }
    return operation


def generate(http, title=None, version="1.0.0"):
    """Describe public HTTP routes, including explicit API versions."""
    paths = {}
    for base, routes in http.routes.items():
        for url, methods in routes.items():
            for method, versions in methods.items():
                method = method.lower()
                if method not in (
                    "get",
                    "put",
                    "post",
                    "delete",
                    "options",
                    "head",
                    "patch",
                    "trace",
                ):
                    continue
                for number, handler in versions.items():
                    if handler.private:
                        continue
                    path = base + ("/v{}".format(number) if number else "") + url
                    path = re.sub(r"{([^}:]+):[^}]+}", r"{\1}", path)
                    paths.setdefault(path, {})[method] = _operation(handler, method, path)
    return {
        "openapi": "3.0.3",
        "info": {"title": title or http.api.name or "API", "version": str(version)},
        "paths": paths,
    }
