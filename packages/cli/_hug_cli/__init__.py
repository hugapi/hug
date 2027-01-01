"""Offer a function as a command. Applications reach this through `import hug`."""

import hug

hug._match("3.0.0a3")

from ._launch import run_saved
from ._options import Argument, Option

TYPE_CHECKING = False
if TYPE_CHECKING:
    from ._command import Command as Command

__all__ = ["Argument", "Command", "Option", "run_saved"]


def _load(name):
    # Help and mistakes of a saved command never need these.
    if name not in ("Command", "group_cli", "group_complete", "group_main"):
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    from . import _command

    return getattr(_command, name)


if not TYPE_CHECKING:
    __getattr__ = _load
