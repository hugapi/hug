"""Explicit operations from a trusted, local OpenAPI document."""

import base64
import json
import re
from copy import deepcopy
from typing import Any
from urllib.parse import quote, urlencode

from ._projection import compile_result


def _tagged(schemas, ref, base, resolve, seen):
    """Advertise fields from local subtypes and validate the selected subtype."""
    prefix = "#/components/schemas/"
    tag = base["discriminator"]["propertyName"]
    if "anyOf" in base or "patternProperties" in base or "additionalProperties" in base:
        return base
    union = "oneOf" in base
    if union:
        choices = _union_choices(base)
    else:
        choices = {}
        for label, target in base["discriminator"].get("mapping", {}).items():
            name = target.removeprefix(prefix)
            if name in schemas and re.fullmatch(r"[a-zA-Z0-9_.-]+", name):
                choices[label] = name
        explicit = set(choices.values())
        for name, shape in schemas.items():
            if (
                name not in explicit
                and isinstance(shape, dict)
                and any(
                    isinstance(part, dict) and part.get("$ref") == ref
                    for part in shape.get("allOf", [])
                )
            ):
                choices.setdefault(name, name)
        if not choices:
            return base
    fields = base.setdefault("properties", {})
    additions = {}
    branches = []
    hints = ["Accepted values: " + ", ".join(map(repr, choices)) + "."]
    for label, name in choices.items():
        child = resolve({"$ref": prefix + name}, seen if union else set(), False)
        if union and (
            child.get("type", "object") != "object" or "discriminator" in child
        ):
            raise ValueError("Use simple object discriminator variants")
        child.pop("discriminator", None)
        extra = []
        for key, shape in child.get("properties", {}).items():
            if key in fields or (union and key == tag):
                continue
            variants = additions.setdefault(key, [])
            if shape not in variants:
                variants.append(shape)
            if key != tag:
                extra.append(key)
        if extra:
            hints.append(f"{label!r} uses {', '.join(extra)}.")
        selector = {"properties": {tag: {"const": label}}, "required": [tag]}
        branches.append((child, selector))
    for child, selector in branches:
        others = additions.keys() - child.get("properties", {}).keys() - {tag}
        if others:
            selector["propertyNames"] = {"not": {"enum": sorted(others)}}
    for key, variants in additions.items():
        fields[key] = variants[0] if len(variants) == 1 else {"anyOf": variants}
    field = fields.setdefault(tag, {"type": "string"})
    field["description"] = " ".join(filter(None, [field.get("description"), *hints]))
    base.pop("discriminator")
    if union:
        # Distinct required tags make these alternatives disjoint. Keep the
        # member's own constraints, including any constraint on the tag.
        base.pop("oneOf")
        base["anyOf"] = []
        for child, selector in branches:
            child["type"] = "object"
            required = child.setdefault("required", [])
            if tag not in required:
                required.append(tag)
            child.setdefault("allOf", []).append(selector)
            base["anyOf"].append(child)
    else:
        base["oneOf"] = [{"allOf": [child, selector]} for child, selector in branches]
    return base


def _union_choices(base):
    """Use only the listed members, in declaration order."""
    prefix = "#/components/schemas/"
    labels = {}
    for label, target in base["discriminator"].get("mapping", {}).items():
        name = target.removeprefix(prefix)
        if name in labels:
            raise ValueError("Use one discriminator value per variant")
        labels[name] = label
    choices = {}
    for member in base["oneOf"]:
        if not isinstance(member, dict):
            raise TypeError("Use local discriminator member references")
        ref = member.get("$ref", "")
        name = ref.removeprefix(prefix)
        if (
            len(member) != 1
            or not ref.startswith(prefix)
            or not re.fullmatch(r"[a-zA-Z0-9_.-]+", name)
        ):
            raise ValueError("Use local discriminator member references")
        label = labels.pop(name, name)
        if label in choices or name in choices.values():
            raise ValueError("Use distinct discriminator variants")
        choices[label] = name
    if labels or not choices:
        raise ValueError("Map only declared discriminator variants")
    return choices


