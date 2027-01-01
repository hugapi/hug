"""Offer a function as a command. Applications reach this through `import hug`."""

import hug

hug._match("3.0.0a3")

from ._launch import launch
from ._options import Argument, Option

TYPE_CHECKING = False
if TYPE_CHECKING:
    from ._command import Command as Command
    from ._command import Group as Group

__all__ = ["Argument", "Command", "Group", "Option", "launch"]


def _load(name):
    # A saved command never needs these, and they read live annotations.
    if name not in ("Command", "Group"):
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    from . import _command

    return getattr(_command, name)


if not TYPE_CHECKING:
    __getattr__ = _load
