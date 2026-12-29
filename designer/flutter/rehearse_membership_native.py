"""Rehearse restoring an automatic reader and writer in a private Linux desktop.

Use the host Python environment of rehearse_refresh.py for its exact fixture.
Supply a disposable studio test launcher with an app-only sibling.
"""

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
ROOT = Path("/projects")
SOURCE = ROOT / "file.py"
LAYOUT = ROOT / "hug.layout.toml"
CURATED = b"""[visual."file.py"]
version = 1
members = ["file.py:stock"]
"""


def labels(ui):
    return " ".join(" ".join(n.get_name() or "" for n in ui.nodes()).split())


def review(launcher, tmp):
    from native_smoke import close_window, controls, running, wait

    original = SOURCE.read_bytes()
    LAYOUT.write_bytes(CURATED)

    def unchanged():
        assert set(ROOT.iterdir()) == {SOURCE, LAYOUT}
        assert SOURCE.read_bytes() == original and LAYOUT.read_bytes() == CURATED

    def saved():
        if not LAYOUT.exists():
            return True
        visual = tomllib.loads(LAYOUT.read_text()).get("visual", {})
        return "members" not in visual.get("file.py", {})

    os.chdir(ROOT)
    with running(launcher, "hug", "design", SOURCE.name) as child:
        os.chdir(tmp)
        ui = controls("com.example.hug_studio_flutter")

        def tap(label):
            ui.tap("button", label)
            time.sleep(0.35)

        def effects():
            wait(
                lambda: "Opening the app can call file.py:stock." in labels(ui),
                "Opening read disclosure",
            )
            assert (
                "Refresh file.py:stock after a successful submission to file.py:register."
                in labels(ui)
            )
            assert "private-example" not in labels(ui)
            unchanged()

        def automatic():
            switch = wait(
                lambda: next(
                    (
                        node
                        for node in ui.nodes()
                        if node.get_name() == "Curated membership"
                        and node.get_n_actions()
                    ),
                    None,
                ),
                "Curated membership",
            )
            ui.tap(switch.get_role_name(), "Curated membership")
            effects()
            assert "Tools that will reappear file.py:register" in labels(ui)

        try:
            automatic()
            pid = next(ui.nodes()).get_process_id()
            tap("Cancel")
            unchanged()
            assert not ui.find("button", "Review changes").get_n_actions()
            automatic()
            tap("Use automatic")
            unchanged()
            for cancel in (True, False):
                tap("Review changes")
                effects()
                assert (
                    "Automatic membership includes new eligible functions."
                    in labels(ui)
                )
                if cancel:
                    tap("Cancel")
                    unchanged()
            tap("Save changes")
            wait(saved, "Saved automatic membership")
            wait(lambda: not ui.find("button", "Save changes"), "Review closed")
            after = LAYOUT.read_bytes() if LAYOUT.exists() else None
            for direction, inverse in (("Undo", "Redo"), ("Redo", "Undo")):
                for confirm in (False, True):
                    tap(direction)
                    action = direction + " layout"
                    wait(lambda action=action: ui.find("button", action), action)
                    notice = labels(ui)
                    assert "Module · file.py" in notice, notice
                    if direction == "Undo":
                        assert (
                            saved()
                            and "Automatic reads for file.py:stock stop" in notice
                        ), notice
                    else:
                        effects()
                    tap(action if confirm else "Cancel")
                    expected = inverse if confirm else direction
                    wait(
                        lambda expected=expected: ui.find("button", expected), expected
                    )
                    if expected == "Redo":
                        unchanged()
                    else:
                        assert (
                            LAYOUT.read_bytes() if LAYOUT.exists() else None
                        ) == after
                    assert set(ROOT.iterdir()) <= {SOURCE, LAYOUT}
        except Exception:
            print(labels(ui)[-2350:], flush=True)
            raise
        time.sleep(0.8)
        close_window(pid)
        assert child.wait(timeout=10) == 0
    assert SOURCE.read_bytes() == original and saved()
    assert set(ROOT.iterdir()) <= {SOURCE, LAYOUT}


def exercise(app, tmp):
    from native_smoke import close_window, controls, running, wait

    trace = ROOT / "trace"
    os.chdir(ROOT)
    with running(app, "hug", "ui", SOURCE.name) as child:
        os.chdir(tmp)
        ui = controls("org.hugapi.hug_flutter")
        try:
            wait(lambda: "No entries yet." in labels(ui), "Initial stock read")
            pid = next(ui.nodes()).get_process_id()
            assert trace.read_bytes() == b"r"
            for value, notice, expected in (
                ("bad", "Choose a valid part.", b"r"),
                ("Oak", "Oak", b"rwr"),
            ):
                ui.enter("Item", value)
                time.sleep(0.3)
                ui.tap("button", "Register")
                wait(
                    lambda notice=notice, expected=expected: (
                        notice in labels(ui) and trace.read_bytes() == expected
                    ),
                    notice,
                )
        except Exception:
            print(labels(ui)[-1600:], flush=True)
            raise
        time.sleep(0.8)
        close_window(pid)
        assert child.wait(timeout=10) == 0
    assert trace.read_bytes() == b"rwr"


def desktop(launcher):
    assert socket.if_nameindex() == [(1, "lo")]
    assert (
        not {"DISPLAY", "WAYLAND_DISPLAY", "DBUS_SESSION_BUS_ADDRESS"}
        & os.environ.keys()
    )
    from native_smoke import isolate

    with tempfile.TemporaryDirectory() as tmp, ExitStack() as stack:
        isolate(Path(tmp), stack)
        review(launcher, tmp)
        exercise(launcher.with_name("app-only"), tmp)
    print(
        "Reviewed both reader effects without imports. Standalone launch read once, rejected input did not write or refresh, and a valid submission wrote and refreshed once."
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
        from rehearse_refresh import LINKED

        with tempfile.TemporaryDirectory(dir=launcher.parent) as folder:
            source = Path(folder) / SOURCE.name
            source.write_bytes(LINKED)
            sandbox(launcher, folder, scenario="membership")
            assert source.read_bytes() == LINKED