def _component(spec, ref):
    """Resolve an OpenAPI schema pointer in the supplied document only."""
    from urllib.parse import unquote

    prefix = "#/components/schemas/"
    if not ref.startswith(prefix):
        raise ValueError("Use a local schema reference")
    target = spec["components"]["schemas"]
    try:
        for token in unquote(ref[len(prefix) :], errors="strict").split("/"):
            if re.search(r"~(?![01])", token):
                raise ValueError("Invalid reference escape")
            name = token.replace("~1", "/").replace("~0", "~")
            if isinstance(target, list) and re.fullmatch(r"0|[1-9][0-9]*", name):
                target = target[int(name)]
            elif isinstance(target, dict):
                target = target[name]
            else:
                raise ValueError("Invalid reference path")
    except (IndexError, KeyError, ValueError):
        raise ValueError("Use an existing local schema reference") from None
    return target


def _body_schema(spec, schema):
    # Resolve local, acyclic components only. Preserve overlapping constraints.
    remaining = 1024
    expanding = set()

    def resolve(part, seen, expand=True):
        nonlocal remaining
        remaining -= 1
        if remaining < 0 or len(seen) > 32:
            raise ValueError("Use a simpler request schema")
        result = {}
        if "$ref" in part:
            prefix = "#/components/schemas/"
            ref = part["$ref"]
            if not ref.startswith(prefix) or ref in seen:
                raise ValueError("Use an acyclic local body schema reference")
            schemas = spec["components"]["schemas"]
            target = _component(spec, ref)
            result = resolve(target, seen | {ref}, False)
            if expand and "discriminator" in target:
                if ref in expanding:
                    raise ValueError("Use an acyclic local discriminator mapping")
                expanding.add(ref)
                result = _tagged(schemas, ref, result, resolve, seen | {ref})
                expanding.remove(ref)
        groups = [resolve(item, seen, False) for item in part.get("allOf", [])]
        groups.append({k: v for k, v in part.items() if k not in ("$ref", "allOf")})
        for group in groups:
            for key, value in group.items():
                if key == "required":
                    result[key] = list(dict.fromkeys([*result.get(key, []), *value]))
                elif key == "properties":
                    fields = result.setdefault(key, {})
                    for name, field in value.items():
                        current = resolve(field, seen)
                        if name in fields and fields[name] != current:
                            current = {"allOf": [fields[name], current]}
                        fields[name] = current
                elif key in result and result[key] != value:
                    raise ValueError(
                        "Use an explicit handler for conflicting constraints"
                    )
                elif key == "prefixItems":
                    result[key] = [
                        resolve(item, seen) if isinstance(item, dict) else item
                        for item in value
                    ]
                elif key == "items" and isinstance(value, dict):
                    result[key] = resolve(value, seen)
                else:
                    result[key] = value
        if expand and "discriminator" in result and "oneOf" in result:
            return _tagged({}, None, result, resolve, seen)
        return result

    return resolve(schema, set())


def _directional(schema, marker, removed):
    """Project declared object properties without mutating shared schemas."""

    def visit(shape, path):
        if not isinstance(shape, dict):
            return shape
        result = dict(shape)
        result.pop(marker, None)
        if "properties" in result:
            kept = {}
            excluded = []
            for key, child in shape["properties"].items():
                if isinstance(child, dict) and child.get(marker) is True:
                    excluded.append(key)
                    removed.append((*path, key))
                else:
                    kept[key] = visit(child, (*path, key))
            result["properties"] = kept
            if excluded:
                if "required" in result:
                    result["required"] = [
                        k for k in result["required"] if k not in excluded
                    ]
                if marker == "readOnly":
                    # A schema permitting other keys must still reject these.
                    deny = {"not": {"enum": excluded}}
                    if "propertyNames" in result:
                        deny = {"allOf": [result["propertyNames"], deny]}
                    result["propertyNames"] = deny
        if "items" in result:
            result["items"] = visit(shape["items"], (*path, None))
        return result

    projected = visit(schema, ())
    if _annotated(projected, marker):
        raise ValueError(f"Use an explicit handler for {marker} in complex schemas")
    return projected


