"""Describe explicitly registered HTTP operations without invoking callbacks."""

import json
import math
import re
from copy import deepcopy
from http import HTTPStatus
from itertools import count

from ._effects import describe
from ._examples import examples
from ._projection import planning
from ._response import (
    FileResponse,
    body_annotation,
    primary_annotation,
    response_include,
)
from ._signatures import signature
from ._snapshot import _shape, output_shape

_HTTP = {
    "get",
    "post",
    "put",
    "patch",
    "delete",
    "head",
    "options",
    "stream",
    "stream_post",
}
_JSON = "application/json"


def _native_operation(entry, plan, method, result):
    from . import _native

    return json.loads(
        _native.openapi_operation(
            plan, method, entry.name, json.dumps(result), entry.timeout_ms
        )
    )


def _inputs(entry, plan, result):
    # Keep both body and URL encodings (especially nullable values and arrays)
    # in the native generator. The registration only selects their locations.
    body = entry.http_kind in ("post", "put", "patch")
    op = _native_operation(entry, plan, "post" if body else "get", result)
    from ._worker import describe_formats

    if body:
        describe_formats(
            plan[3], op["requestBody"]["content"][_JSON]["schema"]["properties"]
        )
    locations = getattr(plan[3], "locations", entry.inputs)
    whole = next(
        (name for name, source in locations.items() if source == ("body", "")), None
    )
    if body and locations:
        media = op["requestBody"]["content"][_JSON]
        schema = media["schema"]
        for param in _native_operation(entry, plan, "get", {})["parameters"]:
            name = param["name"]
            if name in locations and name != whole and param["in"] != "path":
                del schema["properties"][name]
                if name in schema["required"]:
                    schema["required"].remove(name)
                op.setdefault("parameters", []).append(param)
        if whole is not None:
            op["requestBody"]["x-hug-parameter"] = whole
            op["requestBody"]["required"] = whole in schema["required"]
            media["schema"] = schema["properties"][whole]
            op["responses"]["400"]["description"] = "Invalid JSON body or arguments"

    describe_formats(
        plan[3], {p["name"]: p["schema"] for p in op.get("parameters", ())}
    )
    cases = [case for case in examples(entry.function) if case.kind != "raises"]
    from urllib.parse import parse_qs

    if entry.deprecated:
        op["deprecated"] = True
    query_examples = parse_qs(entry.examples or "", max_num_fields=100)
    for param in op.get("parameters", ()):
        name = param["name"]
        if name in query_examples:
            param["example"] = query_examples[name][0]
        if name in locations:
            param["in"], param["name"] = locations[name]
            if param["in"] == "query" and "description" in param["schema"]:
                param["description"] = param["schema"]["description"]
            if param["in"] == "header" and param["schema"].get("type") == "array":
                param.update(style="simple", explode=False)
        samples = {
            f"case{i}": {"value": case.inputs[name]}
            for i, case in enumerate(cases, 1)
            if case.inputs.get(name) is not None
        }
        if samples:
            param.pop("example", None)
            param["examples"] = samples
    if body and cases:
        media = op["requestBody"]["content"][_JSON]
        samples = {}
        for i, case in enumerate(cases, 1):
            if whole is not None:
                # Examples currently support scalar inputs only. A nullable
                # model can have an explicit JSON null example.
                if (
                    whole not in case.inputs
                    or case.inputs[whole] is not None
                    or "null" not in media["schema"]["type"]
                ):
                    continue
                value = None
            else:
                value = {
                    k: v
                    for k, v in case.inputs.items()
                    if k in media["schema"]["properties"]
                }
            samples[f"case{i}"] = {"value": value}
        if samples:
            media["examples"] = samples
    if body and whole is None and query_examples and not entry.request_examples:
        media = op["requestBody"]["content"][_JSON]
        sample = {}
        for name, schema in media["schema"].get("properties", {}).items():
            if name not in query_examples or schema.get("writeOnly"):
                continue
            raw = query_examples[name][0]
            kind = schema.get("type")
            if kind == "string":
                sample[name] = raw
            elif kind in ("number", "integer", "boolean"):
                try:
                    value = json.loads(raw)
                except (ValueError, RecursionError):
                    continue
                allowed = {
                    "number": (float, int),
                    "integer": (int,),
                    "boolean": (bool,),
                }
                if type(value) in allowed[kind] and (
                    type(value) is not float or math.isfinite(value)
                ):
                    sample[name] = value
        if sample and "examples" not in media:
            media["examples"] = {"example": {"value": sample}}
    if body:
        from .input_format import describe_body

        describe_body(op, entry, plan[0])
        if hasattr(plan[0], "__hug_bodyless__"):
            del op["requestBody"]
        elif form := getattr(plan[0], "__hug_form_model__", None):
            content = op["requestBody"]["content"]
            model = content[_JSON]["schema"]
            if not whole:
                model = model["properties"][form]
            content["application/x-www-form-urlencoded"] = {"schema": deepcopy(model)}
        if hasattr(plan[0], "__hug_form_only__"):
            content = op["requestBody"]["content"]
            fallback = content.pop(_JSON)
            content.setdefault("application/x-www-form-urlencoded", fallback)
    return op


