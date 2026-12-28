"""Static shortcuts for the launch folder. No client-provided paths or code."""

import hashlib
import json
import secrets
import subprocess
import sys
from pathlib import Path

from ._flutter_project import _catalog, catalog
from ._library import _public

STARTER = '''def greet(name: str = "World") -> str:
    """Welcome someone by name."""
    return f"Hello, {name}!"
'''
FILE = "hello_hug.py"


def guide():
    """Use the same public names and layout exclusions as the project picker."""
    result = {
        "projects": [],
        "create": STARTER,
        "file": FILE,
        "docs": (
            "Start in the folder containing your Python files. Review the source "
            "and imports before opening an app. Use hug ui --project-browser . "
            "to choose a module, or hug web --project-browser . in a browser. "
            "In a trusted project, hug tui . opens the terminal interface. "
            "For command help, run hug --help."
        ),
    }
    try:
        modules = catalog("", picker=True)["modules"]
        for item in modules:
            name = item["name"]
            if not _public(name):
                continue
            if item["kind"] == "source":
                command = f"hug ui {name}.py"
            elif item["kind"] in ("package", "namespace"):
                command = f"hug ui --project-browser . --package {name}"
            else:
                continue
            result["projects"].append({"name": name, "command": command})
    except (KeyError, ValueError, OSError, subprocess.SubprocessError):
        result["notice"] = (
            "Could not list apps. Check project settings and permissions."
        )
    return result


def _examples(target):
    # The same bounded, public input projection as the Flutter form. Never
    # parse docstrings here or pass expected answers to the renderer.
    cli = Path(sys.executable).with_name("hug")
    raw = subprocess.check_output(
        [cli, "inspect", target, "--json", "--form-examples"],
        stdin=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        timeout=15,
    )
    info = json.loads(raw)
    if info.get("target") != target or info.get("public") is not True:
        raise ValueError
    # Keep integer literals exact even on JavaScript clients.
    return [
        {"name": case["name"], "inputs": json.dumps(case["inputs"], ensure_ascii=False)}
        for case in info.get("form_examples", [])
    ]


def _selection(module, name):
    """Describe only current picker entries. Never accept a filename or command."""
    if not module or (name != "" and not _public(name)):
        raise ValueError
    data = catalog(module, picker=True)
    selected = data["selected"]
    if selected["name"] != module:
        raise ValueError
    revision = hashlib.sha256(json.dumps(data, sort_keys=True).encode())
    calls = [entry for entry in data["callables"] if _public(entry["name"])]
    package = selected["kind"] in ("package", "namespace")
    parent = module if package else module.rpartition(".")[0]
    browse = "hug ui --project-browser ." + (f" --package {parent}" if parent else "")
    view = {
        "module": module,
        "revision": revision.hexdigest(),
        "commands": {"Browse": browse},
        "warnings": data["warnings"],
    }
    if not name:
        view["modules"] = [item["name"] for item in data["modules"]]
        view["functions"] = [
            {"name": entry["name"], "doc": entry["doc"]} for entry in calls
        ]
        if not parent and data.get("module_capability") in ("forms", "page"):
            view["commands"]["Open app"] = f"hug ui {module}.py"
        return view

    (entry,) = (item for item in calls if item["name"] == name)
    view.update(
        {
            key: entry.get(key)
            for key in ("name", "signature", "doc", "origin", "fields", "evidence")
        }
    )
    if selected["kind"] == "source" and entry["origin"] == f"{module}.{name}":
        target = module.replace(".", "/") + f".py:{name}"
        commands = {"Inspect": f"hug inspect {target} --types"}
        automatic = any(
            name in section["names"] for section in data.get("module_sections", [])
        )
        if automatic:
            examples = _examples(target)
            if examples:
                if catalog(module, picker=True) != data:
                    raise ValueError
                view["examples"] = examples
                revision.update(json.dumps(examples, sort_keys=True).encode())
                view["revision"] = revision.hexdigest()
        if not parent and automatic:
            commands.update(
                {
                    "Desktop": f"hug ui {target}",
                    "Browser": f"hug web {target}",
                    "Terminal": f"hug tui {target}",
                }
            )
        else:
            commands["Browse"] = browse
        view["commands"] = commands
    return view


class Launcher:
    def __init__(self):
        self.review = None
        self.saved = []

    def remember(self, filename, name):
        """Only retain successful save names for the life of this local session."""
        module = Path(filename).stem
        if _public(module) and _public(name):
            item = {"module": module, "name": name}
            self.saved = [item, *(old for old in self.saved if old != item)][:5]

    def respond(self, message):
        if message.get("action") == "launcher":
            try:
                if set(message) == {"action", "query"}:
                    query = message["query"]
                    if (
                        type(query) is not str
                        or not query.strip()
                        or not query.isprintable()
                        or len(query) > 128
                    ):
                        return {"error": "Enter up to 128 printable characters."}
                    return _catalog("--search", query, "--picker")
                if set(message) == {"action", "module", "name"}:
                    return _selection(message["module"], message["name"])
            except (
                KeyError,
                TypeError,
                ValueError,
                OSError,
                subprocess.SubprocessError,
            ):
                return {
                    "error": "Selection unavailable. Check the source and project settings, then refresh."
                }
        previous, self.review = self.review, None
        if message == {"action": "launcher"}:
            self.review = secrets.token_hex(16)
            data = guide()
            visible = {item["name"] for item in data["projects"]}
            return dict(
                data,
                review=self.review,
                saved_functions=[
                    item for item in self.saved if item["module"] in visible
                ],
            )
        if not previous or message != {"action": "create_project", "review": previous}:
            return {"error": "Review the starter again before saving."}
        try:
            with Path(FILE).open("x", encoding="utf-8", newline="\n") as out:
                out.write(STARTER)
        except FileExistsError:
            return {"error": f"{FILE} already exists. Use a new folder."}
        except OSError:
            return {"error": "Check the launch folder before trying again."}
        self.remember(FILE, "greet")
        return {"saved": FILE}