def _annotated(value, marker):
    if isinstance(value, dict):
        return value.get(marker) is True or any(
            _annotated(child, marker) for child in value.values()
        )
    if isinstance(value, list):
        return any(_annotated(child, marker) for child in value)
    return False


def _request_schema(spec, schema):
    return _directional(_body_schema(spec, schema), "readOnly", [])


def _omit(value, path):
    """Apply one compiled exclusion to a decoded response owned by this request."""
    key, *rest = path
    if key is None and isinstance(value, list):
        for child in value:
            _omit(child, rest)
    elif isinstance(value, dict):
        if not rest:
            value.pop(key, None)
        elif key in value:
            _omit(value[key], rest)


def _segment(field, value):
    style = field.get("style", "simple")
    explode = field.get("explode", False)

    def atom(item):
        text = str(item).lower() if isinstance(item, bool) else str(item)
        if not text or text in (".", "..") or any(c in text for c in "/\\%"):
            raise ValueError("Expected a single path segment")
        encoded = quote(text, safe="")
        return encoded.replace(".", "%2E") if style == "label" else encoded

    key = atom(field["name"])
    if isinstance(value, dict):
        items = (
            [atom(k) + "=" + atom(v) for k, v in value.items()]
            if explode
            else [atom(x) for pair in value.items() for x in pair]
        )
    elif isinstance(value, list):
        items = [atom(x) for x in value]
    else:
        items = [atom(value)]
    if not items:
        raise ValueError("Expected a nonempty path segment")
    if style == "matrix":
        if explode:
            return "".join(
                ";" + (item if isinstance(value, dict) else key + "=" + item)
                for item in items
            )
        return ";" + key + "=" + ",".join(items)
    if style == "label":
        return "." + ("." if explode else ",").join(items)
    if style != "simple":
        raise ValueError("Use simple, matrix or label path parameters")
    return ",".join(items)


def _parameter(spec, field):
    if "$ref" in field:
        ref = field["$ref"]
        if len(field) != 1 or not re.fullmatch(
            r"#/components/parameters/[A-Za-z0-9_.-]+", ref
        ):
            raise ValueError("Expected one local parameter reference")
        field = spec["components"]["parameters"][ref.rsplit("/", 1)[1]]
    if "content" not in field:
        if "schema" in field:
            schema = field["schema"]
            if (
                field.get("in") == "query"
                and isinstance(schema, dict)
                and set(schema) == {"anyOf"}
                and len(schema["anyOf"]) == 1
                and isinstance(schema["anyOf"][0], dict)
            ):
                schema = schema["anyOf"][0]
            return {**field, "schema": _request_schema(spec, schema)}
        return field
    if field.get("in") != "query" or len(field["content"]) != 1 or "schema" in field:
        raise ValueError("Select one media type for a query parameter")
    ((media, definition),) = field["content"].items()
    mime = media.partition(";")[0].strip().lower()
    schema = _request_schema(spec, definition.get("schema", {}))
    if mime == "text/plain":
        schema = {"allOf": [schema, {"type": "string"}]}
    elif mime != "application/json" and not mime.endswith("+json"):
        raise ValueError("Use a JSON or plain text query value")
    if (
        spec.get("openapi", "").startswith("3.0.")
        and schema.get("nullable") is True
        and "type" in schema
    ):
        schema = {"anyOf": [schema, {"type": "null"}]}
    return {**field, "schema": schema}


def _query(field, value):
    """Serialize the declared query parameter into ordered name/value pairs."""
    name = field["name"]
    if "content" in field:
        mime = next(iter(field["content"])).partition(";")[0].strip().lower()
        if mime != "text/plain":
            value = json.dumps(value, allow_nan=False)
        return [(name, value)]
    style = field.get("style", "form")
    explode = field.get("explode", style == "form")

    def atom(item):
        if isinstance(item, (dict, list)):
            raise TypeError("Use a flat query parameter")
        if item is None:
            return ""
        return str(item).lower() if isinstance(item, bool) else str(item)

    if isinstance(value, dict):
        allowed = field["schema"].get("properties", {})
        if (explode or style != "form") and value.keys() - allowed.keys():
            raise ValueError("Declare every query object property")
        if style == "deepObject":
            return [(f"{name}[{key}]", atom(item)) for key, item in value.items()]
        if explode:
            return [(key, atom(item)) for key, item in value.items()]
        value = [item for pair in value.items() for item in pair]
    if isinstance(value, list):
        if explode:
            return [(name, atom(item)) for item in value]
        separator = {"form": ",", "spaceDelimited": " ", "pipeDelimited": "|"}.get(
            style
        )
        if separator is None:
            raise ValueError("Unsupported array query style")
        return [(name, separator.join(map(atom, value)))]
    return [(name, atom(value))]


