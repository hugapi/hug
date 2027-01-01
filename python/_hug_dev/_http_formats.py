"""HTTP formatters receive the selected public value."""

from ._response import FileResponse, Response


def html(value):
    if type(value) is not str:
        raise TypeError("Return trusted HTML text.")
    return Response(value, media_type="text/html; charset=utf-8")


def _pixels(value):
    """Extract pixels only from a loaded Pillow image, dropping all metadata."""
    import sys
    from io import BytesIO

    if type(value) is BytesIO:
        data = BytesIO.read(value, 16 * 1024 * 1024 + 1)
        if len(data) > 16 * 1024 * 1024 or not data.startswith(b"\x89PNG\r\n\x1a\n"):
            raise ValueError(
                "Provide an encoded PNG up to 16 MiB at the stream cursor."
            )
        return data
    module = sys.modules.get("PIL.Image")
    if module is None or type(value) is not vars(module).get("Image"):
        return None
    if (
        value.mode not in ("RGB", "RGBA", "L")
        or not 0 < value.width * value.height <= 4_000_000
    ):
        raise ValueError("Use a loaded RGB, RGBA or L image up to four megapixels.")
    pixels = module.frombytes(value.mode, value.size, value.tobytes())
    buffer = BytesIO()
    pixels.save(buffer, format="PNG")
    if buffer.tell() > 16 * 1024 * 1024:
        raise ValueError("PNG exceeds 16 MiB.")
    return buffer.getvalue()


def png_image(path):
    if type(path) is bytes:
        return Response(path, media_type="image/png")
    return FileResponse(path, media_type="image/png")


def mp4_video(path):
    return FileResponse(path, media_type="video/mp4")


def file(path):
    return FileResponse(path)


def text(value):
    return Response(str(value), media_type="text/plain")


def json(value):
    return Response(value, media_type="application/json")


def _pretty_bytes(value):
    import json

    return json.dumps(value, indent=4, ensure_ascii=False, allow_nan=False).encode()


def pretty_json(value):
    """Request four-space indentation after HTTP projection and validation."""
    return Response(value, media_type="application/json; charset=utf-8")


pretty_json.content_type = "application/json; charset=utf-8"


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
        choices = self._choices(accept)
        return choices[0] if choices else None

    def _choices(self, accept):
        """Rank acceptable formats, retaining alternatives for dynamic results."""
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
        return tuple(
            item[3]
            for item in sorted(selected, key=lambda item: item[:3], reverse=True)
        )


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
