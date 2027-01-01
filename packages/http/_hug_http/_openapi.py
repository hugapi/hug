"""Describe routes as OpenAPI 3.1, in the words that hug-dev uses."""

from typing import Any

from hug._json_schema import entries, entry, result

from ._routes import AGREED, BODY, EMPTY, SIZE, UNSAFE

_ERRORS = {
    "type": "object",
    "required": ["errors"],
    "properties": {
        "errors": {
            "type": "array",
            "items": {
                "type": "object",
                "required": ["source", "field", "code", "message"],
                "properties": {
                    name: {"type": "string"}
                    for name in ("source", "field", "code", "message")
                },
            },
        }
    },
}
_OUTCOMES = {
    "403": "Access denied",
    "413": "Request body too large",
    "415": "Expected application/json",
    "500": "Operation failed",
    "503": "Capacity exhausted or operation explicitly declined before effects",
}


def document(group, operations):
    title = group._settings.get("title") or "Hug"
    paths = {}
    for operation in operations:
        paths.setdefault(operation.path, {})[operation.method] = _operation(operation)
    return {
        "openapi": "3.1.0",
        "info": {"title": title, "version": group.version or "1.0"},
        "paths": paths,
    }


def _operation(operation):
    given, method = operation.settings, operation.method
    prose = operation.prepared.description["text"]
    found = {
        "description": given.get("description") or prose,
        "operationId": given.get("operation_id") or _identity(operation),
    }
    if given.get("summary"):
        found["summary"] = given["summary"]
    if operation.entry.tags:
        found["tags"] = list(operation.entry.tags)
    if given.get("deprecated"):
        found["deprecated"] = True
    inside = {n: i for n, i in operation.inputs.items() if n not in operation.names}
    parameters = [
        {
            "in": "path",
            "name": name,
            "required": True,
            "schema": _inside(operation.inputs[name]),
        }
        for name in operation.names
    ]
    takes_body = method in BODY
    if not takes_body:
        parameters += [_query(name, item) for name, item in inside.items()]
    if operation.confirm:
        parameters.append(
            {
                "in": "header",
                "name": AGREED,
                "required": True,
                "description": f"Send yes once a person agreed: {operation.confirm}",
                "schema": {"type": "string", "enum": ["yes"]},
            }
        )
    if parameters or not takes_body:
        found["parameters"] = parameters
    if takes_body and inside:
        schema = entries(inside, operation.whole)
        found["requestBody"] = {
            "required": True,
            "content": {"application/json": {"schema": schema}},
        }
        if operation.whole:
            found["requestBody"]["x-hug-parameter"] = operation.whole
        if operation.limit != SIZE:
            found["requestBody"]["x-hug-max-body-size"] = operation.limit
    if operation.action:
        found["x-hug-action"] = operation.action["kind"]
    found["responses"] = _responses(operation, takes_body)
    return found


def _identity(operation):
    words = [part.strip("{}") for part in operation.parts if part]
    text = "_".join([operation.method, *words])
    return "".join(c if c.isalnum() or c == "_" else "_" for c in text)


def _inside(item):
    """Text in a path. The router refuses what could change the path."""
    found = entry(item)
    if item["kind"] == "str" and not item.get("choices"):
        found["minLength"] = max(1, found.get("minLength", 1))
        found["not"] = {"pattern": UNSAFE}
    return found


def _query(name, item):
    schema = entry(item | {"nullable": False})  # A query has no word for null.
    if "default" in schema and schema["default"] in (None, []):
        shown = "null" if schema.pop("default") is None else "[]"
        schema["description"] = " ".join(
            filter(
                None,
                (
                    schema.get("description"),
                    f"Omit this parameter to use the default ({shown}).",
                ),
            )
        )
    found = {
        "in": "query",
        "name": name,
        "required": item["required"],
        "schema": schema,
    }
    if item.get("many"):
        found |= {"explode": True, "style": "form"}
        found["schema"]["minItems"] = 1
    return found


def _responses(operation, takes_body):
    named = bool(operation.names)
    if takes_body:
        if operation.whole:
            wrong = "Invalid JSON body or arguments"
        elif named:
            wrong = "Invalid path arguments or JSON object"
        else:
            wrong = "Invalid JSON object or arguments"
    else:
        wrong = f"Invalid {'path or ' if named else ''}query arguments"
    content = {"application/json": {"schema": _ERRORS}}
    found = {"400": {"description": wrong, "content": content}}
    if operation.invalid != 400:
        text = "Validation Error"
        found[str(operation.invalid)] = {"description": text, "content": content}
    for status, text in _OUTCOMES.items():
        if status != "415" or takes_body:
            found[status] = {"description": text}
    if takes_body and operation.limit != SIZE:
        text = f"Request body exceeds {operation.limit} bytes."
        found["413"] = {"description": text}
    if operation.confirm:
        found["428"] = {
            "description": "A person has to agree first",
            "content": content,
        }
    text = operation.prepared.description.get("return_description")
    done = {"description": text or "Function result"}
    if operation.status not in EMPTY:
        schema = result(operation.hint, converters=operation.converters)
        if text:
            schema["description"] = text
        done["content"] = {"application/json": {"schema": schema}}
        if operation.output:
            done["content"] = {}
        if operation.output or operation.human or operation.hint is Any:
            done["content"]["text/plain"] = {"schema": {"type": "string"}}
    found[str(operation.status)] = done
    if operation.method == "head":  # An answer to HEAD has no body.
        found = {k: {"description": v["description"]} for k, v in found.items()}
    return found
