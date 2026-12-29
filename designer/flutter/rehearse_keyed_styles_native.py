"""Style one of two placements of the same form in a private KWin session."""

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

Path(__file__).with_suffix(".imported").touch()


def record(note: str):
    Path(__file__).with_suffix(".submitted").touch()


@hug.page("/")
def home():
    return hug.column(
        hug.form(record, key="first", button="Record workshop note"),
        hug.form(record, key="second", button="Record workshop note"),
    )
"""
ORIGINAL = b"""[appearance."app.py:home"]
version = 1
rules = {shared={scale=110}}

[appearance."app.py:home/first"]
version = 1
rules = {shared={scale=90}}

[appearance."app.py:home/second"]
version = 1
rules = {  } # Keep my comment.
""".replace(b"\n", b"\r\n")
OVERRIDE = ORIGINAL.replace(b"{  }", b"{ shared = { scale = 150 } }")
EXTERNAL = OVERRIDE + b"# Written elsewhere.\r\n"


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
        module = root / "app.py"
        module.write_bytes(SOURCE)
        layout = root / "hug.layout.toml"
        layout.write_bytes(ORIGINAL)
        ui = controls("com.example.hug_studio_flutter")

        def check(expected):
            assert set(root.iterdir()) == {module, layout}
            assert module.read_bytes() == SOURCE and layout.read_bytes() == expected

        def labels():
            return " ".join(" ".join(n.get_name() or "" for n in ui.nodes()).split())

        def click(label, role="button"):
            ui.tap(role, label)
            time.sleep(0.35)

        def choose(value):
            def match():
                for n in ui.nodes():
                    if value in (n.get_name() or ""):
                        for i in range(n.get_n_actions()):
                            if n.get_action_name(i) == "Tap":
                                return n, i
                return None

            node, index = wait(match, value)
            assert node.do_action(index), value
            time.sleep(0.4)

        def review(button, before, after):
            click(button)
            wait(lambda: "Review page styles" in labels(), "Style diff")
            text = labels()
            assert "app.py:home/second" in text and "scale = 150" in text, text
            assert "app.py:home/first" not in text and "Keep my comment." not in text
            assert not ui.find("button", "Save changes").get_n_actions()
            check(before)
            click("I reviewed the page styles and affected previews.", "check box")
            check(before)
            if after == EXTERNAL:
                layout.write_bytes(EXTERNAL)
            click("Save changes")
            if after == EXTERNAL:
                wait(
                    lambda: "Check the files before another save" in labels(),
                    "Stale refusal",
                )
            else:
                wait(lambda: layout.read_bytes() == after, "Exact keyed styles")
                wait(lambda: ui.find("button", "Style form · second"), "Reopened page")
            check(after)

        def edit():
            click("Style form · second")
            assert "Style app.py:home/second in hug.layout.toml" in labels()
            choose("110%")
            choose("150%")
            review("Review styles", ORIGINAL, OVERRIDE)
            review("Undo", OVERRIDE, ORIGINAL)
            review("Redo", ORIGINAL, OVERRIDE)

        def reopen():
            click("Style form · second")
            assert "150%" in labels()
            click("Reset control styles")
            assert "110%" in labels()
            review("Review styles", OVERRIDE, EXTERNAL)
            click("Back to page")
            click("Discard")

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

        def measure(settings):
            # Only the independent app copy may import Python. Read synthetic
            # pixels on this private display, without touching a host screen.
            app = controls("org.hugapi.hug_flutter")
            os.environ.update(DISPLAY=display, GDK_BACKEND="x11")
            with tempfile.TemporaryDirectory(dir=tmp) as scratch:
                source = Path(scratch) / module.name
                source.write_bytes(module.read_bytes())
                (Path(scratch) / layout.name).write_bytes(settings)
                os.chdir(scratch)
                with running(launcher, "hug", "ui", source.name) as child:
                    os.chdir(tmp)
                    wait(
                        lambda: (
                            len(
                                [
                                    node
                                    for node in app.nodes()
                                    if node.get_role_name() == "heading"
                                    and node.get_name() == "Record"
                                ]
                            )
                            == 2
                        ),
                        "Two record headings",
                    )

                    # Both cards are stretched across the same column. Scan
                    # through the solids, away from the rounded corners.
                    def heights():
                        with ImageGrab.grab(xdisplay=display) as frame:
                            pixels = frame.load()
                            bands = []
                            previous = -2
                            for y in range(800):
                                if pixels[200, y] == pixels[2, y]:
                                    continue
                                if y != previous + 1:
                                    bands.append(0)
                                bands[-1] += 1
                                previous = y
                            if len(bands) == 2 and min(bands) > 100:
                                return bands
                        return None

                    result = wait(heights, "Two visible form cards")
                    assert child.poll() is None
                os.environ.pop("DISPLAY")
                os.environ["GDK_BACKEND"] = "wayland"
                wait(lambda: not list(app.nodes()), "Closed independent app")
                assert source.with_suffix(".imported").exists()
                assert not source.with_suffix(".submitted").exists()
                return result

        for action in (edit, reopen):
            os.chdir(root)
            with running(launcher, "hug", "design", module.name) as child:
                os.chdir(tmp)
                try:
                    wait(lambda: ui.find("button", "Style form · first"), "Page editor")
                    action()
                except Exception:
                    print(labels()[-1800:], layout.read_bytes(), flush=True)
                    raise
                pid = next(ui.nodes()).get_process_id()
                time.sleep(0.85)
                close_window(pid)
                assert child.wait(timeout=10) == 0
            wait(lambda: not list(ui.nodes()), "Closed studio")
            check(OVERRIDE if action == edit else EXTERNAL)
            if action == edit:
                before = measure(ORIGINAL)
                after = measure(layout.read_bytes())
                print("Independent form heights", before, after, flush=True)
                assert after[0] == before[0] and after[1] > before[1], (before, after)
                check(OVERRIDE)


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
            sandbox(launcher, folder, scenario="keyed_styles")
            assert (Path(folder) / "hug.layout.toml").read_bytes() == EXTERNAL
        print(
            "Verified one placement, undo, redo, reopen and stale refusal without studio imports."
        )