def _form(media, payload):
    """Send primitive arrays as repeated fields and nested structures as JSON."""
    pairs = []
    for key, value in payload.items():
        if (
            key in media.get("encoding", {})
            or isinstance(value, dict)
            or isinstance(value, list)
            and any(isinstance(item, (dict, list)) for item in value)
        ):
            values = [json.dumps(value, allow_nan=False, ensure_ascii=False)]
        else:
            values = value if isinstance(value, list) else [value]
        for item in values:
            if item is None or isinstance(item, bool):
                item = json.dumps(item)
            pairs.append((key, item))
    return urlencode(pairs).encode("ascii")


def _parts(media, values):
    """Encode declared JSON objects separately from ordinary text fields."""
    parts = []
    fields = media["schema"].get("properties", {})
    for key, value in values.items():
        options = media.get("encoding", {}).get(key, {})
        content_type = options.get("contentType")
        items = fields.get(key, {}).get("items", {})
        objects = isinstance(value, list) and (
            all(isinstance(item, dict) for item in value)
            if value
            else isinstance(items, dict) and items.get("type") == "object"
        )
        if (isinstance(value, dict) or objects) and (
            content_type is None
            or re.fullmatch(
                r"application/(?:[a-zA-Z0-9._-]+\+)?json", content_type, re.IGNORECASE
            )
        ):
            for item in value if objects and value else [value]:
                data = json.dumps(item, allow_nan=False)
                parts.append((key, (None, data, content_type or "application/json")))
            continue
        # Header declarations never supply values. Preserve custom encodings
        # as one text part, including empty and non-string arrays.
        if (
            isinstance(value, list)
            and value
            and all(isinstance(item, str) for item in value)
            and not options.get("headers")
            and options.get("explode", True)
            and options.get("style", "form") == "form"
            and content_type in (None, "text/plain")
        ):
            parts.extend((key, (None, item)) for item in value)
        else:
            data = json.dumps(value) if isinstance(value, bool) else str(value)
            parts.append((key, (None, data)))
    return parts


def _definition(ref):
    from urllib.parse import unquote

    token = unquote(ref.removeprefix("#/$defs/"), errors="strict")
    if "/" in token:
        raise ValueError("Use a direct definition reference")
    return token.replace("~1", "/").replace("~0", "~")


def inline_schema(schema, spec=None):
    """Expand acyclic local definitions without touching data literals."""

    def inline(part, root, budget, depth=0):
        budget[0] -= 1
        if depth > 32 or budget[0] < 0:
            raise ValueError("Use a smaller, acyclic JSON schema")
        if isinstance(part, bool):
            return part
        if "$id" in part:
            root = part
        result = {}
        for key, value in part.items():
            if key == "$ref":
                if spec is not None and value.startswith("#/components/schemas/"):
                    target = _component(spec, value)
                    target_root = target
                elif value.startswith("#/$defs/"):
                    target = root["$defs"][_definition(value)]
                    target_root = root
                else:
                    raise ValueError("Use local response schema references")
                resolved = inline(target, target_root, budget, depth + 1)
                if set(part) - {"$ref", "$defs"}:
                    raise ValueError("Use allOf for response reference constraints")
                return resolved
            if key in ("$defs", "$id"):
                continue
            if key in ("properties", "patternProperties", "dependentSchemas"):
                value = {
                    k: inline(v, root, budget, depth + 1) for k, v in value.items()
                }
            elif key in ("anyOf", "allOf", "oneOf", "prefixItems"):
                value = [inline(v, root, budget, depth + 1) for v in value]
            elif key in (
                "items",
                "additionalProperties",
                "contains",
                "not",
                "if",
                "then",
                "else",
                "propertyNames",
                "unevaluatedProperties",
                "unevaluatedItems",
            ):
                value = inline(value, root, budget, depth + 1)
            elif key in ("$dynamicRef", "$recursiveRef", "$schema"):
                raise ValueError("Use a local JSON response schema")
            result[key] = value
        return result

    return inline(schema, schema, [1024])


