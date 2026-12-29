"""Synchronous middleware adapters for the in-process HTTP router."""

import inspect
from dataclasses import dataclass
from email.message import Message
from http import HTTPStatus
from types import MappingProxyType

from ._response import Response, _metadata


@dataclass(frozen=True)
class Resource:
    """The selected Axum route, without access to the unguarded handler."""

    method: str
    path: str


class _Headers:
    """One response header view shared by the legacy callbacks of a request."""

    __slots__ = ("_fields", "_status")

    def __init__(self):
        self._fields = Message()
        self._status = 200

    @property
    def status_code(self):
        return self._status

    @property
    def status(self):
        try:
            return f"{self._status} {HTTPStatus(self._status).phrase}"
        except ValueError:
            return str(self._status)

    @property
    def headers(self):
        return MappingProxyType(dict(self._fields.items()))

    def get_header(self, name, default=None):
        return self._fields.get(name, default)

    def set_header(self, name, value):
        _, headers = _metadata(Response(headers={name: value}), self._status)
        key = next(iter(headers))
        del self._fields[key]
        self._fields[key] = value

    def attach(self, response):
        for name, value in self._fields.items():
            if name not in response.headers:
                response.headers[name] = value
        self._fields = response.headers
        self._status = response.status_code


def _arity(fn, minimum, maximum, *, function=False):
    if fn is None:
        return 0
    if not callable(fn) or any(
        test(target)
        for target in (fn, fn.__call__)
        for test in (
            inspect.iscoroutinefunction,
            inspect.isasyncgenfunction,
            inspect.isgeneratorfunction,
        )
    ):
        raise TypeError(
            "Use synchronous middleware or @hug.reqresp_middleware() for a generator."
        )
    try:
        sig = inspect.signature(fn)
    except (ValueError, TypeError):
        raise TypeError(
            "Use a middleware function with an inspectable signature."
        ) from None
    for size in range(minimum, maximum + 1):
        try:
            sig.bind(*([None] * size))
        except TypeError:
            continue
        # Preserve unrelated closure defaults on shorter Hug 3 callbacks.
        # Optional Falcon parameters explicitly named by the hook still bind.
        names = (
            ({"response", "resp"},)
            if minimum == 1
            else ({"resource", "route"}, {"req_succeeded", "succeeded", "successful"})
        )
        params = tuple(sig.parameters.values())
        if any(p.kind == p.VAR_POSITIONAL for p in params[:size]):
            return 3 if function else maximum
        while size < maximum and size < len(params):
            param = params[size]
            if param.kind == param.VAR_POSITIONAL:
                return 3 if function else maximum
            if (
                param.kind not in (param.POSITIONAL_ONLY, param.POSITIONAL_OR_KEYWORD)
                or param.name.lstrip("_") not in names[size - minimum]
            ):
                break
            size += 1
        return size
    raise TypeError(
        "Accept request[, response] before dispatch or request, response[, resource[, succeeded]] afterwards."
    )


def _check(value, request, response):
    if value is not None and value is not request and value is not response:
        if inspect.iscoroutine(value) or inspect.isgenerator(value):
            value.close()
        raise TypeError(
            "Return None or the original request or response. Raise PermissionError in a request hook to deny access."
        )


class Hook:
    def __init__(self, source, *, generator=False, response_function=False):
        self.source = source
        self.generator = generator
        if generator:
            if not inspect.isgeneratorfunction(source):
                raise TypeError(
                    "Use a synchronous generator yielding once in @hug.reqresp_middleware()."
                )
            inspect.signature(source).bind(None)
            return
        if hasattr(source, "process_resource"):
            raise TypeError(
                "Use provide= for route-specific access checks. process_resource is unsupported."
            )
        self.before = getattr(source, "process_request", None)
        self.after = getattr(source, "process_response", None)
        self.inputs = _arity(self.before, 1, 2)
        self.outputs = _arity(self.after, 2, 4, function=response_function)
        if not (self.inputs or self.outputs):
            raise TypeError("Supply process_request or process_response middleware.")


class Invocation:
    def __init__(self, request, hooks, stack):
        self.request = request
        self.headers = _Headers()
        self.pending = []
        for hook in hooks:
            if hook.generator:
                iterator = hook.source(request)
                stack.callback(iterator.close)
                try:
                    value = next(iterator)
                except StopIteration:
                    raise TypeError(
                        "Yield once before handling the response."
                    ) from None
                _check(value, request, self.headers)
                self.pending.append((hook, iterator))
                continue
            if hook.inputs:
                _check(
                    hook.before(*(request, self.headers)[: hook.inputs]),
                    request,
                    self.headers,
                )
            if hook.outputs:
                self.pending.append((hook, None))

    def finish(self, response, template):
        self.headers.attach(response)
        resource = Resource(self.request.method, template) if template else None
        for hook, iterator in reversed(self.pending):
            if iterator is not None:
                try:
                    value = iterator.send((self.headers, resource))
                except StopIteration as end:
                    value = end.value
                _check(value, self.request, self.headers)
            elif hook.outputs == 2:
                _check(hook.after(self.request, response), self.request, response)
            else:
                args = (
                    self.request,
                    self.headers,
                    resource,
                    response.status_code < 500,
                )
                _check(hook.after(*args[: hook.outputs]), self.request, self.headers)
