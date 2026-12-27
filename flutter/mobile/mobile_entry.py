"""Embedded launch of one reviewed app. The ZIP contains only packaged Python."""

import sys
from importlib.util import spec_from_file_location


class InstalledExtensions:
    """Android installs native code under lib*.so in its private library directory."""

    def __init__(self, directory):
        import os

        self.files = {
            name[6:-3]: f"{directory}/{name}"
            for name in os.listdir(directory)
            if name.startswith("libpy_") and name.endswith(".so")
        }

    def find_spec(self, fullname, path=None, target=None):
        if filename := self.files.get(fullname):
            return spec_from_file_location(fullname, filename)


if sys.platform == "android":
    sys.meta_path.insert(0, InstalledExtensions(sys.argv[1]))


def build():
    import json
    from pathlib import Path

    import renderer
    import workshop

    from hug import _worker
    from hug._async import AsyncBridge
    from hug._registry import bindings

    _worker._handshake("3.0.0-alpha.2+protocol.28")
    session = renderer.Session()
    # The builder selects one reviewed file. The journal has a root page.
    # The records example has exactly two public operations, in this order.
    names = None if bindings(workshop) else ("record", "recent")
    renderer.prepare(session, workshop, Path("workshop.py"), names, AsyncBridge(), ())

    def respond(body):
        if len(body) > 65536:
            raise ValueError("Request too large.")
        reply = session.respond(json.loads(body.decode("utf-8")))
        return json.dumps(reply, allow_nan=False).encode("utf-8")

    return respond


request = build()
