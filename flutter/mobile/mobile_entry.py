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
    from mobile_selection import names, review

    from hug import _worker
    from hug._async import AsyncBridge

    _worker._handshake("3.0.0-alpha.2+protocol.28")
    session = renderer.Session()
    path = Path(workshop.__file__)
    presentation = {}
    if review:
        import ast

        from hug.rendering import scan, select_surface

        tree = ast.parse(workshop.__loader__.get_source(workshop.__name__))
        plan = select_surface(scan(path, tree=tree), "ui")
        if plan.mode != "inferred":
            raise ValueError("Expected ordinary functions.")
        presentation["surface_plan"] = plan.narrow(names)
    renderer.prepare(
        session, workshop, Path("workshop.py"), names, AsyncBridge(), (), presentation
    )

    def respond(body):
        if len(body) > 65536:
            raise ValueError("Request too large.")
        reply = session.respond(json.loads(body.decode("utf-8")))
        return json.dumps(reply, allow_nan=False).encode("utf-8")

    return respond


request = build()
