"""Callable declaration namespace. HTTP helpers load only on demand."""

import sys
import typing
from collections.abc import Callable
from types import ModuleType
from typing import TypeVar

from ._formats import declare

F = TypeVar("F", bound=Callable)


class OutputFormat(ModuleType):
    def json_convert(self, *kinds: type) -> Callable[[F], F]:
        return declare(None, kinds, "json", "")

    def __call__(
        self, *kinds: type, to: str, interface: str = "", opaque: bool = False
    ) -> Callable[[F], F]:
        return declare(None, kinds, to, interface, opaque)


def __getattr__(name):
    if name in {
        "html",
        "text",
        "json",
        "pretty_json",
        "file",
        "png_image",
        "mp4_video",
        "content_type",
        "Negotiation",
        "_pixels",
        "_pretty_bytes",
    }:
        try:
            from . import _http_formats
        except ImportError:
            raise ImportError(f"Install hug[dev] for output_format.{name}") from None
        return getattr(_http_formats, name)
    raise AttributeError(name)


sys.modules[__name__].__class__ = OutputFormat
output_format = typing.cast(OutputFormat, sys.modules[__name__])
json_convert = output_format.json_convert
