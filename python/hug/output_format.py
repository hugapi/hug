"""HTTP formatters receive the selected public value."""

from ._response import FileResponse, Response


def png_image(path):
    return FileResponse(path, media_type="image/png")


def mp4_video(path):
    return FileResponse(path, media_type="video/mp4")


def file(path):
    return FileResponse(path)


def text(value):
    return Response(str(value), media_type="text/plain")


def json(value):
    return Response(value, media_type="application/json")


class Negotiation:
    """Select an output for explicitly mounted in-process and ASGI clients."""

    def __init__(self, formats, *, suffixes=None):
        self.formats = dict(formats)
        self.suffixes = dict(suffixes or {})
        if (
            not self.formats
            or not all(callable(fn) for fn in self.formats.values())
            or not set(self.suffixes.values()) <= self.formats.keys()
        ):
            raise ValueError(
                "Map media types to formatters and suffixes to media types."
            )

    def select(self, accept, suffix=None):
        if suffix is not None:
            return self.formats[self.suffixes[suffix]]
        candidates = []
        for index, entry in enumerate(accept.split(",")):
            media, *params = entry.strip().lower().split(";")
            q = 1.0
            for param in params:
                if param.strip().startswith("q="):
                    q = float(param.split("=", 1)[1])
            if not 0 <= q <= 1:
                raise ValueError("Invalid quality.")
            candidates.append((media.strip(), q, -index))
        selected = []
        for key, formatter in self.formats.items():
            priority = ("*/*", key.split("/")[0] + "/*", key)
            matches = [
                (priority.index(media), q, index)
                for media, q, index in candidates
                if media in priority
            ]
            if matches:
                specificity, q, index = max(matches)
                if q:
                    selected.append((q, specificity, index, formatter))
        return max(selected, key=lambda item: item[:3])[3] if selected else None


def content_type(media_type):
    """Give a public-value formatter an explicit response media type."""
    from functools import wraps

    from ._response import validate_declarations

    validate_declarations(200, media_type, {})

    def decorate(fn):
        @wraps(fn)
        def format_result(public):
            value = fn(public)
            if type(value) is Response:
                if value.media_type != media_type:
                    raise ValueError("Formatter returned a different media type.")
                return value
            return Response(value, media_type=media_type)

        format_result.content_type = media_type
        return format_result

    return decorate
