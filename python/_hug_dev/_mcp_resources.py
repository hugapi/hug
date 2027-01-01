"""Explicit content blocks for a resource read."""

import base64
import json
from dataclasses import dataclass
from typing import Any

from mcp import types
from pydantic import BaseModel

from ._projection import compile_result


@dataclass(frozen=True, init=False)
class ResourceContent:
    """One public text, JSON or binary resource block."""

    content: str | bytes
    mime_type: str
    meta: dict | None

    def __init__(self, content, *, mime_type=None, meta=None):
        if isinstance(content, bytes):
            default = "application/octet-stream"
        elif isinstance(content, str):
            default = "text/plain"
        else:
            default = "application/json"
            # A model keeps its declared public fields, as in every other result.
            shape = type(content) if isinstance(content, BaseModel) else Any
            content = json.dumps(
                compile_result(shape)(content),
                allow_nan=False,
                ensure_ascii=False,
                separators=(",", ":"),
            )
        object.__setattr__(self, "content", content)
        object.__setattr__(self, "mime_type", mime_type or default)
        object.__setattr__(self, "meta", meta)

    def _block(self):
        fields = {"mimeType": self.mime_type, "meta": self.meta}
        if isinstance(self.content, bytes):
            fields["blob"] = base64.b64encode(self.content).decode("ascii")
        else:
            fields["text"] = self.content
        return fields

    def wire(self, uri):
        return _block(uri, self._block())


def _block(uri, fields):
    part = fields.copy()
    meta = part.pop("meta", None)
    model = types.BlobResourceContents if "blob" in part else types.TextResourceContents
    return model(uri=uri, _meta=meta, **part)


class ResourceResult(BaseModel):
    """An ordered set of public resource blocks and response metadata."""

    contents: list[ResourceContent]
    meta: dict | None = None

    def __init__(self, contents, *, meta=None):
        if isinstance(contents, ResourceContent):
            raise TypeError(
                "contents must be str, bytes, or list of ResourceContent blocks, or a JSON value"
            )
        if not isinstance(contents, list):
            contents = [ResourceContent(contents)]
        for i, item in enumerate(contents):
            if not isinstance(item, ResourceContent):
                raise TypeError(f"contents[{i}] must be ResourceContent")
        super().__init__(contents=contents, meta=meta)

    def wire(self, uri):
        return _read(uri, _payload(self))


def _payload(result):
    if not isinstance(result, ResourceResult):
        raise TypeError("Expected ResourceResult")
    return {
        "blocks": [item._block() for item in result.contents],
        "meta": result.meta,
    }


def _read(uri, payload, metadata=None):
    if metadata:
        payload = {
            **payload,
            "blocks": [
                {**part, "meta": {**metadata, **(part.get("meta") or {})}}
                for part in payload["blocks"]
            ],
        }
    contents = [_block(uri, part) for part in payload["blocks"]]
    return types.ReadResourceResult(contents=contents, _meta=payload["meta"])


def _project_link(fn):
    from mcp.types import ResourceLink

    from ._mcp_app import MCP

    def pack(link):
        if not isinstance(link, ResourceLink):
            raise TypeError("Return a resource link")
        return MCP.Result(content=[link])

    return _project(fn, pack)


def _project_resource(fn, annotation):

    def pack(value):
        if annotation is bytes:
            if not isinstance(value, bytes):
                raise TypeError("Expected binary resource data")
            value = ResourceResult(value)
        elif annotation is ResourceContent:
            value = ResourceResult([value])
        elif annotation is not ResourceResult:
            if not isinstance(value, list):
                raise TypeError("Expected a list of resource blocks")
            value = ResourceResult(value)
        return _payload(value)

    return _project(fn, pack)


def _project(fn, pack):
    import inspect
    from functools import wraps

    if inspect.iscoroutinefunction(fn):

        @wraps(fn)
        async def render(*args, **kwargs):
            return pack(await fn(*args, **kwargs))
    else:

        @wraps(fn)
        def render(*args, **kwargs):
            return pack(fn(*args, **kwargs))

    return render
