"""Run in a separate system Python with GI. Only the installed hug runs the app."""

import json
import os
import sys
import tempfile
from contextlib import ExitStack
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "flutter"))
from native_smoke import controls, isolate, running, wait


def exercise(cost):
    nodes, find, tap, _, value, enter = controls("org.hugapi.hug_flutter")

    def submit(expected):
        tap("button", "Quote Shipping")
        if isinstance(expected, dict):
            expected = json.dumps(expected, indent=2)
        wait(lambda: find("panel", expected), expected)
        if any("Internal courier failure" in (n.get_name() or "") for n in nodes()):
            raise AssertionError("Internal error displayed")

    failure = "Could not confirm the result. Check the outcome before trying again."
    tap("button", "Load example")
    tap("button", "Negative")
    wait(lambda: value("Weight") == "-1", "Load negative weight")
    wait(lambda: find("panel", "No submission yet."), "Prefill without running")
    submit(failure)
    enter("Weight", "10")
    submit({"cost": 12.5, "note": None})
    enter("Weight", "heavy")
    submit("weight must be a finite number.")
    enter("Weight", "99")
    submit(failure)
    enter("Weight", "10")
    tap("check box", "International")
    submit({"cost": cost, "note": None})
    tap("check box", "International")
    tap("button", "Service")
    tap("button", "Express")
    wait(lambda: find("button", "Service\nExpress"), "Express")
    tap("check box", "Use null for Note")

    def editable():
        field = find("text", "Note")
        return field and any(
            field.get_action_name(i) == "Tap" for i in range(field.get_n_actions())
        )

    wait(editable, "Editable note")
    enter("Note", "Box")
    submit({"cost": 17.5, "note": "Box"})


if __name__ == "__main__":
    project = Path.cwd()
    with tempfile.TemporaryDirectory() as scratch, ExitStack() as stack:
        isolate(scratch, stack)
        os.chdir(project)
        stack.enter_context(running(sys.argv[1], "ui", "quote_shipping"))
        exercise(float(sys.argv[2]))