def _download_ranges(op, success):
    parameters = op.setdefault("parameters", [])
    for name, description in (
        ("Range", "One byte range, for example bytes=0-1023"),
        ("If-Range", "Apply Range only for a matching strong ETag"),
    ):
        if not any(
            p["in"] == "header" and p["name"].lower() == name.lower()
            for p in parameters
        ):
            parameters.append(
                {
                    "in": "header",
                    "name": name,
                    "description": description,
                    "schema": {"type": "string"},
                }
            )
    success.setdefault("headers", {})["Accept-Ranges"] = {
        "schema": {"type": "string", "enum": ["bytes"]}
    }
    content_range = {"Content-Range": {"schema": {"type": "string"}}}
    op["responses"]["206"] = {
        "description": "Partial Content",
        "content": success["content"],
        "headers": {**success["headers"], **content_range},
    }
    op["responses"]["416"] = {
        "description": "Range Not Satisfiable",
        "headers": content_range,
    }


def _responses(entry, op, result, annotation):
    responses = op["responses"]
    success = responses.pop("200")
    status = entry.status
    if entry.streaming and entry.stream_format == "binary":
        success = {
            "description": "Binary stream",
            "content": {"application/octet-stream": {"schema": result}},
        }
    elif entry.streaming:
        from ._streams import has_event_fields

        sse = entry.stream_format == "sse"
        unit = "server-sent event" if sse else "line"
        media = "text/event-stream" if sse else "application/x-ndjson"
        success = {
            "description": f"One JSON value per {unit}",
            "content": {
                media: {
                    "schema": {"type": "string"},
                    "x-hug-item-schema": result,
                }
            },
        }
        if has_event_fields(annotation):
            success["content"][media]["x-hug-sse-fields"] = ["event", "id", "retry"]
        if entry.heartbeat is not None:
            success["content"][media]["x-hug-heartbeat-seconds"] = entry.heartbeat
    elif body_annotation(annotation) is bytes:
        success["content"] = {
            "application/octet-stream": {
                "schema": {"type": "string", "format": "binary"}
            }
        }
    elif 300 <= status < 400 and result == {"type": "null"}:
        success.pop("content", None)
    if entry.media_type and "content" in success:
        success["content"] = {
            entry.media_type.partition(";")[0]: next(iter(success["content"].values()))
        }
    if entry.response_headers:
        success["headers"] = {
            name: {"description": description, "schema": {"type": "string"}}
            for name, description in entry.response_headers.items()
        }
    if annotation is FileResponse and entry.kind == "get" and status == 200:
        _download_ranges(op, success)
    responses[str(status)] = success
    if entry.inputs:
        responses["400"]["description"] = "Invalid request arguments or input location"
    # Only the stream handler skips the native bounded body extractor.
    if entry.kind == "stream":
        responses.pop("413", None)
    op["responses"]["400"]["content"] = {
        _JSON: {
            "schema": {
                "type": "object",
                "properties": {
                    "errors": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "properties": {
                                key: {"type": "string"}
                                for key in ("field", "code", "message")
                            },
                            "required": ["field", "code", "message"],
                        },
                    },
                    "error": {"type": "string"},
                },
            }
        }
    }
    if entry.validation_status == 422:
        responses["422"] = {
            "description": "Validation Error",
            "content": {
                _JSON: {
                    "schema": {
                        "type": "object",
                        "required": ["detail"],
                        "properties": {
                            "detail": {
                                "type": "array",
                                "items": {
                                    "type": "object",
                                    "required": ["loc", "msg", "type"],
                                    "properties": {
                                        "loc": {
                                            "type": "array",
                                            "items": {"type": ["string", "integer"]},
                                        },
                                        "msg": {"type": "string"},
                                        "type": {"type": "string"},
                                    },
                                },
                            }
                        },
                    }
                }
            },
        }
    for code, response_type in entry.responses.items():
        if type(code) is not int or not 200 <= code <= 599:
            raise ValueError("Use integer response statuses from 200 to 599.")
        try:
            reason = HTTPStatus(code).phrase
        except ValueError:
            reason = "Application response"
        response = {"description": reason}
        if response_type is not None:
            selection = response_include(annotation, response_type, entry.include)
            schema = _shape(
                body_annotation(response_type), selection, for_openapi=True
            )[2]
            if not (300 <= code < 400 and schema == {"type": "null"}):
                response["content"] = {_JSON: {"schema": schema}}
        responses[str(code)] = response
    for code, response in responses.items():
        if entry.kind == "head" or code in ("204", "205", "304"):
            response.pop("content", None)


