"""Trace link and form success navigation to separate placements in private KWin."""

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
    assert not Path("/run/user").exists()
    assert (
        not {"DISPLAY", "WAYLAND_DISPLAY", "DBUS_SESSION_BUS_ADDRESS"}
        & os.environ.keys()
    )
    from native_smoke import close_window, controls, isolate, running, wait

    with tempfile.TemporaryDirectory() as tmp, ExitStack() as stack:
        isolate(Path(tmp), stack)
        root = Path("/projects")
        (module,) = root.glob("*.py")
        original = module.read_bytes()
        os.chdir(root)
        with running(launcher, "hug", "design", module.name) as child:
            os.chdir(tmp)
            ui = controls("com.example.hug_studio_flutter")
            from gi.repository import Atspi

            def destinations():
                buttons = [
                    node
                    for node in ui.nodes()
                    if node.get_role_name() == "button"
                    and node.get_name() == "Design thanks · /thanks"
                ]
                return buttons if len(buttons) == 2 else None

            def focused(label):
                node = ui.find("heading", label)
                return node and node.get_state_set().contains(Atspi.StateType.FOCUSED)

            def follow(index, back, placement):
                target = wait(destinations, "Two buttons for the same destination")[
                    index
                ]
                assert any(
                    target.get_action_name(i) == "Tap" and target.do_action(i)
                    for i in range(target.get_n_actions())
                )
                wait(
                    lambda: ui.find("button", "Show link from book · 0.0"),
                    "Incoming link",
                )
                wait(
                    lambda: ui.find("button", "Show success from book · 0.1"),
                    "Incoming success",
                )
                ui.tap("button", back)
                wait(lambda: focused(placement), "Focus " + placement)
                assert (
                    set(root.iterdir()) == {module} and module.read_bytes() == original
                )

            try:
                follow(1, "Show success from book · 0.1", "form reserve · 0.1")
                follow(0, "Show link from book · 0.0", "link /thanks · 0.0")
            except Exception:
                print(
                    [
                        (
                            node.get_role_name(),
                            node.get_name(),
                            node.get_state_set().contains(Atspi.StateType.FOCUSED),
                        )
                        for node in ui.nodes()
                        if node.get_name()
                    ][-50:],
                    flush=True,
                )
                raise
            pid = next(ui.nodes()).get_process_id()
            time.sleep(0.85)
            close_window(pid)
            assert child.wait(timeout=10) == 0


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
        from rehearse_navigation import MODULE, SOURCE

        linked = SOURCE.replace(
            b'clear_on_success=["item"]',
            b'clear_on_success=["item"], navigate_on_success="/thanks"',
        ).replace(
            b'hug.heading("Book a seat"),',
            b'hug.link("View receipt", "/thanks"),',
        )
        with tempfile.TemporaryDirectory(dir=launcher.parent) as folder:
            root = Path(folder)
            module = root / MODULE
            module.write_bytes(linked)
            sandbox(launcher, folder, scenario="navigation")
            assert set(root.iterdir()) == {module} and module.read_bytes() == linked
        print(
            "Verified native navigation in both directions, precise return focus and unchanged source without imports."
        )
