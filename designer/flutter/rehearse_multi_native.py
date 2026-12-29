"""Sketch two actions in native studio and run them with only the app installed."""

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
                for action, name, field in [
                    ("Sketch a form", "price", "paper"),
                    ("Add another form", "size", "stock"),
                ]:
                    click(action)
                    time.sleep(0.45)
                    ui.enter("Function name", name)
                    time.sleep(0.35)
                    ui.enter("Input 1 name", field)
                    time.sleep(0.35)
                    click("Add to sketch")
                click("Bind Python")
                click("New Python module")
                click("Review functions")
                assert not list(root.iterdir())
                ui.tap("check box", "I reviewed")
                time.sleep(0.35)
                click("Save functions")
                wait(lambda: ui.find("button", "Locate size"), "File saved")
                source = root / "actions.py"
                stub = source.read_text()
                assert stub.count("raise NotImplementedError") == 2
                assert set(root.iterdir()) == {source}
                data = (
                    stub.replace(
                        "raise NotImplementedError", 'return f"Cost of {paper}"', 1
                    )
                    .replace("raise NotImplementedError", 'return f"Stock is {stock}"')
                    .encode()
                )
                source.write_bytes(data)
                click("Return to sketch")
                click("Bind Python")
                for label, name in [
                    ("Form 1", "actions.py:price"),
                    ("Form 2", "actions.py:size"),
                ]:
                    click(label)
                    click(name)
                click("Preview bindings")
                click("Review changes")
                click("Save changes")
                layout = root / "hug.layout.toml"
                wait(layout.exists, "Layout")
                assert all(
                    f"actions.py:{key}" in layout.read_text()
                    for key in ["price", "size"]
                )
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
        with running(
            launcher.with_name("app-only"), "hug", "ui", "actions.py"
        ) as child:
            os.chdir(tmp)
            ui = controls("org.hugapi.hug_flutter")
            for label, value, button, expected in [
                ("Paper", "Letter", "Price", "Cost of Letter"),
                ("Stock", "Maple", "Size", "Stock is Maple"),
            ]:
                ui.enter(label, value)
                time.sleep(0.32)
                ui.tap("button", button)
                wait(
                    lambda expected=expected: any(
                        expected in (n.get_name() or "") for n in ui.nodes()
                    ),
                    expected,
                )
            pid = next(ui.nodes()).get_process_id()
            assert source.read_bytes() == data
            time.sleep(0.85)
            close_window(pid)
            assert child.wait(timeout=10) == 0
    print("Verified native sketch, two forms and standalone actions.")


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
            sandbox(launcher, projects, scenario="multi")