def _named_examples(message, values, option):
    if not values:
        return
    media = message.get("content", {}).get(_JSON)
    if media is None:
        raise ValueError(f"{option} needs a JSON body.")
    samples = media.setdefault("examples", {})
    for name, value in values.items():
        if name in samples:
            raise ValueError(f"Duplicate public example {name!r}.")
        samples[name] = {"value": deepcopy(value)}


def _document(entries, title, version, settings, prefix="", *, other_heads=()):
    from ._registry import with_automatic_heads
    from .authentication import _security

    paths = {}
    ids = set()
    schemes = {}
    components = {}
    models = {}
    for name, schema in settings.get("schemas", {}).items():
        if isinstance(schema, type):
            if schema in models:
                raise ValueError("Choose one component name per response model.")
            models[schema] = name
            schema = _shape(schema, None, for_openapi=True)[2]
        components[name] = deepcopy(schema)
    for entry, plan in with_automatic_heads(entries, other_heads=other_heads):
        if entry.kind not in _HTTP:
            continue
        method = entry.http_kind
        path = entry.name
        methods = paths.setdefault(path, {})
        if method in methods:
            raise ValueError(f"Duplicate operation {method.upper()} {path}")
        identifier = entry.operation_id or (
            method + "_" + (re.sub("[^a-zA-Z0-9]+", "_", path).strip("_") or "root")
        )
        if identifier in ids:
            raise ValueError(
                f"Duplicate operation ID {identifier!r}. Set operation_id explicitly."
            )
        ids.add(identifier)
        sig = signature(entry.function, entry)
        result = output_shape(sig, entry, for_openapi=True)[2]
        if entry.exclude_unset and "required" in result:
            from ._models import wire_name

            model = entry.response_model
            required = {
                wire_name(model, k)
                for k, v in model.model_fields.items()
                if v.is_required()
            }
            # The recursive component shares this list with its root.
            result["required"][:] = [
                name for name in result["required"] if name in required
            ]
        op = _inputs(entry, plan, result)
        if (
            entry.kind == "patch"
            and "requestBody" in op
            and _JSON in op["requestBody"]["content"]
        ):
            from ._registry import UNSET

            for name, param in sig.parameters.items():
                if param.default is UNSET:
                    schema = op["requestBody"]["content"][_JSON]["schema"]
                    if op["requestBody"].get("x-hug-parameter") != name:
                        schema = schema["properties"][name]
                    schema.pop("default", None)
        if managed := describe(entry.function):
            op["x-hug-effects"] = managed

        if entry.version is not None:
            op["x-hug-version"] = entry.version
        elif entry.unversioned_only:
            op["x-hug-unversioned-only"] = True
        op["operationId"] = identifier
        op["description"] = op["description"].partition(">>>")[0].rstrip()
        if entry.summary:
            op["summary"] = entry.summary
        if entry.description:
            op["description"] = entry.description
        if entry.tags:
            op["tags"] = list(entry.tags)
        if entry.openapi_callbacks:
            op["callbacks"] = deepcopy(entry.openapi_callbacks)
        op.update(deepcopy(entry.openapi_extra))
        declared, required, challenges = _security(entry)
        if challenges:
            op["responses"]["401"] = {
                "description": "Missing or invalid credentials",
                "headers": {"WWW-Authenticate": {"schema": {"type": "string"}}},
                "content": {
                    _JSON: {
                        "schema": {
                            "type": "object",
                            "required": ["errors"],
                            "properties": {
                                "errors": {
                                    "type": "object",
                                    "additionalProperties": {"type": "string"},
                                }
                            },
                        }
                    }
                },
            }
        if declared:
            for name, scheme in declared.items():
                if schemes.setdefault(name, deepcopy(dict(scheme))) != scheme:
                    raise ValueError(f"Conflicting security scheme {name!r}")
            op["security"] = [required]
        primary = primary_annotation(sig.return_annotation, entry)
        _responses(entry, op, result, primary)
        success = op["responses"][str(entry.status)]
        _named_examples(
            op.get("requestBody", {}), entry.request_examples, "request_examples"
        )
        _named_examples(success, entry.response_examples, "response_examples")
        # A narrowed projection must never reference a wider component.
        if models:
            public = body_annotation(primary)
            media = success.get("content", {}).get(_JSON, {})
            name = models.get(public) if isinstance(public, type) else None
            if name and media.get("schema") == components[name]:
                media["schema"] = {"$ref": f"#/components/schemas/{name}"}
        methods[method] = op
    document = {
        "openapi": "3.1.0",
        "info": {"title": title, "version": version},
        "paths": paths,
    }

    def definitions(schema, refs=None):
        if not isinstance(schema, dict):
            return
        local = schema.pop("x-hug-definitions", {})
        if local:
            # A component name only identifies a model within this schema.
            # Move the whole graph together so mutual references stay local.
            for number in count(1):
                suffix = "" if number == 1 else f"_{number}"
                refs = {
                    f"#/components/schemas/{name}": f"#/components/schemas/{name}{suffix}"
                    for name in local
                }
                # Compare the published references, including a renamed
                # component's references to itself, before allocating a name.
                candidate = {
                    name + suffix: deepcopy(value) for name, value in local.items()
                }
                for value in candidate.values():
                    definitions(value, refs)
                if all(
                    components.get(name, value) == value
                    for name, value in candidate.items()
                ):
                    components.update(candidate)
                    break
        if refs and schema.get("$ref") in refs:
            schema["$ref"] = refs[schema["$ref"]]
        for child in schema.get("properties", {}).values():
            definitions(child, refs)
        for key in ("items", "additionalProperties"):
            definitions(schema.get(key), refs)
        for key in ("anyOf", "oneOf", "allOf", "prefixItems"):
            for child in schema.get(key, ()):
                definitions(child, refs)

    # Assign suffixes independently of route registration order.
    for path in sorted(paths):
        for method in sorted(paths[path]):
            operation = paths[path][method]
            for message in (
                operation.get("requestBody", {}),
                *operation["responses"].values(),
            ):
                for media in message.get("content", {}).values():
                    definitions(media.get("schema"))
                    definitions(media.get("x-hug-item-schema"))
    for component in list(components.values()):
        definitions(component)
    if schemes:
        document["components"] = {"securitySchemes": schemes}
    if components:
        document.setdefault("components", {})["schemas"] = components
    if settings.get("webhooks"):
        document["webhooks"] = deepcopy(settings["webhooks"])
    document.update(deepcopy(settings.get("extra", {})))
    if prefix:
        document["servers"] = [{"url": prefix}]
    return document


