"""Explicit HTTP results. Keep transport metadata outside public projection."""

import inspect
import os
import re
import stat
from collections.abc import Mapping
from typing import Any, Generic, TypeVar, get_args, get_origin
from urllib.parse import quote

from ._projection import ProjectionError, compile_result

_T = TypeVar("_T")
_TOKEN = r"[!#$%&'*+.^_`|~0-9A-Za-z-]+"
_RESERVED = frozenset(
    [
        "connection",
        "content-length",
        "content-type",
        "keep-alive",
        "proxy-authenticate",
        "proxy-authorization",
        "proxy-connection",
        "te",
        "trailer",
        "transfer-encoding",
        "upgrade",
        "cache-control",
        "content-security-policy",
    ]
)


class Response(Generic[_T]):
    """Return a public body with HTTP metadata. Annotate as Response[Item]."""

    __slots__ = ("body", "headers", "media_type", "status")

    def __init__(
        self,
        body: _T = None,
        *,
        status: int = 200,
        headers: Mapping[str, str] | None = None,
        media_type: str | None = None,
    ):
        self.body = body
        self.status = status
        self.headers = {} if headers is None else dict(headers)
        self.media_type = media_type


def redirect(location: str, *, status: int = 307, headers=None) -> Response[None]:
    """Return a redirect to an application-approved location."""
    if status not in (301, 302, 303, 307, 308) or not location:
        raise ValueError("Use a nonempty Location and a redirect status.")
    return Response(status=status, headers={**(headers or {}), "Location": location})


class FileResponse:
    """Download an application-selected regular file up to 16 MiB."""

    __slots__ = ("filename", "headers", "media_type", "path")

    def __init__(
        self,
        path: str | os.PathLike[str],
        *,
        filename: str | None = None,
        media_type: str = "application/octet-stream",
        headers: Mapping[str, str] | None = None,
    ):
        self.path = path
        self.filename = filename
        self.media_type = media_type
        self.headers = {} if headers is None else dict(headers)


def _download(file, status):
    from pathlib import Path

    limit = 16 * 1024 * 1024
    path = Path(file.path)
    name = path.name if file.filename is None else file.filename
    if (
        type(name) is not str
        or name in ("", ".", "..")
        or not name.isprintable()
        or "/" in name
        or chr(92) in name
    ):
        raise ProjectionError("Use a download filename without path separators.")
    if any(key.lower() == "content-disposition" for key in file.headers):
        raise ProjectionError("Use filename to set the download name.")
    disposition = "attachment; filename*=UTF-8''" + quote(name, safe="")
    try:

        def opener(path, flags):
            return os.open(path, flags | getattr(os, "O_NONBLOCK", 0))

        with open(path, "rb", opener=opener) as stream:
            if not stat.S_ISREG(os.fstat(stream.fileno()).st_mode):
                raise ProjectionError("Select a regular file for download.")
            data = stream.read(limit + 1)
    except OSError:
        raise ProjectionError("Cannot read the selected download.") from None
    if len(data) > limit:
        raise ProjectionError("Select a download no larger than 16 MiB.")
    return Response(
        data,
        status=status,
        media_type=file.media_type,
        headers={**file.headers, "Content-Disposition": disposition},
    )


def body_annotation(annotation):
    if annotation is FileResponse:
        return bytes
    if get_origin(annotation) is Response:
        return get_args(annotation)[0]
    if annotation is Response:
        return Any
    return annotation


def _metadata(response):
    status = response.status
    if type(status) is not int or not 200 <= status <= 599:
        raise ProjectionError("Use an HTTP status from 200 to 599.")
    headers = {}
    for name, value in response.headers.items():
        if type(name) is not str or not re.fullmatch(_TOKEN, name):
            raise ProjectionError("Expected an HTTP header name.")
        key = name.lower()
        if key in headers or key in _RESERVED:
            raise ProjectionError("Duplicate or reserved response header.")
        if type(value) is not str or not re.fullmatch(r"[ -~]*", value):
            raise ProjectionError("Use a single printable ASCII header value.")
        headers[key] = value
    return headers


def compile_response(annotation, include, ensure, binding):
    """Compile the body contract once and check it while providers are open."""
    hint = body_annotation(annotation)
    default = getattr(binding, "status", 200)
    errors = {
        status: compile_result(body_annotation(error))
        for status, error in getattr(binding, "responses", {}).items()
    }
    binary = hint is bytes
    if binary and include is not None:
        raise ProjectionError("Use include only on record results.")
    project = None if binary else compile_result(hint, include=include)

    def finish(value, args, named):
        if type(value) is FileResponse:
            if not binary and hint is not Any and hint is not inspect.Signature.empty:
                raise ProjectionError("Declare FileResponse for downloads.")
            response = _download(value, default)
        elif type(value) is Response:
            response = value
        elif default != 200:
            response = Response(value, status=default)
        else:
            if binary:
                raise ProjectionError("Return FileResponse or Response with bytes.")
            public = project(value)
            return ensure(public, args, named) if ensure else public

        headers = _metadata(response)
        error = errors.get(response.status)
        if error:
            public = error(response.body)
        elif binary or (
            type(response.body) is bytes
            and (hint is Any or hint is inspect.Signature.empty)
        ):
            if type(response.body) is not bytes:
                raise ProjectionError("Expected bytes for a binary response.")
            public = response.body
        else:
            public = project(response.body)
        if ensure:
            ensure(public, args, named)
        media = response.media_type
        if response.status in (204, 205, 304):
            if public is not None or media is not None:
                raise ProjectionError(
                    "Omit the body and media type for 204, 205 or 304."
                )
            encoding = "empty"
        elif public is None and media is None and 300 <= response.status < 400:
            encoding = "empty"
        else:
            if media is None:
                media = (
                    "application/octet-stream"
                    if type(public) is bytes
                    else "application/json"
                )
            if type(media) is not str or not re.fullmatch(
                rf"{_TOKEN}/{_TOKEN}(?:;[ -~]+)?", media
            ):
                raise ProjectionError("Use a media type such as text/plain.")
            headers["content-type"] = media
            kind = media.partition(";")[0].lower()
            if kind == "application/json" or kind.endswith("+json"):
                if type(public) is bytes:
                    raise ProjectionError("Use public data for a JSON response.")
                encoding = "json"
            elif type(public) is bytes:
                encoding = "bytes"
            elif type(public) is str:
                encoding = "text"
            else:
                raise ProjectionError("Use a JSON media type for structured data.")
        # Ordinary projected tuples are lists. Only this HTTP adapter produces
        # a tuple, after validating both metadata and public data.
        return response.status, headers, encoding, public

    return finish
