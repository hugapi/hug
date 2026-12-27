"""Review captions and heading levels in private KWin, then measure installed output."""

import argparse
import ctypes as c
import os
import socket
import sys
import tempfile
import time
from contextlib import ExitStack
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

SOURCE = b"""from pathlib import Path

import hug

Path("imported").touch()


def send_note(text: str):
    Path("sent").touch()


@hug.page("/")
def compose():
    # Keep this as one line.
    return hug.column(hug.heading('Workshop'), hug.form(send_note))
"""
CAPTION = b'button="Post message"'
LEVEL = b"level=3"
NAMED = SOURCE.replace(b"send_note))", b"send_note, " + CAPTION + b"))")
STYLED = NAMED.replace(b"'Workshop')", b"'Workshop', " + LEVEL + b")")
HEADING = SOURCE.replace(b"'Workshop')", b"'Workshop', " + LEVEL + b")")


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
        source = root / "compose.py"
        source.write_bytes(SOURCE)

        def describe(ui):
            print(
                [
                    (n.get_role_name(), (n.get_name() or "")[:90])
                    for n in ui.nodes()
                    if n.get_name()
                ][-50:],
                flush=True,
            )

        def close(child, ui):
            pid = next(ui.nodes()).get_process_id()
            time.sleep(0.85)
            close_window(pid)
            assert child.wait(timeout=10) == 0
            wait(lambda: not list(ui.nodes()), "Exit")

        display = ":97"
        stack.enter_context(
            running("Xwayland", display, "-geometry", "1440x960", "-nolisten", "tcp")
        )
        wait(Path("/tmp/.X11-unix/X97").is_socket, "Private Xwayland")
        from PIL import ImageGrab

        x = c.CDLL("libX11.so.6")
        x.XOpenDisplay.restype = c.c_void_p
        conn = c.c_void_p(
            wait(lambda: x.XOpenDisplay(display.encode()), "Private display")
        )
        stack.callback(x.XCloseDisplay, conn)

        def heading_height():
            # Measure only the first ink band, above the full-width form.
            # The isolated X display has one undecorated app and no user windows.
            with ImageGrab.grab(xdisplay=display) as frame:
                pixels = frame.load()
                ink = []
                for y in range(140):
                    count = sum(pixels[i, y] != pixels[0, y] for i in range(10, 1200))
                    if count > 600:
                        return ink[-1] - ink[0] + 1 if ink and ink[-1] < y - 1 else None
                    if count:
                        ink.append(y)
            return None

        def measure(caption):
            os.environ.update(DISPLAY=display, GDK_BACKEND="x11")
            with tempfile.TemporaryDirectory(dir=tmp) as app:
                module = Path(app) / source.name
                module.write_bytes(source.read_bytes())
                os.chdir(app)
                with running(
                    launcher.with_name("app-only"), "hug", "ui", module.name
                ) as child:
                    os.chdir(tmp)
                    ui = controls("org.hugapi.hug_flutter")

                    try:
                        wait(lambda: ui.find("button", caption), caption)
                        wait(lambda: ui.find("heading", "Workshop"), "Workshop heading")
                        height = wait(heading_height, "Rendered heading")
                        assert height > 0
                    except Exception:
                        describe(ui)
                        raise
                    assert child.poll() is None
                os.environ.pop("DISPLAY")
                os.environ["GDK_BACKEND"] = "wayland"
                assert (Path(app) / "imported").exists() and not (
                    Path(app) / "sent"
                ).exists()
                return height

        default = measure("Send Note")
        os.chdir(root)
        with running(launcher, "hug", "design", source.name) as child:
            os.chdir(tmp)
            ui = controls("com.example.hug_studio_flutter")

            def click(label, role="button"):
                ui.tap(role, label)
                time.sleep(0.3)

            def review(token, expected, *, undo=False):
                before = source.read_bytes()
                click("Undo" if undo else "Review Python")
                wait(lambda: ui.find("button", "Save changes"), "Review")
                wait(
                    lambda: any(
                        token.decode() in (n.get_name() or "") for n in ui.nodes()
                    ),
                    "Reviewed keyword",
                )
                assert source.read_bytes() == before and set(root.iterdir()) == {source}
                click("I reviewed", "check box")
                click("Save changes")
                wait(lambda: source.read_bytes() == expected, "Approved Python")
                wait(
                    lambda: ui.find("button", "Redo" if undo else "Undo"),
                    "Reviewable inverse",
                )

            try:
                click("Add button caption")
                ui.enter("Button caption", "Post message")
                review(CAPTION, NAMED)
                click("Heading level")
                click("Level")
                click("Level 3")
                review(LEVEL, STYLED)
                click("Heading level")
                click("Use default level · 1", "check box")
                review(LEVEL, NAMED)
                review(LEVEL, STYLED, undo=True)
                click("Edit button")
                click("Use default caption · Send Note", "check box")
                review(CAPTION, HEADING)
                review(CAPTION, STYLED, undo=True)
            except Exception:
                describe(ui)
                print(source.read_bytes()[-180:], flush=True)
                raise
            close(child, ui)
        assert set(root.iterdir()) == {source} and source.read_bytes() == STYLED
        smaller = measure("Post message")
        assert smaller < default, (smaller, default)
        print(
            f"Verified native captions, reset and undo, heading height {default} to {smaller}, no submissions."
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
            sandbox(launcher, folder, scenario="caption")
            assert (Path(folder) / "compose.py").read_bytes() == STYLED
