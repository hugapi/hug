"""Connect eager adapters to the core contract without widening selected views."""

import inspect
import typing
from contextvars import ContextVar

from hug._formats import (
    applies,
    declared_text,
    dynamic_result,
    formats,
    human_projection,
    projection,
    text_overrides,
)
from hug._json_schema import result

http_choice = ContextVar("http_choice", default=None)
mcp_text = ContextVar("mcp_text", default=None)


def choices_for(fn, hint, binding, to, host, include=None, explicit=False):
    if (
        not fn
        or host == "http"
        and getattr(binding, "status", None) in (204, 205, 304)
        or include is not None
        or getattr(binding, "include", None) is not None
        or getattr(binding, "response_model", None) is not None
        or getattr(binding, "streaming", False)
    ):
        return None
    groups = getattr(binding, "format_groups", ())
    choices = formats(fn, to, host, groups)
    if explicit:
        base = formats(fn, "structured", host, groups)
        if choices == base or host == "http" and not declared_text(hint, choices, base):
            return None
    semantic = host != "http" or to == "text"
    # A wrapped Any still needs the core to resolve its declaration, even
    # when this representation has no converters (e.g. a text-only label).
    if dynamic_result(hint) and hint not in (typing.Any, inspect.Signature.empty):
        return choices
    # Keep the original mapping until both views have been projected.
    if (
        host == "mcp"
        and to == "json"
        and (labels := text_overrides(fn, groups))
        and applies(hint, labels, False)
    ):
        return choices
    if applies(hint, choices, semantic):
        return choices
    return None


def selected(fn, hint, binding, to, host, include, explicit=False):
    choices = choices_for(fn, hint, binding, to, host, include, explicit)
    if choices is not None:
        if host == "mcp" and explicit:
            return human_projection(fn, hint, getattr(binding, "format_groups", ()))
        return projection(hint, choices, semantic=host != "http" or to == "text")


def schema(fn, hint, binding, host):
    choices = choices_for(fn, hint, binding, "json", host)
    if choices is not None:
        return result(
            typing.Any if hint is inspect.Signature.empty else hint,
            converters=choices,
            semantic=host != "http",
        )


def offers_text(binding, hint):
    return (
        not binding.output
        and not binding.media_type
        and choices_for(binding.function, hint, binding, "text", "http", explicit=True)
        is not None
    )


def negotiation(binding):
    if (
        not binding
        or not binding.http
        or binding.streaming
        or binding.status in (204, 205, 304)
        or binding.output
        or binding.media_type
        or binding.kind in ("page", "ui")
    ):
        return None
    from ._signatures import signature
    from .output_format import Negotiation

    hint = signature(binding.function, binding).return_annotation
    from ._response import body_annotation, content_fallback

    if hint is bytes or body_annotation(hint) is not hint:
        return None
    fallback = content_fallback(hint, binding)
    offered = {"application/json": dict}
    if fallback or offers_text(binding, hint):
        offered["text/plain"] = str
    return Negotiation(offered), fallback
