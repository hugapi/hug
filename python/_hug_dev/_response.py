"""Explicit HTTP results. Keep transport metadata outside public projection."""

import inspect
import os
import re
import stat
from collections.abc import Awaitable, Callable, Mapping
from functools import partial
from types import UnionType
from typing import Any, Generic, TypeVar, Union, get_args, get_origin
from urllib.parse import quote

from hug._formats import dynamic_result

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


class BackgroundTasks:
    """Collect ordered best-effort work for one successful HTTP response."""

    def __init__(self):
        self._tasks = []

    def add_task(self, function: Callable, /, *args, **kwargs) -> None:
        if (
            not callable(function)
            or inspect.isgeneratorfunction(function)
            or inspect.isasyncgenfunction(function)
        ):
            raise TypeError("Supply a synchronous or asynchronous task function.")
        self._tasks.append(partial(function, *args, **kwargs))

    async def run(self) -> None:
        """Run in order, stopping at the first failure or cancellation."""
        from ._async import run_blocking

        for task in tuple(self._tasks):
            if inspect.iscoroutinefunction(task):
                await task()
            else:
                # Cancellation cannot stop a thread. Keep its scheduler slot
                # and any application resources until the call has finished.
                result = await run_blocking(task)
                if inspect.isawaitable(result):
                    await result


def _repeatable_header(name, value):
    if type(name) is not str or not re.fullmatch(_TOKEN, name):
        raise ValueError("Expected an HTTP header name.")
    key = name.lower()
    if key not in {
        "set-cookie",
        "link",
        "vary",
        "www-authenticate",
        "warning",
        "server-timing",
    } and not key.startswith("x-"):
        raise ValueError("Use a repeatable response header.")
    if type(value) is not str or not re.fullmatch(r"[ -~]*", value):
        raise ValueError("Use a single printable ASCII header value.")
    return key, value


class Response(Generic[_T]):
    """Return a public body with HTTP metadata. Annotate as Response[Item]."""

    __slots__ = (
        "_extra_headers",
        "background",
        "body",
        "headers",
        "media_type",
        "status",
    )

    def __init__(
        self,
        body: _T | None = None,
        *,
        status: int | None = None,
        headers: Mapping[str, str] | None = None,
        media_type: str | None = None,
        background: Callable[[], Awaitable[None]] | BackgroundTasks | None = None,
    ):
        self.background = (
            background.run if isinstance(background, BackgroundTasks) else background
        )
        self._extra_headers: list[tuple[str, str]] = []
        self.body = body
        self.status = status
        self.headers = {} if headers is None else dict(headers)
        self.media_type = media_type

    def append_header(self, name: str, value: str) -> None:
        """Append a separate field line, preserving each value in order."""
        self._extra_headers.append(_repeatable_header(name, value))

    def set_cookie(
        self,
        key: str,
        value: str = "",
        *,
        max_age: int | None = None,
        expires: str | None = None,
        path: str = "/",
        domain: str | None = None,
        secure: bool = False,
        httponly: bool = False,
        samesite: str | None = "lax",
    ) -> None:
        """Append one Set-Cookie field without combining it with other cookies."""
        from http.cookies import SimpleCookie

        if not isinstance(key, str) or not re.fullmatch(_TOKEN, key):
            raise ValueError("Use a valid cookie name.")
        if type(value) is not str or not re.fullmatch(r"[ -~]*", value):
            raise ValueError("Use a printable ASCII cookie value.")
        if max_age is not None and type(max_age) is not int:
            raise TypeError("Use an integer max_age in seconds.")
        if samesite is not None:
            samesite = samesite.lower()
            if samesite not in ("strict", "lax", "none") or (
                samesite == "none" and not secure
            ):
                raise ValueError("Use SameSite lax, strict, or none with Secure.")
        if (
            key.startswith("__Secure-")
            and not secure
            or key.startswith("__Host-")
            and (not secure or domain is not None or path != "/")
        ):
            raise ValueError("Invalid attributes for a prefixed cookie.")
        cookie = SimpleCookie()
        cookie[key] = value
        item = cookie[key]
        for attr, data in (
            ("path", path),
            ("domain", domain),
            ("expires", expires),
            ("samesite", samesite),
        ):
            if data is not None:
                if (
                    type(data) is not str
                    or ";" in data
                    or not re.fullmatch(r"[ -~]+", data)
                ):
                    raise ValueError("Invalid cookie attribute.")
                item[attr] = data
        if max_age is not None:
            item["max-age"] = max_age
        item["secure"] = secure
        item["httponly"] = httponly
        self.append_header("Set-Cookie", item.OutputString())

    def delete_cookie(
        self,
        key: str,
        *,
        path: str = "/",
        domain: str | None = None,
        secure: bool = False,
        httponly: bool = False,
        samesite: str | None = "lax",
    ) -> None:
        """Expire the cookie with this name, path and domain."""
        self.set_cookie(
            key,
            max_age=0,
            expires="Thu, 01 Jan 1970 00:00:00 GMT",
            path=path,
            domain=domain,
            secure=secure,
            httponly=httponly,
            samesite=samesite,
        )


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
        or "\\" in name
    ):
        raise ProjectionError("Use a download filename without path separators.")
    if any(key.lower() == "content-disposition" for key in file.headers):
        raise ProjectionError("Use filename to set the download name.")
    if any(key.lower() in ("accept-ranges", "content-range") for key in file.headers):
        raise ProjectionError("FileResponse manages byte range headers.")
    disposition = "attachment; filename*=UTF-8''" + quote(name, safe="")

    def opener(path, flags):
        return os.open(path, flags | getattr(os, "O_NONBLOCK", 0))

    try:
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