def openapi_for_python_client(document: dict) -> dict:
    """Copy a Hug OpenAPI document for generators requiring scalar headers.

    Pass repeated headers as one comma-separated string. Preserve the
    public list contract in x-hug-array-schema for tooling that needs it.
    """
    result = deepcopy(document)
    for methods in result["paths"].values():
        for method, operation in methods.items():
            if method not in _HTTP:
                continue
            for param in operation.get("parameters", ()):
                schema = param.get("schema", {})
                if param.get("in") != "header" or schema.get("type") != "array":
                    continue
                param["x-hug-array-schema"] = schema
                param["schema"] = {"type": "string"}
                param["description"] = (
                    param.get("description", "") + " Supply comma-separated values."
                ).strip()
                for sample in [param, *param.get("examples", {}).values()]:
                    key = "example" if sample is param else "value"
                    if isinstance(sample.get(key), list):
                        sample[key] = ",".join(
                            str(v).lower() if type(v) is bool else str(v)
                            for v in sample[key]
                        )
    return result


def _plans(entries, handler):
    for entry in entries:
        if entry.kind in _HTTP:
            fn = entry.function
            yield entry, handler(fn, signature(fn, entry), "dev", entry, None)


@planning()
def openapi(group, *, title=None, version=None):
    """Build an OpenAPI 3.1 document for a trusted application or group."""
    from ._worker import _handler

    settings = getattr(group, "__hug_docs__", None) or getattr(
        group, "__hug_openapi__", {}
    )
    return _document(
        _plans(group.__hug_bindings__, _handler),
        title or settings.get("title") or getattr(group, "title", None) or "Hug API",
        version
        or settings.get("version")
        or getattr(group, "version", None)
        or "unversioned",
        settings,
    )