def _walk(shape, change):
    """Rewrite each nested schema, leaving examples and other data alone."""
    if not isinstance(shape, dict):
        return shape
    result = {}
    for key, value in shape.items():
        if key in ("properties", "patternProperties") and isinstance(value, dict):
            value = {name: _walk(child, change) for name, child in value.items()}
        elif key in ("anyOf", "allOf", "oneOf", "prefixItems"):
            value = [_walk(child, change) for child in value]
        elif key in ("items", "additionalProperties", "not"):
            value = _walk(value, change)
        result[key] = value
    return change(result)


def _modern(shape):
    """Say what an OpenAPI 3.0 keyword means in current JSON Schema."""
    for exclusive, limit in (
        ("exclusiveMinimum", "minimum"),
        ("exclusiveMaximum", "maximum"),
    ):
        if (
            type(shape.get(exclusive)) is bool
            and shape.pop(exclusive)
            and limit in shape
        ):
            shape[exclusive] = shape.pop(limit)
    if shape.pop("nullable", False) is not True:
        return shape
    if type(shape.get("type")) is str and not shape.keys() & {
        "enum",
        "allOf",
        "anyOf",
        "oneOf",
        "not",
    }:
        return {**shape, "type": [shape["type"], "null"]}
    return {"anyOf": [shape, {"type": "null"}]}


def _without_private(shape):
    """Underscore fields never leave Hug, so never promise them."""
    if "properties" in shape:
        shape["properties"] = {
            k: v for k, v in shape["properties"].items() if not k.startswith("_")
        }
    if "required" in shape:
        shape["required"] = [k for k in shape["required"] if not k.startswith("_")]
    return shape


def _response_contract(spec, route, validate):
    """Plan successful JSON replies separately from input and error schemas."""
    from jsonschema import Draft202012Validator

    schemas = []
    exclusions = {}
    incomplete = False
    for status, response in sorted(
        route.get("responses", {}).items(), key=lambda item: str(item[0])
    ):
        if not re.fullmatch(r"2[0-9]{2}|2XX", str(status)):
            continue
        media = response.get("content", {})
        if len(media) != 1:
            incomplete = True
            continue
        ((kind, definition),) = media.items()
        if (
            not (kind == "application/json" or kind.endswith("+json"))
            or "schema" not in definition
        ):
            incomplete = True
            continue
        schema = definition["schema"]
        if not isinstance(schema, dict) or not schema:
            incomplete = True
            continue
        resolved = inline_schema(schema, spec)
        paths = []
        resolved = _directional(resolved, "writeOnly", paths)
        exclusions[str(status)] = paths
        if str(spec["openapi"]).startswith("3.0."):
            resolved = _walk(resolved, _modern)
        resolved = _walk(resolved, _without_private)
        Draft202012Validator.check_schema(resolved)
        if resolved.get("format") == "binary":
            incomplete = True
        else:
            schemas.append(resolved)
    if not any(exclusions.values()):
        exclusions.clear()
    if incomplete or not schemas:
        if exclusions:
            raise ValueError("Use explicit JSON responses for writeOnly properties")
        return None, False, {}

    def wrap(shape):
        return {
            "type": "object",
            "properties": {"result": shape},
            "required": ["result"],
        }

    def members(shape):
        if not isinstance(shape, dict):
            raise TypeError("Use typed JSON response branches")
        if set(shape) == {"anyOf"}:
            for child in shape["anyOf"]:
                yield from members(child)
        else:
            yield shape

    def alternatives(shape):
        parts = list(members(shape))
        if wrapped:
            yield shape
            return
        if all(part.get("type") == "object" for part in parts):
            # The client uses individual object fields to hydrate records.
            yield from parts
            return
        kinds = [part.get("type") for part in parts]
        if any(k == "object" or isinstance(k, list) and "object" in k for k in kinds):
            # The outer object constraint selects direct objects. A wrapped
            # branch may only carry a non-object from the same union.
            yield shape
            yield {**wrap(shape), "not": {"properties": {"result": {"type": "object"}}}}
        else:
            yield wrap(shape)

    # The primary response determines the envelope for every success.
    wrapped = schemas[0].get("type") != "object"
    if not validate:
        contract = {"type": "object", "additionalProperties": True}
    else:
        branches = (branch for shape in schemas for branch in alternatives(shape))
        choices = list({json.dumps(s, sort_keys=True): s for s in branches}.values())
        if wrapped:
            contract = wrap(choices[0] if len(choices) == 1 else {"anyOf": choices})
        else:
            contract = (
                choices[0]
                if len(choices) == 1
                else {"type": "object", "anyOf": choices}
            )
    if wrapped:
        contract = {**contract, "x-fastmcp-wrap-result": True}
    return contract, wrapped, exclusions


