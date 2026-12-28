"""Measure standalone native Flutter geometry on a disposable Xwayland display."""

import ctypes as c
import os
import socket
import sys
import tempfile
from contextlib import ExitStack
from itertools import groupby
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))


def desktop(launcher):
    assert socket.if_nameindex() == [(1, "lo")]
    assert not os.getenv("DISPLAY") and not os.getenv("WAYLAND_DISPLAY")
    from native_smoke import controls, isolate, running, wait
    from PIL import ImageGrab

    with tempfile.TemporaryDirectory() as tmp, ExitStack() as stack:
        isolate(Path(tmp), stack)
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
                    args = [c.c_int() for _ in range(6)]
                    if (
                        x.XGetGeometry(
                            connection, win, c.byref(outer), *(c.byref(v) for v in args)
                        )
                        and args[2].value > 600
                        and args[3].value > 400
                    ):
                        return win
            finally:
                x.XFree(children)

        folder = Path("/projects")
        if (folder / "inventory.py").exists():
            os.chdir(folder)
            stack.enter_context(
                running(launcher.with_name("app-only"), "hug", "ui", "inventory.py")
            )
            os.chdir(tmp)
            ui = controls("org.hugapi.hug_flutter")
            window = wait(find_window, "Flutter inventory window")

            def visible():
                return " ".join(
                    " ".join(n.get_name() or "" for n in ui.nodes()).split()
                )

            def resize(width):
                x.XMoveResizeWindow(connection, window, 0, 0, width, 900)
                x.XSync(connection, 0)

            def chosen():
                tree = visible()
                return (
                    "3 · Hinge" in tree and "2031-05-04" in tree and "Units 31" in tree
                )

            try:
                resize(1100)
                ui.tap("button", "Choose a record")
                ui.tap("button", "3 · Hinge")
                wait(chosen, "Third matching label")
                for width in [390, 1100, 599, 600, 390]:
                    resize(width)
                    if width < 600:
                        wait(
                            lambda: (
                                "2031-05-02" in visible() and "Units" not in visible()
                            ),
                            "Cards",
                        )
                    else:
                        wait(chosen, "Selection restored")
                ui.tap("button", "Refresh")
                calls = folder / "calls"
                wait(
                    lambda: calls.read_text().splitlines() == ["read", "read"],
                    "Second read",
                )
                resize(1100)
                wait(
                    lambda: ui.find("button", "Choose a record"), "New snapshot cleared"
                )
                assert "Clear selection" not in visible()
                assert calls.read_text().splitlines() == ["read", "read"]
                print(
                    "Native responsive selection and replacement passed, two reads, no writes."
                )
            except Exception:
                print(visible()[:600], flush=True)
                raise
            return
        (folder / "activities.py").write_bytes((HERE / "activities.py").read_bytes())
        # A divider fills its slot. Use one in each occupied row slot and
        # one inside the padded column to measure bounds without theme colors.
        layout = (
            (HERE / "proportions.toml")
            .read_text()
            .replace('kind="heading", text="Intake"', 'kind="divider"')
            .replace('kind="heading", text="Dispatch"', 'kind="divider"')
            .replace('kind="heading", text="Review"', 'kind="divider"')
            .replace(
                "min_width=340, max_width=440",
                "min_width=480, max_width=480, variants={narrow={width=296}}",
            )
        )
        (folder / "hug.layout.toml").write_text(layout)
        os.chdir(folder)
        stack.enter_context(
            running(launcher.with_name("app-only"), "hug", "ui", "activities.py")
        )
        os.chdir(tmp)
        ui = controls("org.hugapi.hug_flutter")
        wait(lambda: ui.find("button", "Create Activity"), "Rendered form")
        window = wait(find_window, "Flutter app window")
        for width in [840, 390, 599, 600, 840]:
            x.XMoveResizeWindow(connection, window, 0, 0, width, 850)
            x.XSync(connection, 0)
            # The root has 16px margins. The row adds 12px each side, two
            # 16px gaps and a flexible spacer sharing the second slot's width.
            if width == 840:
                unit = (width - 56 - 32) // 4
                expected = [(28, unit * 2), (width - 28 - unit, unit)]
            else:
                expected = [(28, width - 56)] * 2
            column = 296 if width < 600 else 480
            expected.append((width - 16 - column + 10, column - 20))

            def bars(width=width):
                # Never save an image. Extract horizontal runs only from the
                # private fixture and collapse the two anti-aliased edges.
                image = ImageGrab.grab(xdisplay=display)
                pixels = image.load()
                found = []
                for y in range(200 if width == 840 else 260):
                    start = 0
                    for color, group in groupby(pixels[x, y] for x in range(width)):
                        length = sum(1 for _ in group)
                        if length >= 80 and color != pixels[0, y]:
                            found.append((y, start, length))
                        start += length
                return found

            def measured(width=width, expected=expected, bars=bars):
                rows = bars()
                if len(rows) != 6:
                    return False
                slots = rows[:2] + rows[4:5] if width == 840 else rows[::2]
                if [(x, length) for y, x, length in slots] != expected:
                    return False
                # Center-aligned when horizontal, then 96/16/16 tall slots.
                assert slots[1][0] - slots[0][0] == (0 if width == 840 else 104)
                return slots

            print(width, wait(measured, f"Expected {expected} at {width}"), flush=True)


if __name__ == "__main__":
    launcher = Path(sys.argv[1]).resolve(strict=True)
    if HERE == Path("/trial"):
        desktop(launcher)
    else:
        from rehearse_interrupt_native import sandbox

        with tempfile.TemporaryDirectory(dir=launcher.parent) as projects:
            if "--selection" in sys.argv[2:]:
                from rehearse_responsive_selection import LAYOUT, SOURCE

                (Path(projects) / "inventory.py").write_bytes(SOURCE)
                (Path(projects) / "hug.layout.toml").write_text(LAYOUT)
            sandbox(launcher, projects, scenario="geometry")
