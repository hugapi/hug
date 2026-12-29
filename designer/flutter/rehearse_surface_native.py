"""Check the installed surface editor on an isolated KWin display."""

import argparse
import json
import os
import subprocess
import sys
import tempfile
import time
from contextlib import ExitStack
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "flutter"))
from native_smoke import controls, isolate, maximize_window, running, wait


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("launcher", type=Path)
    parser.add_argument("document", type=Path)
    parser.add_argument("--screenshot", type=Path)
    args = parser.parse_args()
    launcher = args.launcher.absolute()
    model = json.loads(args.document.read_bytes())
    model["root"]["children"].append(
        {"kind": "row", "key": "proof_footer", "children": []}
    )
    document = json.dumps(model).encode()
    screenshot = args.screenshot.absolute() if args.screenshot else None
    with tempfile.TemporaryDirectory() as d, ExitStack() as stack:
        isolate(Path(d), stack, width=1320, height=1250)
        os.environ.update(
            TMPDIR=d,
            HUG_PYTHON=str(launcher.with_name("python")),
            PATH=f"{launcher.parent}:/usr/bin:/bin",
        )
        source = Path("surface.json")
        sidecar = Path("surface.style.2.json")
        script = Path("app.py")
        code = b"# Keep me\nraise RuntimeError('Never import')\n"
        script.write_bytes(code)
        source.write_bytes(document)
        ui = controls("com.example.hug_studio_flutter")

        def visible(label):
            return any(label in (item.get_name() or "") for item in ui.nodes())

        def tap(label):
            ui.tap("button", label)

        def set_paper(value):
            # Wait for Flutter's reveal animation before AT-SPI replaces text.
            from gi.repository import Atspi

            if not ui.focused("paper"):
                ui.tap("text", "paper")
            wait(lambda: ui.focused("paper"), "Focus paper token")
            time.sleep(0.5)
            field = ui.find("text", "paper")
            if not Atspi.EditableText.set_text_contents(field, value):
                raise AssertionError("Cannot edit paper")
            wait(lambda: ui.value("paper") == value, "Set paper")

        def review(color):
            set_paper(color)
            tap("Review changes")
            wait(lambda: visible("Check the diff"), "Missing review")

        with running(launcher, "design", "surface.json"):
            maximize_window(
                wait(
                    lambda: ui.find("button", "Save"), "Wait for Studio"
                ).get_process_id()
            )
            time.sleep(0.35)
            tap("proof_footer\nInherit (row)")
            wait(lambda: visible("Popup menu"), "Missing layout menu")
            tap("Column")
            wait(lambda: visible("proof_footer\nColumn"), "Nested selection failed")
            tap("Move estimate earlier")
            wait(lambda: visible("1 · estimate"), "Move estimate")
            ui.enter("label · record.label", "Line item")
            review("#123456")
            wait(lambda: visible("column · proof_footer"), "Missing nested preview")
            if screenshot:
                subprocess.run(
                    ["spectacle", "-b", "-n", "-f", "-o", screenshot],
                    check=True,
                    timeout=12,
                )
            tap("Save")
            wait(sidecar.exists, "No sidecar")
            saved = json.loads(sidecar.read_bytes())
            assert saved["tokens"]["paper"] == "#123456"
            assert saved["orders"] == {"@root": ["estimate", "record", "proof_footer"]}
            assert saved["fields"]["record.label"] == {"label": "Line item"}
            assert saved["layouts"]["proof_footer"] == "column"
            wait(lambda: visible("Saved"), "Missing save confirmation")
            tap("Review undo")
            wait(lambda: visible("Check the diff"), "Missing undo diff")
            tap("Save")
            wait(lambda: not sidecar.exists(), "Undo failed")
            wait(lambda: visible("Saved"), "Missing undo confirmation")
            wait(lambda: visible("row · proof_footer"), "Undo lost inheritance")
            wait(lambda: visible("1 · record"), "Restore order")
            tap("Move estimate earlier")
            wait(lambda: visible("1 · estimate"), "Reorder after undo")
            review("#234567")
            tap("Save")
            wait(sidecar.exists, "No second save")
            wait(lambda: visible("Saved"), "Missing second save confirmation")
        wait(lambda: not list(ui.nodes()), "Close first editor")
        before = sidecar.read_bytes()
        assert source.read_bytes() == document
        with running(launcher, "design", "--native", "surface.json"):
            maximize_window(
                wait(
                    lambda: ui.find("button", "Save"), "Wait for Studio"
                ).get_process_id()
            )
            time.sleep(0.35)
            wait(lambda: ui.value("paper") == "#234567", "Reopen lost value")
            tap("Review undo")
            wait(lambda: visible("Check the diff"), "Missing reopened undo")
            assert sidecar.read_bytes() == before
            tap("Save")
            wait(lambda: not sidecar.exists(), "Undo on reopen failed")
            wait(lambda: visible("Saved"), "Missing undo confirmation")
        wait(lambda: not list(ui.nodes()), "Close undo editor")
        with running(launcher, "design", "surface.json"):
            maximize_window(
                wait(
                    lambda: ui.find("button", "Save"), "Wait for Studio"
                ).get_process_id()
            )
            time.sleep(0.35)
            tap("Review redo")
            wait(lambda: visible("Check the diff"), "Missing reopened redo")
            assert not sidecar.exists()
            tap("Discard draft")
            wait(lambda: visible("Draft discarded"), "Cannot discard redo")
            assert not sidecar.exists()
            tap("Review redo")
            wait(lambda: visible("Check the diff"), "Missing redo after discard")
            tap("Save")
            wait(sidecar.exists, "Redo on reopen failed")
            wait(lambda: visible("Saved"), "Missing redo confirmation")
            assert sidecar.read_bytes() == before
            ui.tap("panel", "Move between groups")
            time.sleep(0.5)
            tap("Component to move")
            tap("record · Root")
            tap("Destination group")
            wait(
                lambda: visible("Popup menu") and visible("New column"),
                "Missing destination menu",
            )
            tap("proof_footer")
            wait(
                lambda: visible("Destination group\nproof_footer"),
                "Missing destination",
            )
            tap("Review move")
            wait(lambda: visible("Check the diff"), "Missing placement review")
            overlay = Path("surface.style.3.json")
            assert not overlay.exists()
            if screenshot:
                subprocess.run(
                    [
                        "spectacle",
                        "-b",
                        "-n",
                        "-f",
                        "-o",
                        screenshot.with_name("placement.png"),
                    ],
                    check=True,
                    timeout=10,
                )
            tap("Save")
            wait(overlay.exists, "Missing placement layer")
            assert json.loads(overlay.read_bytes())["placements"] == {
                "record": ["@root", "proof_footer"]
            }
            wait(lambda: visible("Saved"), "Missing group save")
            tap("Review undo")
            wait(lambda: visible("Check the diff"), "Missing group undo")
            tap("Save")
            wait(lambda: not overlay.exists(), "Group undo failed")
            wait(lambda: visible("Saved"), "Missing group undo confirmation")
            assert sidecar.read_bytes() == before
            ui.tap("panel", "Move between groups")
            wait(lambda: not visible("Component to move"), "Collapse groups")
            set_paper("invalid")
            tap("Review changes")
            wait(lambda: visible("six-digit"), "Missing token error")
            assert ui.value("paper") == "invalid"
            review("#345678")
            source.write_bytes(document + b"\n")
            tap("Save")
            wait(lambda: visible("Files changed"), "No conflict warning")
            assert sidecar.read_bytes() == before
        assert script.read_bytes() == code
        assert source.read_bytes() == document + b"\n"


if __name__ == "__main__":
    main()
