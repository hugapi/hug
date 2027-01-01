"""Offer functions over HTTP. Applications reach this through `import hug`."""

import os  # Python has it loaded already.

# Holds hug.asgi, which the core finds here when hug-dev is not installed.
# It comes first, because hug asks for it while it loads.
FOLDER = os.path.join(os.path.dirname(__file__), "public")

import hug

hug._match("3.0.0a3")


_OWNERS = {"TestClient": "_client", "settle": "_routes"}


def _load(name):
    owner = _OWNERS.get(name) or ("_routes" if name.startswith("group_") else None)
    if owner is None:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    return getattr(__import__(f"{__name__}.{owner}", fromlist=[name]), name)


TYPE_CHECKING = False
if TYPE_CHECKING:
    from ._client import TestClient as TestClient
else:
    __getattr__ = _load