def _binary_reply(app, name, response):
    """Keep binary bytes intact without exposing the upstream address."""
    mime = response.headers.get("content-type", "").partition(";")[0].strip().lower()
    if (
        not response.content
        or mime.startswith("text/")
        or "json" in mime
        or mime.endswith("xml")
    ):
        return None
    image = mime.startswith("image/")
    if not image and mime not in (
        "application/zip",
        "application/pdf",
        "application/gzip",
    ):
        try:
            response.content.decode("utf-8")
        except UnicodeDecodeError:
            pass
        else:
            if b"\x00" not in response.content:
                return None
    encoded = base64.b64encode(response.content).decode("ascii")
    if image:
        return app.Result([{"type": "image", "mimeType": mime, "data": encoded}])
    return app.Result(
        [
            {
                "type": "resource",
                "resource": {
                    "uri": "resource://openapi/" + quote(name, safe=""),
                    "mimeType": mime or "application/octet-stream",
                    "blob": encoded,
                },
            }
        ]
    )


def _register(app, spec, client, name, validate_output):
    from jsonschema import Draft202012Validator
    from referencing import Registry

    by_path = " " in name
    matches = [
        (path, method, route, item)
        for path, item in spec["paths"].items()
        for method, route in item.items()
        if method in ("get", "post", "put", "patch", "delete")
        and (
            route.get("operationId") == name
            or (by_path and f"{method.upper()} {path}" == name)
        )
    ]
    if len(matches) != 1:
        raise ValueError("Select a unique operationId or METHOD /path")
    path, method, route, item = matches[0]
    if not re.fullmatch(r"/(?!/)[\w/{}.~-]*", path) or set(path.split("/")) & {
        ".",
        "..",
    }:
        raise ValueError("Use a relative API path")
    if by_path:
        if name != f"{method.upper()} {path}":
            raise ValueError("Use METHOD /path or an operationId without spaces")
        name = method.upper() + "_" + re.sub("[^A-Za-z0-9]+", "_", path).strip("_")
    params = {}
    required = []
    properties = {}
    for field in [*item.get("parameters", []), *route.get("parameters", [])]:
        field = _parameter(spec, field)
        key = field["name"]
        location = field["in"]
        if location in ("header", "cookie"):
            # Callers never choose headers. The application's client may.
            if field.get("required") and not (
                location == "header" and key in client.headers
            ):
                raise ValueError(
                    f"Set the required {location} {key} on the client or wrap this operation in a tool"
                )
            continue
        if location not in ("query", "path"):
            raise ValueError("Unsupported parameter location")
        if key in params or "schema" not in field:
            raise ValueError("Use distinct parameter names with schemas")
        params[key] = field
        properties[key] = field["schema"]
        if field.get("description") and not properties[key].get("description"):
            properties[key] = {**properties[key], "description": field["description"]}
        if field.get("required") or location == "path":
            required.append(key)
    if {k for k, v in params.items() if v["in"] == "path"} != set(
        re.findall(r"\{([^{}]+)\}", path)
    ):
        raise ValueError("Declare all path parameters")
    body = route.get("requestBody")
    key_body = None
    media_type = ""
    if body:
        if len(body["content"]) != 1:
            raise ValueError("Select one request media type")
        ((media_type, media),) = body["content"].items()
        mime = media_type.partition(";")[0].strip().lower()
        if mime not in (
            "application/json",
            "text/plain",
            "multipart/form-data",
            "application/x-www-form-urlencoded",
        ) and not mime.endswith("+json"):
            raise ValueError("Use JSON, plain text, URL-encoded or multipart form data")
        if mime == "multipart/form-data":
            for options in media.get("encoding", {}).values():
                for header in options.get("headers", {}).values():
                    if (
                        not isinstance(header, dict)
                        or header.get("required", False) is not False
                        or "$ref" in header
                        or "content" in header
                        or "default" in header.get("schema", {})
                    ):
                        raise ValueError(
                            "Use an explicit handler for multipart header values"
                        )
        source = media["schema"]
        target = (
            _component(spec, source["$ref"])
            if "$ref" in source and len(source) > 1
            else {}
        )
        if (
            mime != "multipart/form-data"
            and isinstance(target, dict)
            and {"oneOf", "anyOf", "patternProperties", "additionalProperties"}
            & target.keys()
            and "discriminator" not in target
        ):
            # Keep the reference and siblings as separate constraints. Flattening
            # can discard branch fields or reopen a closed referenced object.
            sibling = {k: v for k, v in source.items() if k != "$ref"}
            shape = _directional(
                inline_schema({"allOf": [{"$ref": source["$ref"]}, sibling]}, spec),
                "readOnly",
                [],
            )
        else:
            if mime == "application/x-www-form-urlencoded":
                source = inline_schema(source, spec)
            shape = _request_schema(spec, source)
        if mime == "text/plain" and (
            shape.get("type") != "string"
            or shape.get("format") == "binary"
            or shape.get("properties")
            or not re.fullmatch(
                r'text/plain(?:;\s*charset=(?:utf-8|"utf-8"))?',
                media_type,
                re.IGNORECASE,
            )
        ):
            raise ValueError("Use a UTF-8 string for plain text bodies")
        if mime == "application/x-www-form-urlencoded" and (
            shape.get("type") != "object"
            or any(
                options != {"contentType": "application/json"}
                for options in media.get("encoding", {}).values()
            )
        ):
            raise ValueError("Use an object form with default or JSON field encoding")
        if mime == "multipart/form-data":
            if shape.get("type", "object") != "object":
                raise ValueError("Use an object schema for multipart form data")
            media = {**media, "schema": shape}
        elif mime.endswith("json") and str(spec["openapi"]).startswith("3.0."):
            shape = _walk(shape, _modern)
        Draft202012Validator.check_schema(shape)
        validate_body = Draft202012Validator(shape, registry=Registry())
        fields = shape.get("properties")
        if not fields:
            key_body = shape.get("title", "body").lower()
            fields = {key_body: shape}
        # Keep body field names intact. Aliases apply only to public arguments.
        for key in tuple(params):
            if key not in fields:
                continue
            alias = f"{key}__{params[key]['in']}"
            if alias in params or alias in fields:
                raise ValueError("Choose distinct names for body and parameters")
            params[alias] = params.pop(key)
            parameter = properties.pop(key)
            location = params[alias]["in"].capitalize()
            description = parameter.get("description", "")
            properties[alias] = {
                **parameter,
                "description": f"{description} ({location} parameter)".strip(),
            }
            if key in required:
                required[required.index(key)] = alias
        properties.update(fields)
        if body.get("required"):
            required.extend([key_body] if key_body else shape.get("required", []))
    schema = deepcopy(
        {
            "type": "object",
            "additionalProperties": False,
            "properties": properties,
            "required": required,
        }
    )
    if body and not params and body.get("required") and not key_body:
        for keyword in ("oneOf", "anyOf"):
            if keyword in shape:
                schema[keyword] = deepcopy(shape[keyword])
    Draft202012Validator.check_schema(schema)
    validate = Draft202012Validator(schema, registry=Registry())
    project = compile_result(Any)
    contract, wrap, exclusions = _response_contract(spec, route, validate_output)
    declared = (
        Draft202012Validator(contract, registry=Registry())
        if contract is not None and validate_output
        else None
    )

    def checked(result):
        if declared and not declared.is_valid(result.structured_content):
            raise app.Error(
                "Upstream response does not match its schema. Check the outcome before retrying."
            )
        return result

    def convert(values):
        issue = next(validate.iter_errors(values), None)
        if issue is not None:
            if issue.path and issue.path[0] in params:
                from ._mcp_inputs import _PrimitiveError

                raise _PrimitiveError(f"Invalid operation argument: {issue.path[0]}")
            raise ValueError("Invalid operation arguments")
        return {"arguments": values}

    async def request(arguments: dict[str, Any]) -> app.Result:
        url = path
        query = []
        headers = {}
        for key in list(arguments):
            if key not in params:
                continue
            value = arguments.pop(key)
            field = params[key]
            if field["in"] == "path":
                url = url.replace("{" + field["name"] + "}", _segment(field, value))
            else:
                try:
                    query.extend(_query(field, value))
                except (ValueError, TypeError):
                    raise app.Error(
                        f"Expected flat query values with declared property names for {key}"
                    ) from None
        kwargs = {}
        if body and (arguments or body.get("required")):
            payload = arguments[key_body] if key_body else arguments
            if not validate_body.is_valid(payload):
                raise app.Error("Invalid request body")
            if mime == "multipart/form-data":
                kwargs["files"] = _parts(media, payload)
            else:
                headers["content-type"] = media_type
                if mime == "text/plain":
                    kwargs["content"] = payload.encode("utf-8")
                elif mime == "application/x-www-form-urlencoded":
                    kwargs["content"] = _form(media, payload)
                else:
                    kwargs["content"] = json.dumps(
                        payload, allow_nan=False, ensure_ascii=False
                    ).encode()

        async def send(context):
            if headers:
                kwargs["headers"] = headers
            return await client.request(
                method.upper(), url, params=query, follow_redirects=False, **kwargs
            )

        response = await app.with_context(send)
        if not 200 <= response.status_code < 300:
            raise app.Error(
                f"Upstream returned HTTP {response.status_code}. Check the outcome before retrying."
            )
        status = str(response.status_code)
        if exclusions and status not in exclusions and "2XX" not in exclusions:
            raise app.Error("Expected a declared response status")
        paths = exclusions.get(status, exclusions.get("2XX", ()))
        if (
            not paths
            and contract is None
            and not response.content.lstrip().startswith((b"{", b"["))
        ):
            binary = _binary_reply(app, name, response)
            if binary is not None:
                return binary
        text = response.text
        try:
            value = json.loads(text)
        except ValueError:
            if paths:
                raise app.Error("Expected a JSON response") from None
            return checked(app.Result(text))
        for path_to_omit in paths:
            _omit(value, path_to_omit)
        if (
            contract is not None
            or isinstance(value, (dict, list))
            or "json" in response.headers.get("content-type", "").lower()
        ):
            public = project(value)
            wrapped = wrap or not isinstance(public, dict)
            return checked(
                app.Result(
                    json.dumps(public, ensure_ascii=False, separators=(",", ":")),
                    {"result": public} if wrapped else public,
                    {"fastmcp": {"wrap_result": True}}
                    if wrapped and contract is None
                    else None,
                )
            )
        return checked(app.Result(text))

    app.tool(
        request,
        name=name,
        description=route.get("description")
        or route.get("summary")
        or f"Executes {method.upper()} {path}",
        tags=route.get("tags") or (),
    )
    app._operations[request] = (schema, convert, contract)


def selected(cls, spec, client, operations, validate_output):
    if type(validate_output) is not bool:
        raise TypeError("Set validate_output to True or False")
    if not operations:
        raise ValueError("Name the public operations explicitly")
    if not str(spec.get("openapi", "")).startswith(("3.0.", "3.1.")):
        raise ValueError("Use an OpenAPI 3.0 or 3.1 document")
    app = cls(spec.get("info", {}).get("title", "hug"))
    for name in operations:
        if not isinstance(name, str) or not name:
            raise ValueError("Name the public operations explicitly")
        _register(app, deepcopy(spec), client, name, validate_output)
    return app
