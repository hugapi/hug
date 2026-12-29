"""Move a linked group and its nested icon by keyboard in a private Xwayland studio window."""

import argparse
import ctypes as c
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
ICON = "Star icon"
GROUP = "Workshop group"


def desktop(launcher):
    assert socket.if_nameindex() == [(1, "lo")]
    assert (
        not {"DISPLAY", "WAYLAND_DISPLAY", "DBUS_SESSION_BUS_ADDRESS"}
        & os.environ.keys()
    )
    from native_smoke import controls, isolate, running, wait

    with tempfile.TemporaryDirectory() as tmp, ExitStack() as stack:
        isolate(Path(tmp), stack)
        display = ":97"
        stack.enter_context(
            running("Xwayland", display, "-geometry", "1600x1100", "-nolisten", "tcp")
        )
        wait(Path("/tmp/.X11-unix/X97").is_socket, "Private display")
        os.environ.update(DISPLAY=display, GDK_BACKEND="x11")
        x = c.CDLL("libX11.so.6")
        xtest = c.CDLL("libXtst.so.6")
        x.XOpenDisplay.restype = c.c_void_p
        x.XKeysymToKeycode.restype = c.c_ubyte
        conn = c.c_void_p(
            wait(lambda: x.XOpenDisplay(display.encode()), "Private Xwayland")
        )
        stack.callback(x.XCloseDisplay, conn)
        x.XDefaultRootWindow.restype = c.c_ulong
        root = c.c_ulong(x.XDefaultRootWindow(conn))

        def editor():
            parent, outer = c.c_ulong(), c.c_ulong()
            children = c.POINTER(c.c_ulong)()
            count = c.c_uint()
            assert x.XQueryTree(
                conn,
                root,
                c.byref(outer),
                c.byref(parent),
                c.byref(children),
                c.byref(count),
            )
            try:
                for i in range(count.value):
                    win = c.c_ulong(children[i])
                    geom = [c.c_int() for _ in range(6)]
                    if (
                        x.XGetGeometry(
                            conn, win, c.byref(outer), *(c.byref(v) for v in geom)
                        )
                        and geom[2].value > 600
                        and geom[3].value > 400
                    ):
                        return win
            finally:
                x.XFree(children)

        def key(name, down):
            code = x.XKeysymToKeycode(conn, x.XStringToKeysym(name.encode()))
            assert code and xtest.XTestFakeKeyEvent(conn, code, int(down), 0)
            x.XSync(conn, 0)

        def press(name):
            key(name, True)
            key(name, False)
            time.sleep(0.12)

        ui = controls("com.example.hug_studio_flutter")
        from gi.repository import Atspi

        def buttons():
            return [
                (" ".join((n.get_name() or "").split()), n)
                for n in ui.nodes()
                if n.get_role_name() == "button"
            ]

        def focused():
            return [
                title
                for title, n in buttons()
                if n.get_state_set().contains(Atspi.StateType.FOCUSED)
            ]

        def tab_to(label):
            for _ in range(55):
                if focused() == [label]:
                    return
                press("Tab")
            raise AssertionError(f"Missing keyboard target {label}")

        def reorder(label, *, already_dirty=False):
            tab_to(label)
            key("Alt_L", True)
            try:
                # At the upper edge a third Up is a no-op. Two Downs should
                # restore the initial order. Finish by placing the layer first.
                for arrow, index in [
                    ("Up", 1),
                    ("Up", 0),
                    ("Up", 0),
                    ("Down", 1),
                    ("Down", 2),
                    ("Up", 1),
                    ("Up", 0),
                ]:
                    press(arrow)
                    time.sleep(0.2)
                    names = [title for title, _ in buttons()]
                    assert focused() == [label], focused()
                    assert bool(
                        ui.find("button", "Review changes").get_n_actions()
                    ) == (already_dirty or index != 2)
                    assert bool(ui.find("button", "Move up").get_n_actions()) == (
                        index != 0
                    )
                    assert (
                        names.count("Select Library") == 2
                        and "Library Linked group" in names
                    )
                    assert {f: f.read_bytes() for f in ROOT.iterdir()} == initial
                print(
                    label,
                    "kept focus through repeat Up, limit, Down and return",
                    flush=True,
                )
            finally:
                key("Alt_L", False)

        def tap(label):
            ui.tap("button", label)
            time.sleep(0.38)

        initial = {f: f.read_bytes() for f in ROOT.iterdir()}
        os.chdir(ROOT)
        with running(launcher, "hug", "design", "activities.py") as child:
            os.chdir(tmp)
            wait(lambda: ui.find("button", "Select Star icon"), "Loaded icon")
            win = wait(editor, "Studio window")
            x.XSetInputFocus(conn, win, 1, 0)
            x.XSync(conn, 0)
            time.sleep(0.35)
            reorder(GROUP)
            reorder(ICON, already_dirty=True)
            tap("Review changes")
            wait(lambda: ui.find("button", "Save changes"), "Saved layout review")
            assert {f: f.read_bytes() for f in ROOT.iterdir()} == initial
            tap("Save changes")
            layout = ROOT / "hug.layout.toml"
            wait(lambda: layout.read_bytes() != initial[layout], "Save")
            saved = layout.read_bytes()
            expected = tomllib.loads(initial[layout].decode())
            blocks = expected["visual"]["activities.py"]["blocks"]
            blocks.insert(0, blocks.pop(2))
            children = blocks[0]["children"]
            children.insert(0, children.pop(2))
            # AT-SPI child enumeration can retain insertion order after a move.
            # Check reading order and linked targets in the actual saved design.
            assert tomllib.loads(saved.decode()) == expected
            assert {f: f.read_bytes() for f in ROOT.iterdir()} == {
                **initial,
                layout: saved,
            }
            tap("Undo")
            wait(lambda: ui.find("button", "Undo layout"), "Undo review")
            assert layout.read_bytes() == saved
            tap("Undo layout")
            wait(lambda: layout.read_bytes() == initial[layout], "Exact undo")
            print(
                "Original and linked use preserved through save and exact undo.",
                flush=True,
            )
            assert child.poll() is None
        assert {f: f.read_bytes() for f in ROOT.iterdir()} == initial

        # Exercise an independent app with two placements of the same tabs.
        project = Path(tmp) / "tabs"
        project.mkdir()
        (project / "activities.py").write_bytes(initial[ROOT / "activities.py"])
        (project / layout.name).write_bytes((HERE / "linked_tabs.toml").read_bytes())
        os.chdir(project)
        with running(
            launcher.with_name("app-only"), "hug", "ui", "activities.py"
        ) as child:
            os.chdir(tmp)
            ui = controls("org.hugapi.hug_flutter")
            win = wait(editor, "App window")
            x.XSetInputFocus(conn, win, 1, 0)
            x.XSync(conn, 0)

            def visible():
                return " ".join(
                    " ".join(n.get_name() or "" for n in ui.nodes()).split()
                )

            def tabs():
                return [
                    (
                        name,
                        n.get_state_set().contains(Atspi.StateType.FOCUSED),
                        n.get_state_set().contains(Atspi.StateType.SELECTED),
                    )
                    for name, n in buttons()
                    if name in {"Details", "More"}
                ]

            def resize(width):
                x.XMoveResizeWindow(conn, win, 0, 0, width, 1050)
                x.XSync(conn, 0)
                time.sleep(0.4)

            try:
                wait(lambda: visible().count("Bring tools") == 2, "Linked tabs")
                resize(390)
                for _ in range(15):
                    if len(tabs()) == 4 and tabs()[-1][1]:
                        break
                    press("Tab")
                assert tabs()[-1][:2] == ("More", True)
                press("space")
                for width in (390, 1200, 390):
                    resize(width)
                    assert tabs()[-1] == ("More", True, True)
                    assert tabs()[0] == ("Details", False, True)
                    for label in ("Favorite", "Reserve a bench", "Bring tools"):
                        assert visible().count(label) == 1
                key("Shift_L", True)
                try:
                    press("Tab")
                finally:
                    key("Shift_L", False)
                press("space")
                wait(lambda: visible().count("Bring tools") == 2, "Restored tabs")
                assert (
                    "Favorite" not in visible() and "Reserve a bench" not in visible()
                )
                assert child.poll() is None
            except Exception:
                print(tabs(), visible()[:650], flush=True)
                raise
        assert not (project / "imported").exists()
        print(
            "Linked tab focus and independent selections at 150% across 390, 1200 and 390."
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("launcher", type=Path)
    launcher = parser.parse_args().launcher.resolve(strict=True)
    if sys.platform != "linux" or not __debug__:
        parser.error("Use Linux with assertions enabled.")
    if HERE == Path("/trial"):
        desktop(launcher)
    else:
        from rehearse_decorative_native import LAYOUT
        from rehearse_interrupt_native import sandbox

        with tempfile.TemporaryDirectory(dir=launcher.parent) as folder:
            project = Path(folder)
            source = (HERE / "fixtures/activities.py").read_bytes()
            (project / "activities.py").write_bytes(
                b'from pathlib import Path as _Path\n_Path("imported").touch()\n'
                + source
            )
            (project / "hug.layout.toml").write_bytes(
                LAYOUT.replace(
                    b"blocks = [",
                    b"""blocks = [
  {id = "before", kind = "heading", text = "Morning"},
  {id = "after", kind = "text", text = "Drop by"},""",
                )
            )
            sandbox(launcher, folder, scenario="repeat_moves")