def _navigation(settings, prefix, key):
    from . import _native
    from ._response import Response

    value = settings.get(key, "swagger")
    if value is None:
        return None
    if isinstance(value, Response):
        if (
            value.headers
            or value._extra_headers
            or value.background is not None
            or value.status is not None
        ):
            raise ValueError(
                f"Use a static {key} body without headers, status or background work."
            )
        if value.media_type == "application/json":
            return ("json", json.dumps(value.body, allow_nan=False))
        if (
            value.media_type in ("text/html", "text/html; charset=utf-8", "text/plain")
            and type(value.body) is str
        ):
            return ("text" if value.media_type == "text/plain" else "html", value.body)
        raise ValueError(f"Use a static HTML, text or JSON response for {key}.")
    if value == "swagger":
        # A disabled interactive page must not reappear on a fallback.
        return (value, "") if settings.get("docs_url", True) is not None else None
    if value == "openapi":
        if not settings.get("openapi_url"):
            raise ValueError("Enable openapi_url before choosing openapi.")
        return (value, "")
    if value in ("docs", "redoc"):
        value = settings.get(value + "_url")
    if (
        not isinstance(value, str)
        or not value.startswith("/")
        or "{" in value
        or (key == "root" and value == "/")
    ):
        raise ValueError(
            f"Choose swagger, openapi, an enabled docs or redoc page, a fixed local path or None for {key}."
        )
    _native.check_route(value, "get", None)
    return ("path", prefix + value)


