"""Follow shared form, reader and display placements on a private Linux desktop."""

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

SOURCE = b"""from pathlib import Path

import hug

Path("imported").touch()


def save_note(item: str) -> str:
    Path("written").touch()
    return "Saved"


def inventory(cursor=None, limit=20):
    Path("read").touch()
    return hug.Page([])


def intro(*, title: str):
    return hug.column(
        hug.heading(title, level=2),
        CONTROL,
    )


@hug.page("/")
def gallery():
    return hug.column(hug.heading("Gallery"), intro(title="Gallery desk"))


@hug.page("/loans")
def loans():
    return hug.column(hug.column(hug.heading("Loans"), intro(title="Loans desk")))
"""

FORM = b'hug.form(save_note, key="note", button="Save note")'
TABLE = b'hug.table(inventory, key="shelf", columns=["title"])'
DISPLAY = (
    SOURCE.split(b'@hug.page("/loans")')[0]
    .replace(b"CONTROL", b'hug.text("Ask here.")')
    .replace(
        b'intro(title="Gallery desk")',
        b'intro(title="Gallery desk"), intro(title="Loan desk")',
    )
)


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
        ui = controls("com.example.hug_studio_flutter")
        from gi.repository import Atspi

        def follow(index, page, path):
            def options():
                tiles = [
                    node
                    for node in ui.nodes()
                    if "2 visible placements" in (node.get_name() or "")
                    and node.get_n_actions()
                ]
                return tiles[index] if len(tiles) > index else None

            tile = wait(options, "Expand placements")
            assert any(
                tile.get_action_name(i) == "Tap" and tile.do_action(i)
                for i in range(tile.get_n_actions())
            )
            ui.tap("button", f"Show intro on {page} · {path}")

            def focused():
                node = ui.find("heading", f"section intro · {path}")
                return node and node.get_state_set().contains(Atspi.StateType.FOCUSED)

            wait(focused, f"Focus {page} section {path}")

        def review(before, after, next_action):
            wait(lambda: ui.find("check box", "I reviewed"), "Await approval")
            assert module.read_bytes() == before
            ui.tap("check box", "I reviewed")

            def ready():
                save = ui.find("button", "Save changes")
                return save and any(
                    save.get_action_name(i) == "Tap"
                    for i in range(save.get_n_actions())
                )

            wait(ready, "Save enabled")
            ui.tap("button", "Save changes")
            wait(lambda: ui.find("button", next_action), next_action)
            assert module.read_bytes() == after

        def check(data, local):
            module.write_bytes(data)
            os.chdir(root)
            with running(launcher, "hug", "design", module.name) as child:
                os.chdir(tmp)
                try:
                    if local:
                        follow(0, "gallery", "0.2")
                        follow(1, "gallery", "0.1")
                    else:
                        follow(0, "loans", "0.0.1")
                        follow(0, "gallery", "0.1")
                        follow(0, "loans", "0.0.1")
                        ui.tap("button", "Edit shared section")
                        ui.enter("Placement text", "Returns")
                        ui.tap("button", "Review Python")
                        changed = data.replace(b"Loans desk", b"Returns")
                        review(data, changed, "Undo")
                        ui.tap("button", "Undo")
                        review(changed, data, "Redo")
                        ui.tap("button", "Redo")
                        review(data, changed, "Undo")
                        data = changed
                except Exception:
                    print(
                        [
                            (
                                n.get_role_name(),
                                n.get_name(),
                                n.get_state_set().contains(Atspi.StateType.FOCUSED),
                            )
                            for n in ui.nodes()
                            if n.get_name()
                        ][-58:],
                        flush=True,
                    )
                    raise
                pid = next(ui.nodes()).get_process_id()
                time.sleep(0.85)
                close_window(pid)
                assert child.wait(timeout=10) == 0
                wait(lambda: not list(ui.nodes()), "Close studio")
            assert set(root.iterdir()) == {module} and module.read_bytes() == data

        api = b'\n# Unrelated API\n@hug.get("/status")\ndef status():\n    return {"open": True}\n'
        for widget in (FORM, TABLE, b'hug.text("Ask here.")'):
            text = SOURCE.replace(b"CONTROL", widget) + api
            check(text.replace(b"\n", b"\r\n"), False)
        check(DISPLAY, True)
        print(
            "Verified precise section focus across pages and within one page, without imports, reads or writes."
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
        from rehearse_interrupt_native import sandbox

        with tempfile.TemporaryDirectory(dir=launcher.parent) as folder:
            sandbox(launcher, folder, scenario="section_routes")
            assert (Path(folder) / "app.py").read_bytes() == DISPLAY
