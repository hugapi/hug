"""Request body declarations and compatibility decoders."""

from contextlib import contextmanager
from typing import BinaryIO
from urllib.parse import parse_qsl


class UploadFile:
    """A request-scoped binary file. Treat filename and content_type as untrusted."""

    def __init__(
        self, filename: str, content_type: str | None, file: BinaryIO, size: int
    ):
        self.filename = filename
        self.content_type = content_type
        self.file = file
        self.size = size

    def read(self, size: int = -1) -> bytes:
        return self.file.read(size)

    def seek(self, offset: int, whence: int = 0) -> int:
        return self.file.seek(offset, whence)

    def close(self) -> None:
        self.file.close()


@contextmanager
def _spool(filename, content_type, data):
    from tempfile import SpooledTemporaryFile

    threshold = 32 * 1024
    with SpooledTemporaryFile(max_size=threshold, mode="w+b") as file:
        size = len(data)
        if size > threshold:
            file.rollover()
        file.write(data)
        del data
        file.seek(0)
        yield UploadFile(filename, content_type, file, size)


def infer_locations(fields, locations, path):
    """A lone record consumes the document. Ordinary fields stay name-bound."""
    if any(source in ("body", "embedded", "form") for source, _ in locations.values()):
        return
    roots = set()
    records = set()
    for key, kind, *_ in fields:
        root = key.partition(".")[0]
        if root in locations or key in locations or "{" + root + "}" in path:
            continue
        roots.add(root)
        if "." in key or kind == "model":
            records.add(root)
    if len(roots) == 1 and roots == records:
        locations[roots.pop()] = ("body", "")


def _plan(signature, entry, bridge):
    """Select the native wire parser before compiling the scalar field plan."""
    from types import UnionType
    from typing import Union, get_args, get_origin

    fields = {}
    params = []
    for name, param in signature.parameters.items():
        annotation = param.annotation
        members = get_args(annotation)
        optional = (
            get_origin(annotation) in (UnionType, Union)
            and len(members) == 2
            and type(None) in members
        )
        if optional:
            annotation = next(t for t in members if t is not type(None))
        if annotation is UploadFile:
            mode = "file"
        elif get_origin(annotation) is list and get_args(annotation) == (UploadFile,):
            mode = "files"
        elif name == "body" and annotation is bytes:
            mode = "raw"
        elif annotation is bytes:
            mode = "bytes"
        elif get_origin(annotation) is list and get_args(annotation) == (bytes,):
            mode = "byte_list"
        elif name == "body" and annotation is upload:
            mode = "mapping"
        elif name == "body" and entry.kind == "post" and annotation is param.empty:
            if getattr(bridge, "legacy_http", False):
                if "{" in entry.name or len(signature.parameters) != 1:
                    raise ValueError(
                        "Use a single untyped body on a fixed POST path or annotate hug.input_format.upload."
                    )
                bridge.documents.add(entry.name)
                fields[name] = "legacy"
                params.append(param.replace(annotation=_legacy_body))
                continue
            mode = "document"
        else:
            params.append(param)
            continue
        if (
            name.startswith("_")
            or name in entry.inputs
            or "{" + name + "}" in entry.name
        ):
            raise ValueError(f"{name}: use a public body field outside the path.")
        if name in entry.defaults or (
            param.default is not param.empty
            and not (optional and param.default is None)
        ):
            raise ValueError(
                f"{name}: make the upload required or use a nullable field with default None."
            )
        fields[name] = mode
        # Rust validates presence and location using text markers, then replaces
        # those markers with binary values before calling Python.
        params.append(param.replace(annotation=str | None if optional else str))
    if not fields:
        return signature, fields
    whole = fields.get("body") in ("raw", "mapping", "legacy", "document")
    for param in params:
        name = param.name
        if name.startswith("_") or "{" + name + "}" in entry.name:
            continue
        if entry.inputs.get(name) == ("body", ""):
            raise ValueError("Choose either a JSON body or uploaded files.")
        if whole and name != "body" and name not in entry.inputs:
            raise ValueError(
                f"{name}: body consumes the whole request. Choose a path, query, header or cookie input."
            )
    return signature.replace(parameters=params), fields


