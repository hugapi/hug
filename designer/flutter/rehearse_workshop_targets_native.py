"""Inspect saved workshop target rules in private native studio and its Linux app.

Use the same Python environment as rehearse_workshop_targets.py for the fixture.
"""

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
ROOT = Path("/projects")
HEADING = "Workshop log"
CAPTION = "Keep one entry per repair."
WIDE = "Task · Title (required)"
NARROW = "Job (required)"
# Exact settings from rehearse_workshop_targets.edit().
LAYOUT = """[visual."file.py"]
version = 1
blocks = [
  { id = "text_1", kind = "text", text = "Keep one entry per repair.", variants = { narrow = { visible = false } } },
  { id = "heading_1", kind = "heading", text = "Workshop log" },
  { id = "tool_0_1", inputs = { "task.title" = { narrow = { label = "Job" } } }, kind = "tool", target = "file.py:record" },
]
[appearance."file.py"]
version = 1
rules = { narrow = { spacing = 32 } }
"""


def desktop(launcher):
    assert socket.if_nameindex() == [(1, "lo")]
    assert (
        not {"DISPLAY", "WAYLAND_DISPLAY", "DBUS_SESSION_BUS_ADDRESS"}
        & os.environ.keys()
    )
    from native_smoke import close_window, controls, isolate, running, wait

    with tempfile.TemporaryDirectory() as tmp, ExitStack() as stack:
        isolate(Path(tmp), stack)
        ui = controls("com.example.hug_studio_flutter")

        initial = {file: file.read_bytes() for file in ROOT.iterdir()}

        def all_labels():
            return [
                " ".join((node.get_name() or "").split())
                for node in ui.nodes()
                if node.get_name()
            ]

        def button(label):
            ui.tap("button", label)
            time.sleep(0.35)

        os.chdir(ROOT)
        with running(launcher, "hug", "design", "file.py") as child:
            os.chdir(tmp)
            wait(lambda: ui.find("button", "Select Record"), "Workshop preview")
            button("Compare")
            time.sleep(0.65)
            labels = all_labels()
            assert labels.count("Select Record") == 2
            assert (
                labels.count("Select " + CAPTION) == 1
                and labels.count("Select " + HEADING) == 2
            )
            split = labels.index("Preview 2 style sources")
            assert WIDE in labels[:split] and NARROW in labels[split:]
            assert "Select " + CAPTION in labels[:split]
            for index in (1, 2):
                button(f"Preview {index} style sources")
                text = " ".join(all_labels())
                if index == 1:
                    assert (
                        "Automatic appearance. No matching style rules." in text
                        and "Spacing · 32 px" not in text
                    )
                else:
                    assert "Spacing · 32 px file.py · narrow Inherits automatic" in text
                button("Close")
            button("Select Field task.title")
            for index in (1, 2):
                button(f"Preview {index} style sources")
                text = " ".join(all_labels())
                assert "Selected input · task.title" in text
                if index == 1:
                    assert "Field label · Task · Title Automatic · shared" in text
                else:
                    assert "Field label · Job task.title · narrow" in text
                    assert "Inherits Task · Title from Automatic · shared" in text
                button("Close")
            close_window(next(ui.nodes()).get_process_id())
            assert child.wait(timeout=10) == 0
        assert {file: file.read_bytes() for file in ROOT.iterdir()} == initial
        print(
            "Both panes matched saved labels, visibility and style sources without imports.",
            flush=True,
        )

        # The editor above runs directly under private KWin. In virtual
        # sessions without compositing, even a plain GTK Wayland window can
        # acknowledge configure and report a resized AT-SPI frame while the
        # first frame callback remains pending and its buffers never resize.
        # Use private Xwayland for the app and check both client and AX widths.
        display = ":97"
        stack.enter_context(
            running("Xwayland", display, "-geometry", "1440x960", "-nolisten", "tcp")
        )
        wait(Path("/tmp/.X11-unix/X97").is_socket, "Private Xwayland")
        os.environ.update(DISPLAY=display, GDK_BACKEND="x11")
        x = c.CDLL("libX11.so.6")
        x.XOpenDisplay.restype = c.c_void_p
        connection = c.c_void_p(
            wait(lambda: x.XOpenDisplay(display.encode()), "Open disposable display")
        )
        stack.callback(x.XCloseDisplay, connection)
        x.XDefaultRootWindow.restype = c.c_ulong
        root = c.c_ulong(x.XDefaultRootWindow(connection))

        def client_size(win):
            outer = c.c_ulong()
            values = [c.c_int() for _ in range(6)]
            if x.XGetGeometry(
                connection, win, c.byref(outer), *(c.byref(v) for v in values)
            ):
                return values[2].value, values[3].value
            return 0, 0

        def find_window():
            parent, outer = c.c_ulong(), c.c_ulong()
            children = c.POINTER(c.c_ulong)()
            count = c.c_uint()
            assert x.XQueryTree(
                connection,
                root,
                c.byref(outer),
                c.byref(parent),
                c.byref(children),
                c.byref(count),
            )
            try:
                for index in range(count.value):
                    win = c.c_ulong(children[index])
                    width, height = client_size(win)
                    if width > 600 and height > 400:
                        return win
            finally:
                x.XFree(children)

        ui = controls("org.hugapi.hug_flutter")
        os.chdir(ROOT)
        with running(launcher.with_name("app-only"), "hug", "ui", "file.py") as child:
            os.chdir(tmp)
            wait(lambda: ui.find("text", WIDE), "Title")
            window = wait(find_window, "App window")
            x.XSetInputFocus(connection, window, 1, 0)
            x.XSync(connection, 0)
            xtest = c.CDLL("libXtst.so.6")

            def press(name):
                code = x.XKeysymToKeycode(connection, x.XStringToKeysym(name.encode()))
                assert code
                for down in (1, 0):
                    assert xtest.XTestFakeKeyEvent(connection, code, down, 0)
                x.XSync(connection, 0)
                time.sleep(0.15)

            ui.enter(WIDE, "Replace belt")
            ui.enter("Task · Notes", "Spare in drawer B")
            from gi.repository import Atspi

            frame = ui.find("frame", "Application")
            frame.get_application().set_cache_mask(Atspi.Cache.NONE)
            wait(lambda: "Recent No entries yet." in all_labels(), "Empty history")
            for width in (390, 1100, 599, 600):
                x.XMoveResizeWindow(connection, window, 0, 0, width, 900)
                x.XSync(connection, 0)
                assert client_size(window) == (width, 900)
                wait(
                    lambda w=width: Atspi.Component.get_size(frame).x == w,
                    f"Width {width}",
                )
                field, absent = (NARROW, WIDE) if width < 600 else (WIDE, NARROW)
                wait(lambda f=field: ui.find("text", f), field)
                labels = all_labels()
                assert absent not in labels
                print(width, field, flush=True)
                assert (CAPTION in labels) == (width >= 600)
                assert (
                    ui.value(field) == "Replace belt"
                    and ui.value("Task · Notes") == "Spare in drawer B"
                )
            assert "Recent No entries yet." in all_labels()
            button("Task · Station")
            button("Lathe")
            for attempt in range(15):
                if (
                    ui.find("button", "Record")
                    .get_state_set()
                    .contains(Atspi.StateType.FOCUSED)
                ):
                    break
                press("Tab")
            else:
                raise AssertionError("Tab never reached Record")
            assert "Recent No entries yet." in all_labels()
            press("space")
            wait(lambda: "Title, Replace belt" in all_labels(), "Saved row")
            labels = all_labels()
            for label in (
                "Saved task 1.",
                "Title, Replace belt",
                "Station, Lathe",
                "Notes, Spare in drawer B",
            ):
                assert labels.count(label) == 1, label
            print(
                "Independent native app preserved drafts across four widths and showed one saved row.",
                flush=True,
            )
            assert child.poll() is None
        assert (ROOT / "imported").is_file()
        assert (ROOT / "workshop.sqlite3").is_file()
        assert all(path.read_bytes() == value for path, value in initial.items())


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("launcher", type=Path)
    launcher = parser.parse_args().launcher.resolve(strict=True)
    if sys.platform != "linux" or not __debug__:
        parser.error("Use Linux with assertions enabled.")
    if HERE == Path("/trial"):
        desktop(launcher)
    else:
        from rehearse_interrupt_native import sandbox
        from rehearse_workshop import fixture

        with tempfile.TemporaryDirectory(dir=launcher.parent) as folder:
            root = Path(folder)
            fixture(root)
            (root / "hug.layout.toml").write_text(LAYOUT)
            sandbox(launcher, folder, scenario="workshop_targets")
