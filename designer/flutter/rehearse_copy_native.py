"""Approve and reverse a nested form/table copy in a private installed Linux studio.

Use the same host-side Python environment with Playwright as rehearse_copy.py
to reuse its exact fixture. No browser or live app runs in this rehearsal.
"""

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
        (source,) = root.glob("*.py")
        before = source.read_bytes()
        os.chdir(root)
        with running(launcher, "hug", "design", source.name) as child:
            os.chdir(tmp)
            ui = controls("com.example.hug_studio_flutter")

            def text():
                return " ".join(
                    " ".join(n.get_name() or "" for n in ui.nodes()).split()
                )

            def check(label):
                wait(lambda: label in text(), label)

            def tap(label):
                # Nested addresses share prefixes. Activate only the exact row.
                node = wait(
                    lambda: next(
                        (
                            n
                            for n in ui.nodes()
                            if n.get_role_name() == "button"
                            and n.get_name() == label
                            and n.get_n_actions()
                        ),
                        None,
                    ),
                    label,
                )
                tap_index = next(
                    i
                    for i in range(node.get_n_actions())
                    if node.get_action_name(i) == "Tap"
                )
                assert node.do_action(tap_index), label
                time.sleep(0.35)

            def unchanged(expected):
                # Import and every call append to a separate trace.
                assert set(root.iterdir()) == {source}
                assert source.read_bytes() == expected

            def approve(expected):
                wait(lambda: ui.find("check box", "I reviewed"), "Review required")
                check("intake_copy.success")
                assert not ui.find("button", "Save changes").get_n_actions()
                unchanged(expected)
                ui.tap("check box", "I reviewed")
                wait(
                    lambda: ui.find("button", "Save changes").get_n_actions(),
                    "Approved",
                )
                unchanged(expected)
                tap("Save changes")
                wait(lambda: source.read_bytes() != expected, "Reviewed source change")
                wait(lambda: not ui.find("button", "Save changes"), "Close review")
                return source.read_bytes()

            try:
                tap("Duplicate here · 0.0")
                pid = next(ui.nodes()).get_process_id()
                check("Each copied table adds a read")
                check("after the copied intake succeeds")
                unchanged(before)
                tap("Review Python")
                check("additional read")
                saved = approve(before)
                assert (
                    saved.count(b"intake_copy.success") == 1
                    and saved.count(b"intake.success") == 1
                )
                assert b"column_copy" in saved
                unchanged(saved)
                tap("Undo")
                assert approve(saved) == before
                unchanged(before)
                tap("Redo")
                assert approve(before) == saved
                unchanged(saved)
            except Exception:
                print(text()[-2500:], flush=True)
                raise
            time.sleep(0.8)
            close_window(pid)
            assert child.wait(timeout=10) == 0
        unchanged(saved)
    print(
        "Reviewed the extra read, copied the group, and restored both versions byte for byte with undo and redo. No import, read or write by the fixture."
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
        from rehearse_copy import MODULE, SOURCE
        from rehearse_interrupt_native import sandbox

        with tempfile.TemporaryDirectory(dir=launcher.parent) as folder:
            (Path(folder) / MODULE).write_bytes(SOURCE)
            sandbox(launcher, folder, scenario="copy")