def _bind(handler, fields, plan, *, scoped):
    """Open files after authorization and provider acquisition."""
    if fields and any(
        "." in name or kind in ("records", "model", "models", "json_value")
        for name, kind, *_ in plan
    ):
        raise ValueError("Use scalar or repeated text fields alongside uploaded files.")

    files = {
        name: mode
        for name, mode in fields.items()
        if mode in ("file", "files", "bytes", "byte_list")
    }
    if not files:
        return handler, None

    def prepare(cleanup, kwargs):
        for name, mode in files.items():
            parts = kwargs.get(name)
            if parts is None:
                continue
            if mode in ("bytes", "byte_list"):
                kwargs[name] = (
                    parts[0][2] if mode == "bytes" else [part[2] for part in parts]
                )
                continue
            uploads = [cleanup.enter_context(_spool(*part)) for part in parts]
            # Release the temporary byte buffers before application code.
            parts.clear()
            kwargs[name] = uploads if mode == "files" else uploads[0]

    if scoped:
        from ._async import run_blocking

        async def invoke(cleanup, /, **kwargs):
            await run_blocking(prepare, cleanup, kwargs)
            return await handler(**kwargs)
    else:

        def invoke(cleanup, /, **kwargs):
            prepare(cleanup, kwargs)
            return handler(**kwargs)

    return invoke, _upload_scope


def _upload_scope(handler):
    from contextlib import ExitStack
    from functools import wraps

    @wraps(handler)
    def dispatch(*args, **kwargs):
        # Pass ownership through the private callback context. Keep all files
        # open until the providers and request guards have finished unwinding.
        with ExitStack() as cleanup:
            return handler(*args, cleanup, **kwargs)

    return dispatch


def describe_body(op, entry, handler):
    """Replace native presence markers with the actual HTTP wire schema."""
    if "requestBody" not in op:
        return
    request = op["requestBody"]
    fields = getattr(handler, "__hug_body__", {})
    if entry.max_body_size != 65536 or fields:
        request["x-hug-max-body-size"] = entry.max_body_size
        op["responses"]["413"] = {
            "description": f"Request body exceeds {entry.max_body_size} bytes."
        }
    if not fields:
        return
    binary = {"type": "string", "format": "binary"}
    mode = fields.get("body")
    if mode == "raw":
        request["content"] = {"application/octet-stream": {"schema": binary}}
        op["responses"].pop("415", None)
        return
    content = request["content"]
    if mode in ("mapping", "legacy", "document"):
        schema = {
            "type": "object",
            "additionalProperties": True,
            "description": "One text or binary file part per field name.",
            "maxProperties": 32,
        }
    else:
        schema = content["application/json"]["schema"]
        for name, kind in fields.items():
            schema["properties"][name] = (
                {"type": "array", "items": binary, "maxItems": 32}
                if kind in ("files", "byte_list")
                else binary
            )
        schema["description"] = (
            "At most 32 parts in total. Each file or repeated value consumes one part."
        )
        schema["x-hug-max-parts"] = 32
        if len(schema["required"]) > 32:
            raise ValueError("Too many required multipart fields.")
        for key, node in schema["properties"].items():
            if node.get("type") == "array":
                node["maxItems"] = min(
                    node.get("maxItems", 32), 32 - len(set(schema["required"]) - {key})
                )
                if key in schema["required"]:
                    node["minItems"] = 1
                if node["maxItems"] < node.get("minItems", 0):
                    raise ValueError("Too many required multipart fields.")
    if mode in ("legacy", "document"):
        content["application/json"] = {"schema": {}}
    else:
        content.clear()
    if mode == "document":
        content["application/x-www-form-urlencoded"] = {
            "schema": {
                "type": "object",
                "additionalProperties": {"type": "string"},
                "maxProperties": 64,
            }
        }
    content["multipart/form-data"] = {"schema": schema}
    op["responses"]["415"] = {"description": "Unsupported request content type."}
    op["responses"]["400"]["description"] = "Invalid request body or arguments."


def form(data):
    pairs = parse_qsl(
        data.decode(),
        keep_blank_values=True,
        strict_parsing=True,
        max_num_fields=64,
        errors="strict",
    )
    if len(dict(pairs)) != len(pairs):
        raise ValueError("Duplicate form field.")
    return dict(pairs)