def command_bindings(entries):
    """Copy only the body contract, before a CLI-only inclusion drops routes."""
    from dataclasses import replace

    from ._registry import _HTTP

    contracts = {}
    required = {}
    for entry in entries:
        key = id(entry.function)
        if entry.kind != "cli" and entry.provide:
            required.setdefault(key, set()).update(entry.provide)
        if entry.kind in _HTTP:
            contract = (entry.include, entry.status, entry.responses, entry.media_type)
            contracts.setdefault(key, []).append(contract)

    def resolve(entry):
        key = id(entry.function)
        routes = contracts.get(key)
        if entry.kind != "cli":
            return entry
        inputs = set(required.get(key, ()))

        from ._local_calls import provider_inputs

        def collect(fn):
            inputs.update(provider_inputs(fn))
            return False

        # A wrapper may predate the route or opt out of copying __dict__.
        # Inspect every link, including the terminal function, without calling it.
        collect(inspect.unwrap(entry.function, stop=collect))
        if inputs:
            entry = replace(
                entry, command_requires=entry.command_requires.union(inputs)
            )
        if not routes:
            return entry
        previous = entry.command_response or routes[0]
        return replace(
            entry,
            command_response=previous
            if all(route == previous for route in routes)
            else "ambiguous",
        )

    return tuple(map(resolve, entries))


def command_contract(annotation, binding):
    """Plain Python return types keep their own CLI projection."""
    contract = getattr(binding, "command_response", None)
    if contract is None:
        return binding
    hints = (
        get_args(annotation)
        if get_origin(annotation) in (UnionType, Union)
        else (annotation,)
    )
    if (
        annotation is not inspect.Signature.empty
        and annotation is not Any
        and not any(hint is Response or get_origin(hint) is Response for hint in hints)
    ):
        return binding
    if contract == "ambiguous":
        raise ProjectionError(
            "conflicting HTTP response contracts. "
            "Use a separate command wrapper or matching route declarations."
        )
    from dataclasses import replace

    include, status, responses, media = contract
    return replace(
        binding,
        include=include,
        status=status,
        responses=responses,
        media_type=media,
        command_response=None,
    )


