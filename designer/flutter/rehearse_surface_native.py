"""Check the installed surface editor on an isolated KWin display."""

import argparse
import json
import os
import subprocess
import sys
import tempfile
from contextlib import ExitStack
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "flutter"))
from native_smoke import controls, isolate, running, wait


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("launcher", type=Path)
    parser.add_argument("document", type=Path)
    parser.add_argument("--screenshot", type=Path)
    args = parser.parse_args()
    launcher = args.launcher.absolute()
    document = args.document.read_bytes()
    screenshot = args.screenshot.absolute() if args.screenshot else None
    with tempfile.TemporaryDirectory() as d, ExitStack() as stack:
        isolate(Path(d), stack, width=1320, height=930)
        os.environ.update(
            TMPDIR=d,
            HUG_PYTHON=str(launcher.with_name("python")),
            PATH=f"{launcher.parent}:/usr/bin:/bin",
        )
        source = Path("surface.json")
        sidecar = Path("surface.style.json")
        script = Path("app.py")
        code = b"# Keep me\nraise RuntimeError('Never import')\n"
        script.write_bytes(code)
        source.write_bytes(document)
        ui = controls("com.example.hug_studio_flutter")

        def visible(label):
            return any(label in (item.get_name() or "") for item in ui.nodes())

        def tap(label):
            ui.tap("button", label)

        def review(color):
            ui.enter("paper", color)
            tap("Review changes")
            wait(lambda: visible("Check the diff"), "Missing review")

        with running(launcher, "design", "surface.json"):
            review("#123456")
            if screenshot:
                subprocess.run(
                    ["spectacle", "-b", "-n", "-f", "-o", screenshot],
                    check=True,
                    timeout=12,
                )
            tap("Save")
            wait(sidecar.exists, "No sidecar")
            assert json.loads(sidecar.read_bytes())["tokens"]["paper"] == "#123456"
            wait(lambda: visible("Saved"), "Missing save confirmation")
            tap("Review undo")
            wait(lambda: visible("Check the diff"), "Missing undo diff")
            tap("Save")
            wait(lambda: not sidecar.exists(), "Undo failed")
            wait(lambda: visible("Saved"), "Missing undo confirmation")
            review("#234567")
            tap("Save")
            wait(sidecar.exists, "No second save")
        before = sidecar.read_bytes()
        assert source.read_bytes() == document
        with running(launcher, "design", "--native", "surface.json"):
            wait(lambda: ui.value("paper") == "#234567", "Reopen lost value")
            review("#345678")
            source.write_bytes(document + b"\n")
            tap("Save")
            wait(lambda: visible("Files changed"), "No conflict warning")
            assert sidecar.read_bytes() == before
        assert script.read_bytes() == code
        assert source.read_bytes() == document + b"\n"


if __name__ == "__main__":
    main()
