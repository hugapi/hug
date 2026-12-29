"""Move a layer directly into a nested destination and check the independent app."""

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


def desktop(launcher):
    assert socket.if_nameindex() == [(1, "lo")]
    assert (
        not {"DISPLAY", "WAYLAND_DISPLAY", "DBUS_SESSION_BUS_ADDRESS"}
        & os.environ.keys()
    )
    from native_smoke import close_window, controls, isolate, running, wait

    with tempfile.TemporaryDirectory() as tmp, ExitStack() as stack:
        isolate(Path(tmp), stack)
        root = Path("/projects")
        source = root / "activities.py"
        original = Path("/trial/activities.py").read_bytes()
        source.write_bytes(original)
        layout = root / "hug.layout.toml"
        before = Path("/trial/layer_move.toml").read_text()
        layout.write_text(before)
        os.chdir(root)
        with running(launcher, "hug", "design", ".") as child:
            os.chdir(tmp)
            ui = controls("com.example.hug_studio_flutter")

            def click(label):
                ui.tap("button", label)
                time.sleep(0.32)

            try:
                click("Right here")
                click("activities.py › Book › East › Right here")
                click("1. East")
                wait(
                    lambda: ui.find("button", "Run from block east"),
                    "Parent destination",
                )
                assert layout.read_text() == before
                click("Morning tasks")
                pid = next(ui.nodes()).get_process_id()
                click("Move layer")
                click("Destination")
                click("1. Book / 1. East")
                click("Move here")
                wait(lambda: ui.find("button", "Move to top level"), "Inside column")
                click("Undo")
                click("Redo")
                click("Review changes")
                assert layout.read_text() == before
                click("Save changes")
                wait(lambda: layout.read_text() != before, "Layout")
                (book,) = tomllib.loads(layout.read_text())["visual"]["activities.py"][
                    "blocks"
                ]
                assert book["children"][0]["children"][1] == {
                    "id": "intro",
                    "kind": "heading",
                    "text": "Morning tasks",
                    "variants": {"narrow": {"visible": False}},
                }
                assert source.read_bytes() == original
                assert set(root.iterdir()) == {source, layout}
            except Exception:
                print(
                    [
                        (n.get_role_name(), (n.get_name() or "")[:65])
                        for n in ui.nodes()
                        if n.get_role_name() == "button"
                    ][-70:],
                    flush=True,
                )
                raise
            time.sleep(0.85)
            close_window(pid)
            assert child.wait(timeout=10) == 0
        os.chdir(root)
        with running(
            launcher.with_name("app-only"), "hug", "ui", "activities.py"
        ) as child:
            os.chdir(tmp)
            ui = controls("org.hugapi.hug_flutter")
            wait(
                lambda: any(
                    "Morning tasks" in (node.get_name() or "") for node in ui.nodes()
                ),
                "Wide heading",
            )
            assert source.read_bytes() == original
            pid = next(ui.nodes()).get_process_id()
            time.sleep(0.85)
            close_window(pid)
            assert child.wait(timeout=10) == 0
    print(
        "Verified native parent selection, nested move, undo, redo and standalone rendering."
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

        with tempfile.TemporaryDirectory(dir=launcher.parent) as projects:
            sandbox(launcher, projects, scenario="move")