def primary_annotation(annotation, binding):
    """Remove only explicitly mapped response envelopes from a return union."""
    if getattr(binding, "response_model", None) is not None:
        return binding.response_model
    if binding is None or get_origin(annotation) not in (UnionType, Union):
        return annotation
    choices = get_args(annotation)
    if not any(get_origin(option) is Response for option in choices):
        return annotation
    mapped = tuple(body_annotation(t) for t in binding.responses.values())
    remaining = [
        t
        for t in choices
        if get_origin(t) is not Response or body_annotation(t) not in mapped
    ]
    if len(remaining) != 1:
        if getattr(binding, "kind", None) == "cli":
            raise ProjectionError(
                "The command cannot see the alternate responses. Register the route "
                "and command together with a distinct status for each envelope."
            )
        raise ProjectionError(
            "Declare a distinct response status for each alternate envelope."
        )
    return remaining[0]


def body_annotation(annotation):
    if annotation is FileResponse:
        return bytes
    if get_origin(annotation) is Response:
        return get_args(annotation)[0]
    if annotation is Response:
        return Any
    return annotation


def response_include(annotation, alternate, include):
    """Changing HTTP status must not widen the same public record."""
    if include is None:
        return None

    from hug._prose import without_help

    def record(hint):
        hint = without_help(body_annotation(hint))
        if get_origin(hint) is list and len(get_args(hint)) == 1:
            return without_help(get_args(hint)[0])
        return hint

    from dataclasses import is_dataclass

    from ._models import is_model
    from ._projection import _public_hints

    selected = record(annotation)
    if selected is record(alternate):
        return include

    # A different error type is fine. A wrapper around the same record,
    # a related class or a dynamic projection could silently widen the selection.
    seen = set()

    def check(hint):
        if id(hint) in seen:
            return
        seen.add(id(hint))
        if (
            hint is Any
            or hint is object
            or (
                not get_args(hint)
                and any(
                    (get_origin(hint) or hint) is container
                    for container in (list, tuple, dict)
                )
            )
            or (
                isinstance(hint, type)
                and (
                    any(base is selected for base in hint.__mro__)
                    or (
                        isinstance(selected, type)
                        and any(base is hint for base in selected.__mro__)
                    )
                )
            )
        ):
            raise ProjectionError(
                "Use the selected record directly or a distinct public response type."
            )
        if isinstance(hint, type) and (is_dataclass(hint) or is_model(hint)):
            for _, field in _public_hints(hint, "response", None):
                check(field)
        else:
            for child in get_args(hint):
                check(child)

    check(body_annotation(alternate))
    return None


def _metadata(response, default):
    status = default if response.status is None else response.status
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
    return status, headers


def validate_declarations(status, media_type, headers):
    if media_type is not None and (
        status in (204, 205, 304)
        or not isinstance(media_type, str)
        or not re.fullmatch(rf"{_TOKEN}/{_TOKEN}(?:;[ -~]+)?", media_type)
    ):
        raise ValueError("Declare a media type only for a response with a body.")
    if headers:
        _metadata(Response(headers=headers), status)


def _encoding(public, media, headers, *, empty, download):
    if empty:
        if public is not None or media is not None:
            raise ProjectionError("Omit the body and media type for an empty response.")
        return "empty"
    if media is None:
        media = (
            "application/octet-stream" if type(public) is bytes else "application/json"
        )
    if type(media) is not str or not re.fullmatch(
        rf"{_TOKEN}/{_TOKEN}(?:;[ -~]+)?", media
    ):
        raise ProjectionError("Use a media type such as text/plain.")
    headers["content-type"] = media
    kind = media.partition(";")[0].lower()
    if not download and (kind == "application/json" or kind.endswith("+json")):
        if type(public) is bytes:
            raise ProjectionError("Use public data for a JSON response.")
        return "json"
    if type(public) is bytes:
        return "file" if download else "bytes"
    if type(public) is str:
        return "text"
    raise ProjectionError("Use a JSON media type for structured data.")


def content_fallback(annotation, binding):
    """Only an undeclared representation may choose text at runtime."""
    return (
        dynamic_result(annotation)
        and getattr(binding, "status", None) not in (204, 205, 304)
        and not getattr(binding, "output", None)
        and not getattr(binding, "media_type", None)
        and getattr(binding, "response_model", None) is None
        and getattr(binding, "include", None) is None
        and not getattr(binding, "streaming", False)
    )


