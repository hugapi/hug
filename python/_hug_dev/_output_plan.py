"""Connect eager adapters to the core contract without widening selected views."""

import inspect
import typing
from contextvars import ContextVar

from hug._formats import applies, formats, projection
from hug._json_schema import result

http_text = ContextVar("http_text", default=False)
mcp_text = ContextVar("mcp_text", default=None)


def choices_for(fn, hint, binding, to, host, include=None, explicit=False):
    if (
        not fn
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
        if (
            choices == base
            or host == "http"
            and (not isinstance(hint, type) or choices.get(hint) == base.get(hint))
        ):
            return None
    semantic = host != "http" or to == "text"
    if not choices and not semantic:
        return None
    if applies(hint, choices, semantic):
        return choices
    return None


def selected(fn, hint, binding, to, host, include, explicit=False):
    choices = choices_for(fn, hint, binding, to, host, include, explicit)
    if choices is not None:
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
        or binding.output
        or binding.media_type
        or binding.kind in ("page", "ui")
    ):
        return None
    if not formats(
        binding.function, "json", "http", binding.format_groups
    ) and not formats(binding.function, "text", "http", binding.format_groups):
        return None
    from ._signatures import signature
    from .output_format import Negotiation

    hint = signature(binding.function, binding).return_annotation
    if choices_for(
        binding.function, hint, binding, "json", "http"
    ) is None and not offers_text(binding, hint):
        return None
    offered = {"application/json": dict}
    if offers_text(binding, hint):
        offered["text/plain"] = str
    return Negotiation(offered)
