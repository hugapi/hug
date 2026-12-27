"""Follow inferred refresh connections in the installed Linux Flutter editor."""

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

        def inspect(declared):
            ui = controls("com.example.hug_studio_flutter")
            wait(lambda: ui.find("button", "Close canvas"), "Open canvas")

            def notice(label):
                wait(
                    lambda: any(label in (n.get_name() or "") for n in ui.nodes()),
                    label,
                )

            ui.tap("button", "Select Create Activity")
            notice("calls activities after success" if declared else "no reader call")
            ui.tap("button", "Show result activities")
            notice(
                "calls the reader when the app opens"
                if declared
                else "without calling the function"
            )
            ui.tap("button", "Show form create_activity")
            wait(
                lambda: ui.find("button", "Show result activities"),
                "Return to form",
            )
            return next(ui.nodes()).get_process_id()

        for declared in (False, True):
            data = b'raise RuntimeError("static only")\n' + base
            if declared:
                data = (
                    b"import hug\n"
                    + data.replace(b"return _activities", b"return list(_activities)")
                    + b"\nhug.refresh(activities, after=create_activity)\n"
                )
            source.write_bytes(data)
            os.chdir(root)
            with running(launcher, "hug", "design", ".") as child:
                os.chdir(tmp)
                pid = inspect(declared)
                time.sleep(0.8)
                close_window(pid)
                assert child.wait(timeout=10) == 0
            assert set(root.iterdir()) == {source}, list(root.iterdir())
            assert source.read_bytes() == data
    print("Verified both directions of passive and declared connections on Linux.")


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
            sandbox(launcher, projects, scenario="connections")
