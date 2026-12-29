"""Copy a local OpenAPI 3 JSON document beside this example as openapi.json."""

import json
import re
from http.client import HTTPConnection, HTTPException
from pathlib import Path
from typing import Literal
from urllib.parse import quote, urlencode

import hug

_METHODS = ("get", "put", "post", "patch", "delete", "head", "options")
_SLOT = re.compile(r"\{([^/{}]+)\}")


def _read(path):
    if not path.is_file():
        raise ValueError("Copy a local OpenAPI document here as openapi.json.")
    with path.open("rb") as source:
        raw = source.read(1_048_577)
    if len(raw) > 1_048_576:
        raise ValueError("Choose an OpenAPI JSON file up to 1 MiB.")
    document = json.loads(raw)
    if not isinstance(document, dict) or not str(document.get("openapi")).startswith(
        "3."
    ):
        raise ValueError("Choose an OpenAPI 3 JSON document.")
    paths = document.get("paths")
    if not isinstance(paths, dict):
        raise TypeError("Expected a paths object.")
    operations = {}
    for route, item in paths.items():
        if route.startswith("x-"):
            continue
        if (
            not isinstance(item, dict)
            or not route.startswith("/")
            or not route.isprintable()
            or len(route) > 256
        ):
            raise ValueError(
                "Use printable paths up to 256 characters and path item objects."
            )
        for verb in _METHODS:
            if verb not in item:
                continue
            operation = item[verb]
            if not isinstance(operation, dict):
                raise TypeError(f"Expected an operation object for {verb} {route}.")
            operations[f"{verb.upper()} {route}"] = {
                "pathParameters": item.get("parameters", []),
                "operation": operation,
            }
    if not 1 <= len(operations) <= 32:
        raise ValueError("Choose a document with 1–32 inline HTTP operations.")
    return operations


try:
    _operations = _read(Path(__file__).with_name("openapi.json"))
except (OSError, ValueError, TypeError, RecursionError) as error:
    _operations = {}
    _problem = str(error)


Operation = Literal[tuple(_operations)] if _operations else str


def _inspect(operation: Operation) -> str:
    chunks = []
    remaining = 16384
    for chunk in json.JSONEncoder(indent=2).iterencode(_operations[operation]):
        chunks.append(chunk[:remaining])
        remaining -= len(chunk)
        if remaining < 0:
            chunks.append("\n[See openapi.json for the rest]")
            break
    return "".join(chunks)


def _target(route, arguments):
    values = json.loads(arguments)
    if not isinstance(values, dict):
        raise TypeError("Use a JSON object for path and query values.")
    slots = set(_SLOT.findall(route))
    if slots - values.keys():
        raise ValueError(
            "Missing path values for " + ", ".join(sorted(slots - values.keys()))
        )
    if any(type(value) not in (str, int, float, bool) for value in values.values()):
        raise ValueError("Use strings, numbers or booleans for path and query values.")
    if route.startswith("//") or any(c in _SLOT.sub("", route) for c in "{}?#\\%"):
        raise ValueError("Only simple path templates are supported.")

    def encode(value):
        return value if isinstance(value, str) else json.dumps(value, allow_nan=False)

    def substitute(match):
        value = encode(values[match[1]])
        if not value:
            raise ValueError("Enter a nonempty path value.")
        return quote(value, safe="")

    path = _SLOT.sub(substitute, route)
    if "//" in path or any(part in (".", "..") for part in path.split("/")):
        raise ValueError("Use nonempty path segments without dot segments.")
    query = urlencode({k: encode(v) for k, v in values.items() if k not in slots})
    return quote(path, safe="/%") + ("?" + query if query else "")


def _send(
    operation: Operation,
    loopback_port: int,
    path_and_query: str = "{}",
    json_body: str = "",
    send_demo_bearer: bool = False,
) -> str:
    """Send once to the selected local test server. Never follow a redirect."""
    if operation not in _operations:
        return "No request sent. Select an operation from openapi.json."
    method, route = operation.split(" ", 1)
    if not 1 <= loopback_port <= 65535:
        return "No request sent. Enter a TCP port from 1 to 65535."
    headers = {"Accept": "application/json"}
    if send_demo_bearer:
        headers["Authorization"] = "Bearer demo"
    body = None
    try:
        target = _target(route, path_and_query)
        if json_body:
            if "requestBody" not in _operations[operation]["operation"]:
                raise ValueError("This operation declares no request body.")
            body = json.dumps(json.loads(json_body), allow_nan=False).encode()
            headers["Content-Type"] = "application/json"
    except (ValueError, TypeError, RecursionError) as error:
        return f"No request sent. {error}"
    connection = HTTPConnection("127.0.0.1", loopback_port, timeout=3)
    try:
        connection.request(method, target, body, headers)
        with connection.getresponse() as response:
            data = response.read(8193)
            preview = data[:8192].decode("utf-8", "replace")
            preview = "".join(
                c if c.isprintable() or c == "\n" else "�" for c in preview
            )
            more = "\n[Preview truncated]" if len(data) > 8192 else ""
            return f"HTTP {response.status}\n{preview}{more}"
    except (OSError, HTTPException):
        return "No complete response. Check the local server before trying again."
    finally:
        connection.close()


@hug.page("/")
def explorer():
    if not _operations:
        return hug.column(hug.heading("Cannot open openapi.json"), hug.text(_problem))
    return hug.column(
        hug.heading("Local OpenAPI explorer"),
        hug.text("Browse openapi.json offline. References stay unresolved."),
        hug.form(_inspect, key="inspect", button="Inspect offline"),
        hug.heading("Try on 127.0.0.1", level=2),
        hug.text("Select the operation and the port of a local test server."),
        hug.text('Enter path and query as one JSON object, e.g. {"sku":9}.'),
        hug.text("Send demo bearer adds Authorization: Bearer demo."),
        hug.form(_send, key="send", button="Send to loopback", destructive=True),
    )
