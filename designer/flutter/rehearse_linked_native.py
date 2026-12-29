"""Create linked pages in native studio and visit them without studio installed."""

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
        os.chdir(root)
        with running(launcher, "hug", "design", ".") as child:
            os.chdir(tmp)
            ui = controls("com.example.hug_studio_flutter")

            def click(label):
                ui.tap("button", label)
                time.sleep(0.32)

            try:
                click("Blank canvas")
                pid = next(ui.nodes()).get_process_id()
                click("Add heading")
                ui.enter("Heading text", "Repair night")
                click("Create page from sketch")
                click("Add linked page")
                time.sleep(0.8)
                ui.tap("text", "Destination title")
                time.sleep(0.6)
                ui.enter("Destination title", "Workshop hours")
                click("Review Python")
                assert not list(root.iterdir())
                ui.tap("check box", "I reviewed")
                time.sleep(0.25)
                click("Save changes")
                wait(lambda: ui.find("button", "Open page"), "Page saved")
                source = root / "app.py"
                data = source.read_bytes()
                assert data.count(b"@hug.page") == 2 and b"hug.site(" in data
                assert set(root.iterdir()) == {source}
            except Exception:
                print(
                    [
                        (n.get_role_name(), (n.get_name() or "")[:65])
                        for n in ui.nodes()
                    ][-35:],
                    flush=True,
                )
                raise
            time.sleep(0.85)
            close_window(pid)
            assert child.wait(timeout=10) == 0
        os.chdir(root)
        with running(launcher.with_name("app-only"), "hug", "ui", "app.py") as child:
            os.chdir(tmp)
            ui = controls("org.hugapi.hug_flutter")
            for link, title in [
                ("Workshop hours", "Workshop hours"),
                ("Home", "Repair night"),
            ]:
                ui.tap("button", link)
                wait(
                    lambda title=title: any(
                        title in (n.get_name() or "")
                        for n in ui.nodes()
                        if n.get_role_name() != "button"
                    ),
                    title,
                )
            pid = next(ui.nodes()).get_process_id()
            assert source.read_bytes() == data
            time.sleep(0.85)
            close_window(pid)
            assert child.wait(timeout=10) == 0
    print("Verified native sketch, linked pages and standalone navigation.")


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
            sandbox(launcher, projects, scenario="linked")
