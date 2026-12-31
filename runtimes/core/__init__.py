"""Shared, versioned contracts for independently installed Hug adapters."""

from ._errors import Busy, InputError

__all__ = ["Busy", "InputError"]
__version__ = "@VERSION@"


def require(version):
    if version != __version__:
        raise ImportError(
            f"Install hug-core=={version} alongside this runtime (found {__version__})."
        )


def normalize(error):
    """Accept only the public sibling exceptions, never matching on a class name."""
    import sys

    sibling = sys.modules.get("hug._errors")
    if sibling is not None:
        if type(error) is sibling.InputError and len(error.args) == 2:
            return InputError(*error.args)
        if type(error) is sibling.Busy:
            return Busy()
    return error
