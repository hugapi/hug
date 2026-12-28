"""Static shortcuts for the launch folder. No client-provided paths or code."""

import secrets
import subprocess
from pathlib import Path

from ._flutter_project import catalog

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
            if not name.isidentifier() or name.startswith("_"):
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


class Launcher:
    def __init__(self):
        self.review = None

    def respond(self, message):
        previous, self.review = self.review, None
        if message == {"action": "launcher"}:
            self.review = secrets.token_hex(16)
            return dict(guide(), review=self.review)
        if not previous or message != {"action": "create_project", "review": previous}:
            return {"error": "Review the starter again before saving."}
        try:
            with Path(FILE).open("x", encoding="utf-8", newline="\n") as out:
                out.write(STARTER)
        except FileExistsError:
            return {"error": f"{FILE} already exists. Use a new folder."}
        except OSError:
            return {"error": "Check the launch folder before trying again."}
        return {"saved": FILE}
