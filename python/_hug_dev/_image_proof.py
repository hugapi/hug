"""Explicit, bounded pictures for the current Flutter form submission."""

from contextlib import contextmanager
from contextvars import ContextVar

_current = ContextVar("hug_image_proof", default=None)


@contextmanager
def capture_images():
    """Give each submission a fresh collection, including nested submissions."""
    images = []
    batch = []
    token = _current.set(batch)
    try:
        yield images
    finally:
        _current.reset(token)
        # A child task may inherit the context. Freeze the reply now.
        images.extend(batch[:2])


def preview_image(image, *, label: str) -> None:
    """Experimental. Show a Pillow image beside a successful private Flutter result.

    Call once or twice in display order. The label and pixels will be visible
    to the submitting client. Return a useful textual result for other hosts.
    Unsupported images are skipped. No image file is created.
    """
    images = _current.get()
    if images is None or len(images) >= 2:
        return
    if type(label) is not str or not 0 < len(label) <= 160 or not label.strip():
        return
    try:
        label.encode("utf-8")
    except UnicodeEncodeError:
        return
    from ._presentation_objects import _loaded, present

    if type(image) is not _loaded("PIL.Image", "Image"):
        return
    view = present(image)
    if "png" in view:
        images.append({"label": label, "text": view["text"], "png": view["png"]})