def compile_response(
    annotation,
    include,
    ensure,
    binding,
    bridge=None,
    telemetry=None,
    *,
    mcp=False,
    function=None,
):
    """Compile the body contract once and check it while providers are open."""
    if getattr(binding, "kind", None) == "cli":
        binding = command_contract(annotation, binding)
        include = binding.include
    annotation = primary_annotation(annotation, binding)
    hint = body_annotation(annotation)
    default = binding.status if binding else 200
    declared_media = getattr(binding, "media_type", None)
    alternatives = {}
    empty_statuses = {204, 205, 304}
    for code, other in (binding.responses if binding else {}).items():
        if type(code) is not int or not 200 <= code <= 599 or code == default:
            raise ProjectionError(
                "Use distinct alternate HTTP statuses from 200 to 599."
            )
        if other is None:
            empty_statuses.add(code)
        alternatives[code] = compile_result(
            body_annotation(other), include=response_include(annotation, other, include)
        )
    command = getattr(binding, "kind", None) == "cli"
    binary = hint is bytes
    if command and binary:
        raise ProjectionError(
            "Commands cannot return downloads or bytes. Return a path or text."
        )
    dynamic = dynamic_result(hint)
    if binary and include is not None:
        raise ProjectionError("Use include only on record results.")
    from ._output_plan import http_choice, mcp_text, selected

    host = "mcp" if mcp else "cli" if command else "http"
    target = "text" if command and binding.output is None else "json"
    human = None
    if function and (
        mcp
        or host == "http"
        and not getattr(binding, "output", None)
        and not declared_media
    ):
        human = selected(function, hint, binding, "text", host, include, explicit=True)
    project = (
        None
        if binary
        else selected(function, hint, binding, target, host, include)
        or compile_result(
            hint,
            include=include,
            structural=getattr(binding, "response_model", None) is not None,
            exclude_unset=getattr(binding, "exclude_unset", False),
            declared_local_datetime=mcp and not dynamic,
            local_datetime=(binding is not None and not command and not dynamic),
        )
    )

    formatter = getattr(binding, "output", None) if not command else None
    if formatter and dynamic and include is None:
        from .output_format import _pixels, png_image

        if formatter is png_image:
            ordinary = project

            def project(value):
                pixels = _pixels(value)
                return ordinary(value) if pixels is None else pixels

    fallback = include is None and (
        dynamic if command or mcp else content_fallback(annotation, binding)
    )
    if fallback:
        from ._meaning import _Content

    if fallback and host == "http":
        from hug._formats import formats, projection, runtime_text

        groups = getattr(binding, "format_groups", ())
        labels = formats(function, "text", host, groups)
        base = formats(function, "structured", host, groups)
        human = projection(Any, labels)

    def finish(value, args, named):
        allowed, accept = http_choice.get() or ((dict, str), None)
        preferred = allowed[0] if allowed else None
        vary = (
            host == "http"
            and human is not None
            and not fallback
            and type(value) not in (Response, FileResponse)
        )
        if (
            fallback
            and host == "http"
            and type(value) not in (Response, FileResponse, bytes)
        ):
            semantic = isinstance(value, _Content)
            if semantic and str not in allowed:
                return 406, [], "bytes", b""
            vary = semantic or runtime_text(value, labels, base)
            if semantic or not vary:
                preferred = dict
                if not semantic and dict not in allowed:
                    return 406, [], "bytes", b""
        if human and mcp and (sink := mcp_text.get()) is not None:
            label = human(value)
            if label is not None:
                sink.append(label)
        if (
            human
            and not mcp
            and preferred is str
            and type(value) not in (Response, FileResponse)
        ):
            text = human(value)
            if type(text) is not str:
                raise ProjectionError("HTTP text converters must return str.")
            if ensure:
                ensure(project(value), args, named)
            return (
                default,
                [("content-type", "text/plain; charset=utf-8"), ("vary", "Accept")],
                "bytes",
                text.encode(),
            )
        if fallback and isinstance(value, _Content):
            value = str(value)
            if not command and not mcp:
                value = Response(
                    value, status=default, media_type="text/plain; charset=utf-8"
                )
        if formatter:
            if binary or type(value) in (Response, FileResponse):
                raise ProjectionError("Choose output= or a response envelope.")
            public = project(value)
            if ensure:
                ensure(public, args, named)
            formatted = formatter(public)
            if type(formatted) is str:
                formatted = Response(formatted, media_type="text/plain")
            if type(formatted) not in (Response, FileResponse):
                raise ProjectionError(
                    "Return text, Response or FileResponse from output=."
                )
            envelope = formatted_finish(formatted, args, named)
            from .output_format import _pretty_bytes, pretty_json

            if formatter is pretty_json:
                status, headers, encoding, body = envelope
                if encoding != "json":
                    raise ProjectionError("Pretty printing requires a JSON response.")
                return (
                    status,
                    headers,
                    "bytes",
                    _pretty_bytes(body),
                )
            return envelope
        if dynamic and inspect.isfunction(value) and binding and binding.http:
            raise ProjectionError(
                "Call the function explicitly and return its result, or use hug.redirect(location)."
            )
        download = type(value) is FileResponse
        if download:
            if command:
                raise ProjectionError("HTTP downloads cannot be command results.")
            if not binary and not dynamic:
                raise ProjectionError("Declare FileResponse for downloads.")
            response = _download(value, default)
        elif type(value) is Response:
            response = value
        elif (
            (
                type(value) is bytes
                and binding
                and binding.http
                and (
                    binary
                    or (dynamic and include is None and binding.response_model is None)
                )
            )
            or vary
            or default != 200
            or declared_media is not None
        ):
            response = Response(value, status=default)
        else:
            if binary:
                raise ProjectionError("Return FileResponse or Response with bytes.")
            public = project(value)
            return ensure(public, args, named) if ensure else public

        status, headers = _metadata(response, default)
        if vary:
            headers["vary"] = "Accept"
        if status in alternatives:
            public = alternatives[status](response.body)
        elif binary or (dynamic and type(response.body) is bytes):
            if type(response.body) is not bytes:
                raise ProjectionError("Expected bytes for a binary response.")
            public = response.body
        else:
            public = project(response.body)
        if ensure:
            ensure(public, args, named)
        empty = status in empty_statuses or (public is None and 300 <= status < 400)
        media = response.media_type
        if declared_media and status == default:
            if (
                media
                and media.partition(";")[0].lower()
                != declared_media.partition(";")[0].lower()
            ):
                raise ProjectionError(
                    "Response media type differs from the declared type."
                )
            media = media or declared_media
        encoding = _encoding(public, media, headers, empty=empty, download=download)
        if fallback and host == "http" and accept and not empty and status < 300:
            from .output_format import Negotiation

            actual = headers["content-type"].partition(";")[0].lower()
            if not Negotiation({actual: dict}).select(accept):
                return 406, [], "bytes", b""
        if command:
            if encoding == "bytes":
                raise ProjectionError("HTTP bytes cannot be command results.")
            # One bridge per invocation. Never schedule HTTP background work or
            # pass transport metadata to a command formatter.
            bridge.command_status = status
            return public
        # Ordinary projected tuples are lists. Only this HTTP adapter produces
        # a tuple, after validating both metadata and public data.
        fields = list(headers.items())
        fields.extend(_repeatable_header(k, v) for k, v in response._extra_headers)
        envelope = status, fields, encoding, public
        if response.background is None or status >= 300:
            return envelope
        if not inspect.iscoroutinefunction(response.background):
            raise ProjectionError("Use an async function for background work.")
        try:
            inspect.signature(response.background).bind()
        except (TypeError, ValueError):
            raise ProjectionError("Background work must take no arguments.") from None
        # Rust calls only the scheduler, after cleanup, deadline and encoding.
        callback = (
            telemetry.background(response.background)
            if telemetry
            else response.background
        )
        return envelope, partial(bridge.schedule_background, callback)

    if formatter:
        from dataclasses import replace

        formatted_finish = compile_response(
            Any, None, None, replace(binding, output=None, response_model=None), bridge
        )
    if mcp and human:
        from hug._formats import paired_views

        def both(value, args, named):
            with paired_views():
                return finish(value, args, named)

        return both
    return finish
