"""Inspect the layout of a narrow device in the installed Linux Flutter editor."""

import argparse
import os
import socket
import sys
import tempfile
import time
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
        base = (HERE / source.name).read_bytes()

        data = b'raise RuntimeError("static only")\n' + base
        source.write_bytes(data)
        layout = root / "hug.layout.toml"
        design = """[visual."activities.py"]
version = 1
blocks = [
    {id="caption",kind="text",text="Field notes",max_width=180},
    {id="history",kind="text",text="HISTORY",min_width=550,max_height=64},
]
""".replace("HISTORY", "Fictional history " * 50)
        layout.write_text(design)
        os.chdir(root)
        with running(launcher, "hug", "design", ".") as child:
            os.chdir(tmp)
            ui = controls("com.example.hug_studio_flutter")
            wait(lambda: ui.find("button", "Close canvas"), "Open canvas")
            pid = next(ui.nodes()).get_process_id()
            try:
                ui.tap("button", "Compare")
                wait(
                    lambda: ui.find("button", "Preview 2 display options"),
                    "Second preview",
                )
                ui.tap("button", "Preview 2 display options")
                ui.tap("button", "Reading order & overflow")
                wait(
                    lambda: ui.find("button", "Horizontal overflow 192 px"),
                    "History overflow",
                )
                ui.tap("button", "1. Field notes")
                wait(
                    lambda: ui.find("button", "Run from block caption"), "Run selection"
                )
            except Exception:
                print(
                    [
                        (n.get_role_name(), (n.get_name() or "")[:140])
                        for n in ui.nodes()
                        if n.get_name()
                    ][:50],
                    flush=True,
                )
                raise
            time.sleep(0.8)
            close_window(pid)
            assert child.wait(timeout=10) == 0
        assert set(root.iterdir()) == {source, layout}
        assert source.read_bytes() == data and layout.read_text() == design
    print("Verified native measurement and selection without running application code.")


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
            sandbox(launcher, projects, scenario="measure")
