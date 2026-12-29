"""Save page search from Linux studio and filter records in the independent Linux app."""

import argparse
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

        data = base.replace(
            b"_activities: list[Activity] = []",
            b'_activities: list[Activity] = [Activity("Pack","Linden"), Activity("Sort","Maple")]',
        )
        data = b'from pathlib import Path as _Path\n_Path("imported").touch()\n' + data
        source.write_bytes(data)
        layout = root / "hug.layout.toml"
        design = """[visual."activities.py"]
version = 1
results = {"activities.py:activities" = {shared = {kind = "table", fields = ["title"]}}}
"""
        layout.write_text(design)
        os.chdir(root)
        with running(launcher, "hug", "design", ".") as child:
            os.chdir(tmp)
            ui = controls("com.example.hug_studio_flutter")
            wait(lambda: ui.find("button", "Close canvas"), "Open canvas")
            pid = next(ui.nodes()).get_process_id()
            try:
                ui.tap("button", "Select Activities result")
                gallery = wait(lambda: ui.find("button", "JSON"), "Gallery")
                panel = gallery.get_parent()
                # Flutter names a vertical gesture by the direction content moves.
                if not ui.find("toggle button", "Search this page"):
                    actions = [
                        panel.get_action_name(i) for i in range(panel.get_n_actions())
                    ]
                    assert panel.do_action(actions.index("ScrollUp"))
                    time.sleep(0.5)
                choice = wait(
                    lambda: next(
                        (
                            n
                            for n in ui.nodes()
                            if "Search this page" in (n.get_name() or "")
                            and n.get_n_actions()
                        ),
                        None,
                    ),
                    "Search switch",
                )
                ui.tap(choice.get_role_name(), "Search this page")
                time.sleep(0.4)
                ui.tap("button", "Review changes")
                time.sleep(0.5)
                assert layout.read_text() == design
                ui.tap("button", "Save changes")
                wait(lambda: layout.read_text() != design, "Save")
                view = tomllib.loads(layout.read_text())["visual"]["activities.py"][
                    "results"
                ]["activities.py:activities"]["shared"]
                assert view == {"kind": "table", "fields": ["title"], "search": True}
            except Exception:
                print(
                    [
                        (n.get_role_name(), (n.get_name() or "")[:65])
                        for n in ui.nodes()
                        if n.get_name()
                    ][-60:],
                    flush=True,
                )
                raise
            time.sleep(0.85)
            close_window(pid)
            assert child.wait(timeout=10) == 0
        assert set(root.iterdir()) == {source, layout}
        assert source.read_bytes() == data
        os.chdir(root)
        with running(
            launcher.with_name("app-only"), "hug", "ui", "activities.py"
        ) as child:
            os.chdir(tmp)
            ui = controls("org.hugapi.hug_flutter")

            def shown(label):
                return any(label in (n.get_name() or "") for n in ui.nodes())

            wait(lambda: shown("Pack") and shown("Sort"), "Initial rows")
            pid = next(ui.nodes()).get_process_id()
            ui.enter("Search this page", "Linden")
            wait(lambda: shown("No matches on this page."), "Omitted author")
            ui.enter("Search this page", "pAc")
            wait(
                lambda: (
                    shown("1 of 2 on this page") and shown("Pack") and not shown("Sort")
                ),
                "One match",
            )
            ui.tap("button", "Clear search")
            wait(lambda: shown("Sort"), "Both rows")
            time.sleep(0.85)
            close_window(pid)
            assert child.wait(timeout=10) == 0
    print("Saved from native studio and searched the projected page in the native app.")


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
            sandbox(launcher, projects, scenario="search")
