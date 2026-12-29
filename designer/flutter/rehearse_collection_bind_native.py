"""Bind a blank collection sketch to existing Python in isolated KWin."""

import argparse
import os
import socket
import sys
import tempfile
import time
import tomllib
from contextlib import ExitStack
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

TITLE = "Workshop log"
MODULE = "activities.py"
LAYOUT = b"# Keep my workshop settings.\r\n"
SOURCE = b"""from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

Path("imported").touch()


@dataclass
class Activity:
    title: str
    timestamp: datetime = field(default_factory=datetime.now, init=False)


_entries: list[Activity] = []


def create_activity(activity: Activity):
    Path("written").touch()
    _entries.append(activity)


def activities() -> list[Activity]:
    return _entries
""".replace(b"\n", b"\r\n")


def desktop(launcher):
    assert socket.if_nameindex() == [(1, "lo")]
    assert not Path("/run/user").exists()
    assert (
        not {"DISPLAY", "WAYLAND_DISPLAY", "DBUS_SESSION_BUS_ADDRESS"}
        & os.environ.keys()
    )
    from native_smoke import close_window, controls, isolate, running, wait

    with tempfile.TemporaryDirectory() as tmp, ExitStack() as stack:
        isolate(Path(tmp), stack)
        root = Path("/projects")
        source = root / MODULE
        layout = root / "hug.layout.toml"

        def intact(expected=LAYOUT):
            assert (
                set(root.iterdir()) == {source, layout}
                and source.read_bytes() == SOURCE
            )
            assert layout.read_bytes() == expected

        os.chdir(root)
        with running(launcher, "hug", "design", ".") as child:
            os.chdir(tmp)
            ui = controls("com.example.hug_studio_flutter")

            def labels():
                return " ".join(
                    " ".join(n.get_name() or "" for n in ui.nodes()).split()
                )

            def click(label):
                ui.tap("button", label)
                time.sleep(0.35)

            def connect():
                wait(
                    lambda: "Connect Activity" in labels(), "Review existing collection"
                )
                assert "create_activity" in labels() and "activities" in labels()
                assert "Output only · timestamp: datetime" in labels()
                assert not ui.find("button", "Save changes")
                intact()

            try:
                click("Blank canvas")
                click("Add heading")
                ui.enter("Heading text", TITLE)
                assert not list(root.iterdir())
                # The developer adds the same file the sketch would ordinarily produce.
                source.write_bytes(SOURCE)
                layout.write_bytes(LAYOUT)
                click("Add collection")
                ui.enter("Record name", "Activity")
                wait(lambda: MODULE in labels(), "Derived filename")
                click("Open canvas")
                wait(lambda: ui.find("button", "Connect to existing module"), "Draft")
                intact()
                click("Review changes")
                connect()
                click("Cancel")
                click("Connect to existing module")
                connect()
                click("Use these functions")
                wait(lambda: ui.find("button", "Back to sketch"), "Bound preview")
                intact()
                click("Review changes")
                wait(lambda: ui.find("button", "Save changes"), "Review layout")
                review = labels()
                assert "Review hug.layout.toml" in review and TITLE in review
                assert "NotImplementedError" not in review
                intact()
                click("Save changes")
                wait(lambda: layout.read_bytes() != LAYOUT, "Saved presentation")
                saved = layout.read_bytes()
                intact(saved)
                assert saved.startswith(LAYOUT)
                blocks = tomllib.loads(saved.decode())["visual"][MODULE]["blocks"]
                assert any(
                    b.get("kind") == "heading" and b.get("text") == TITLE
                    for b in blocks
                )
                assert {b["target"] for b in blocks if b["kind"] == "tool"} == {
                    f"{MODULE}:create_activity",
                    f"{MODULE}:activities",
                }
                click("Undo")
                wait(lambda: ui.find("button", "Undo layout"), "Undo review")
                intact(saved)
                click("Undo layout")
                wait(lambda: layout.read_bytes() == LAYOUT, "Exact original layout")
                intact()
                click("Redo")
                wait(lambda: ui.find("button", "Redo layout"), "Redo review")
                intact()
                click("Redo layout")
                wait(lambda: layout.read_bytes() == saved, "Exact reviewed layout")
                intact(saved)
            except Exception:
                print(
                    labels()[-2400:],
                    layout.read_bytes() if layout.exists() else None,
                    flush=True,
                )
                raise
            pid = next(ui.nodes()).get_process_id()
            time.sleep(0.85)
            close_window(pid)
            assert child.wait(timeout=10) == 0
        intact(saved)
        print(
            "Verified same-name collection binding, layout-only review and exact history without importing or replacing Python."
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("launcher", type=Path)
    launcher = parser.parse_args().launcher.resolve(strict=True)
    if sys.platform != "linux" or not __debug__:
        parser.error("Use Linux with Python assertions enabled.")
    if HERE == Path("/trial"):
        desktop(launcher)
    else:
        from rehearse_interrupt_native import sandbox

        with tempfile.TemporaryDirectory(dir=launcher.parent) as folder:
            sandbox(launcher, folder, scenario="collection_bind")
            assert (Path(folder) / MODULE).read_bytes() == SOURCE
