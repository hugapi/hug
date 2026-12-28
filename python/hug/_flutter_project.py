"""Browse local modules through Rust, then bind one reviewed module to the session."""

import json
import secrets
import subprocess
import sys
import threading
from pathlib import Path

from ._library import _public


def module_name(filename):
    """Only accept the exact project-relative spelling reviewed by Rust."""
    if not filename.endswith(".py"):
        raise ValueError
    parts = filename[:-3].split("/")
    if not all(map(_public, parts)):
        raise ValueError
    return ".".join(parts)


def _catalog(*args, root="."):
    cli = Path(sys.executable).with_name("hug")
    result = subprocess.check_output(
        [cli, "library", *args, "--root", root, "--json"],
        stdin=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        timeout=15,
    )
    data = json.loads(result)
    if data["version"] != 1:
        raise ValueError
    return data


def reviewed_library(root, target, review, types):
    """Resolve exactly one trusted library member in this process."""
    from . import _library, _worker

    module, name = _library._selection(target)
    base = Path(root).resolve(strict=True)
    data = _catalog(target, root=base)
    if (
        not review
        or data["target"] != target
        or data["module"] != module
        or data["function"] != name
        or data["kind"] not in ("project", "stdlib", "installed")
    ):
        raise ValueError
    (entry,) = (c for c in data["callables"] if c["name"] == name)
    if entry.get("review") != review:
        raise ValueError
    if entry.get("requires_own_interface") is not False:
        raise PermissionError
    if data["kind"] == "project":
        _worker._use_live_source(base)
        sys.path.insert(0, str(base))
    # resolve rechecks live origins, re-exports, registrations and scalar
    # types. The selected callable also rechecks registrations on each use.
    return _library.resolve(base, target, types=types, origin=entry["origin"])


def catalog(module, *, picker=False):
    if type(module) is not str or (module and not all(map(_public, module.split(".")))):
        raise ValueError
    options = ("--picker",) if picker else ()
    data = _catalog(module, "--project", *options)
    if (
        data["kind"] != "project"
        or data["target"] != module
        or data["module"] != module
        or data["function"] is not None
    ):
        raise ValueError
    return data


class Project:
    def __init__(self, activate, *, package=""):
        if package and (catalog(package, picker=True).get("selected") or {}).get(
            "kind"
        ) not in (
            "package",
            "namespace",
        ):
            raise ValueError("Choose a public project package.")
        self.package = package
        self.activate = activate
        self.session = None
        self.review = None
        self.lock = threading.Lock()

    def respond(self, message):
        with self.lock:
            if self.session is not None:
                return self.session.respond(message)
            if self.activate is None:
                return {"error": "Close and reopen the project before trying again."}
            review, self.review = self.review, None
            try:
                if message == {"action": "open"}:
                    return self._browse(self.package)
                if (
                    set(message) == {"action", "module"}
                    and message["action"] == "browse"
                ):
                    return self._browse(message["module"])
                if (
                    set(message) == {"action", "query"}
                    and message["action"] == "search"
                ):
                    query = message["query"]
                    if (
                        type(query) is str
                        and query.strip()
                        and query.isprintable()
                        and len(query) <= 128
                    ):
                        options = ("--package", self.package) if self.package else ()
                        results = _catalog("--search", query, "--picker", *options)
                        return {
                            "project": {
                                "query": query,
                                "scope": self.package,
                                "matches": results["matches"],
                                "skipped": results["skipped"],
                                "truncated": results["truncated"],
                            }
                        }
                if (
                    review is not None
                    and message
                    == {"action": "activate", "review": review[0], "trusted": True}
                    and message["trusted"] is True
                ):
                    _, filename, previous = review
                    if catalog(previous["module"], picker=True) != previous:
                        return {"error": "Source changed. Refresh and review it again."}
                    # No repeat imports after a failed startup with unknown effects.
                    activate, self.activate = self.activate, None
                    try:
                        self.session = activate(filename, previous["module_review"])
                        return self.session.respond({"action": "open"})
                    except Exception:  # noqa: BLE001 - exceptions may contain user data
                        return {
                            "error": "Could not start this module. Check its imports, supported controls and access rules before reopening."
                        }
            except (
                KeyError,
                OSError,
                TypeError,
                ValueError,
                subprocess.SubprocessError,
            ):
                pass
            return {
                "error": "Cannot read that selection. Refresh the project and review it again."
            }

    def _inside(self, name):
        return type(name) is str and (
            not self.package
            or name == self.package
            or name.startswith(self.package + ".")
        )

    def _browse(self, module):
        if not self._inside(module):
            raise ValueError
        data = catalog(module, picker=True)
        view = {
            "module": module,
            "scope": self.package,
            "modules": data["modules"],
            "warnings": data["warnings"],
            "callables": [
                {
                    key: call.get(key)
                    for key in (
                        "name",
                        "signature",
                        "doc",
                        "evidence",
                        "origin",
                        "authored_surfaces",
                    )
                }
                for call in data["callables"]
                if self._inside(call.get("origin", ""))
            ],
        }
        if data.get("root_requires_context"):
            view["requires_context"] = True
        elif (
            (data["selected"] or {}).get("kind") == "source"
            and data.get("module_review")
            and data.get("module_capability") in ("forms", "page")
        ):
            ticket = secrets.token_hex(16)
            filename = module.replace(".", "/") + ".py"
            view.update(
                review=ticket,
                file=filename,
                capability=data["module_capability"],
                sections=data.get("module_sections", []),
                initializers=[
                    entry["module"].replace(".", "/") + "/__init__.py"
                    for entry in data["revisions"]
                    if entry["kind"] == "source"
                    and module.startswith(entry["module"] + ".")
                ],
            )
            if (
                data["module_capability"] == "forms"
                and data.get("module_sections") == []
                and (data.get("visual") or {}).get("version") == 1
            ):
                view["content_only"] = True
                view["initializers"] = []
            self.review = (ticket, filename, data)
        return {"project": view}
