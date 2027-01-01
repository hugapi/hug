from collections.abc import Callable
from typing import TypeVar

from _hug_dev._http_formats import *

_F = TypeVar("_F", bound=Callable)

def json_convert(*kinds: type) -> Callable[[_F], _F]: ...

class OutputFormat:
    def __call__(
        self, *kinds: type, to: str, interface: str = "", opaque: bool = False
    ) -> Callable[[_F], _F]: ...
    json_convert = staticmethod(json_convert)
    html = staticmethod(html)
    text = staticmethod(text)
    json = staticmethod(json)
    pretty_json = staticmethod(pretty_json)
    file = staticmethod(file)
    png_image = staticmethod(png_image)
    mp4_video = staticmethod(mp4_video)
    content_type = staticmethod(content_type)
    Negotiation = Negotiation

output_format: OutputFormat