def multipart(data, content_type):
    from email.parser import BytesParser
    from email.policy import default

    if len(data) > 65536 or len(content_type) > 256 or not content_type.isprintable():
        raise ValueError("Invalid multipart size.")
    message = BytesParser(policy=default).parsebytes(
        b"Content-Type: " + content_type.encode("ascii") + b"\r\n\r\n" + data
    )
    if message.defects or not message.is_multipart():
        raise ValueError("Invalid multipart message.")
    result = {}
    for item in message.iter_parts():
        key = item.get_param("name", header="content-disposition")
        if (
            item.defects
            or item.is_multipart()
            or item.get_content_disposition() != "form-data"
            or not key
            or key in result
            or len(result) >= 32
            or item.get("Content-Transfer-Encoding")
        ):
            raise ValueError("Invalid multipart field.")
        value = item.get_payload(decode=True)
        result[key] = value if item.get_filename() is not None else value.decode()
    return result


def upload(value, *, context=None):
    """Declare a multipart field mapping as body: hug.input_format.upload."""
    import base64
    import json

    fields = json.loads(value)
    if not isinstance(fields, dict) or len(fields) > 32:
        raise ValueError("Expected multipart fields.")
    return {
        k: base64.b64decode(v["bytes"], validate=True) if isinstance(v, dict) else v
        for k, v in fields.items()
    }


upload.__hug_codec__ = True


def _legacy_body(value, *, context=None):
    """Unwrap a JSON document or decode the existing multipart representation."""
    import json

    if isinstance(value, dict):
        return value
    if value.startswith("json:"):
        return json.loads(value[5:])
    return upload(value)


_legacy_body.__hug_codec__ = True


def _parse_document(content):
    import json

    def unique(pairs):
        result = dict(pairs)
        if len(result) != len(pairs):
            raise ValueError("Duplicate JSON key.")
        return result

    if len(content) > 65536:
        raise ValueError("Body exceeds 64 KiB.")
    # Bound the decoder stack before parsing, including on Python builds
    # where the JSON accelerator accepts very deeply nested containers.
    depth = 0
    quoted = escaped = False
    for char in content:
        if escaped:
            escaped = False
        elif quoted and char == 92:
            escaped = True
        elif char == 34:
            quoted = not quoted
        elif not quoted and char in b"{[":
            depth += 1
            if depth > 64:
                raise ValueError("JSON nesting exceeds 64 levels.")
        elif not quoted and char in b"}]":
            depth -= 1
    try:
        document = json.loads(content.decode(), object_pairs_hook=unique)
        value = json.dumps(document, allow_nan=False, ensure_ascii=False)
        if len(value.encode()) > 65536:
            raise ValueError("Decoded body exceeds 64 KiB.")
        return document, value
    except RecursionError:
        raise ValueError("JSON nesting exceeds decoder limits.") from None


def _document(content):
    import json

    _, value = _parse_document(content)
    try:
        encoded = json.dumps({"body": "json:" + value}, ensure_ascii=False).encode()
    except RecursionError:
        raise ValueError("JSON nesting exceeds decoder limits.") from None
    if len(encoded) > 65536:
        raise ValueError("Decoded body exceeds 64 KiB.")
    return encoded


def decode(content, pairs, app, method, path, *, documents=()):
    import json

    media = [v for k, v in pairs if k.lower() == "content-type"]
    if len(media) > 1:
        raise ValueError("Duplicate content type.")
    if (
        media
        and method == "post"
        and path in documents
        and media[0].partition(";")[0].strip().lower() == "application/json"
    ):
        return _document(content), [
            (k, v) for k, v in pairs if k.lower() != "content-length"
        ]
    decoder = (
        vars(app).get("__hug_inputs__", {}).get(media[0].strip().lower())
        if media
        else None
    )
    if decoder:
        from io import BytesIO

        if len(content) > 65536:
            raise ValueError("Invalid body size.")
        data = decoder(BytesIO(content))
        if (
            type(data) is not dict
            or len(data) > 64
            or any(type(k) is not str for k in data)
        ):
            raise ValueError("Expected a mapping of up to 64 public fields.")
        payload = json.dumps(data, allow_nan=False).encode()
        if len(payload) > 65536:
            raise ValueError("Decoded body too large.")
        return payload, [
            (k, v)
            for k, v in pairs
            if k.lower() not in ("content-type", "content-length")
        ] + [("content-type", "application/json")]
    # Native routing checks the wire size before parsing URL-encoded or
    # multipart forms. Never base64-wrap a binary request in JSON.
    return content, pairs
