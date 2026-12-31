"""Shared, versioned contracts for independently installed Hug adapters."""

from ._errors import Busy, InputError

__all__ = ["Busy", "InputError"]
__version__ = "@VERSION@"


def require(version):
    if version != __version__:
        raise ImportError(
            f"Install hug-core=={version} alongside this runtime (found {__version__})."
        )