def documentation_routes(group, plans, *, prefix="", local_docs=False):
    """Attach static documents to the same protected router as the operations."""
    from . import _native

    settings = vars(group).get("__hug_docs__")
    if settings is None:
        if not local_docs or "__hug_docs__" in vars(group):
            return []
        settings = {}
    paths = [(entry.name, entry.kind) for entry, _ in plans if entry.http]
    # Local module and file discovery can infer a browser view for direct
    # declarations. A mounted group's documentation remains opt-in.
    if "bindings" not in settings and "docs_url" not in settings:
        plans = [(entry, plan) for entry, plan in plans if not entry.grouped]
    routes = []
    selected = settings.get("bindings")
    if selected is not None:
        selection = {id(entry) for entry in selected}
        plans = [(entry, plan) for entry, plan in plans if id(entry) in selection]
    if not any(entry.kind in _HTTP for entry, _ in plans):
        return []
    document = _document(
        plans,
        settings.get("title") or "Hug API",
        settings.get("version") or "unversioned",
        settings,
        prefix,
        # Explicit routes outside the published group can also suppress
        # automatic HEAD. Do not document them under the GET policy.
        other_heads=(name for name, kind in paths if kind == "head"),
    )
    root = _navigation(settings, prefix, "root")
    missing = _navigation(settings, prefix, "not_found")
    if root or missing:
        handler = next(plan[0] for entry, plan in plans if entry.kind in _HTTP)
        handler.__hug_navigation__ = (
            root,
            missing,
            json.dumps(document, allow_nan=False),
        )
    for key in ("openapi_url", "docs_url", "redoc_url"):
        path = settings.get(key)
        if path is None:
            continue
        if not isinstance(path, str) or "{" in path:
            raise ValueError(
                f"Use a fixed local path for {key} or disable it with None."
            )
        _native.check_route(path, "get", None)
        for existing, existing_kind in paths:
            if _native.route_conflict(path, "docs", existing, existing_kind):
                raise ValueError(
                    f"Documentation path {path} conflicts with {existing}. Change {key}."
                )
        paths.append((path, "docs"))
        if key == "openapi_url":
            kind, data = "schema", json.dumps(document, allow_nan=False)
        else:
            from ._api_docs import render

            kind = "docs"
            schema_url = settings.get("openapi_url")
            data = render(
                document, prefix + schema_url if schema_url else None, key == "docs_url"
            )
        # Static content travels in the plan's document slot. Native handlers
        # only read this string and never call into Python.
        routes.append((kind, path, (None, key, data, []), None, None, None, None))
    return routes


def version_diff(app, before: int, after: int):
    """Compare the published operations of two explicit versions without invoking handlers."""
    from ._registry import _versions, bindings

    versions = _versions((before, after))
    doc = openapi(app)

    def collect(version):
        snapshot = {}
        for entry in bindings(app):
            if entry.version != version:
                continue
            route = entry.version_prefix + entry.version_route
            op = doc["paths"][entry.name][entry.kind].copy()
            if not entry.operation_id:
                op.pop("operationId", None)
            op.pop("x-hug-version", None)
            key = f"{entry.kind.upper()} {route}"
            if key in snapshot:
                raise ValueError(
                    f"Ambiguous version diff for {key}. Compare each mounted group separately."
                )
            snapshot[key] = op
        if not snapshot:
            raise ValueError(f"No routes for version {version}.")
        return snapshot

    left, right = map(collect, versions)
    return {
        "removed": sorted(left.keys() - right.keys()),
        "added": sorted(right.keys() - left.keys()),
        "changed": sorted(k for k in left.keys() & right.keys() if left[k] != right[k]),
    }
