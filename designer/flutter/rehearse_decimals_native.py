"""Review per-field decimal display and its narrow override in isolated KWin."""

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
    assert not Path("/run/user").exists()
    assert (
        not {"DISPLAY", "WAYLAND_DISPLAY", "DBUS_SESSION_BUS_ADDRESS"}
        & os.environ.keys()
    )
    from native_smoke import close_window, controls, isolate, running, wait

    with tempfile.TemporaryDirectory() as tmp, ExitStack() as stack:
        isolate(Path(tmp), stack)
        root = Path("/projects")
        source = root / "inventory.py"
        data = source.read_bytes()
        layout = root / "hug.layout.toml"

        def visible():
            return [n.get_name() for n in ui.nodes() if n.get_name()]

        def tap(name):
            def match():
                for node in ui.nodes():
                    text = node.get_name() or ""
                    if text == name or (name == places and name in text):
                        for i in range(node.get_n_actions()):
                            if node.get_action_name(i) == "Tap":
                                return node, i
                return None

            node, index = wait(match, name)
            assert node.do_action(index), name
            time.sleep(0.5)

        places = "Decimal places · units"

        os.chdir(root)
        with running(launcher, "hug", "design", ".") as child:
            os.chdir(tmp)
            ui = controls("com.example.hug_studio_flutter")
            try:
                ui.tap("button", "Select Stock result")
                gallery = wait(lambda: ui.find("button", "JSON"), "Gallery")
                panel = gallery.get_parent()

                def reveal(label, action):
                    if not any(label in text for text in visible()):
                        actions = [
                            panel.get_action_name(i)
                            for i in range(panel.get_n_actions())
                        ]
                        assert panel.do_action(actions.index(action)), actions
                        time.sleep(0.5)

                tap("Table")
                reveal(places, "ScrollUp")
                tap(places)
                tap("2")
                reveal("Narrow", "ScrollDown")
                tap("Narrow")
                reveal(places, "ScrollUp")
                assert any(places in value and "2" in value for value in visible()), (
                    visible()[-40:]
                )
                tap(places)
                tap("Original")
                ui.tap("button", "Review changes")
                wait(lambda: ui.find("button", "Save changes"), "Review")
                assert set(root.iterdir()) == {source}
                assert "Hinge" not in " ".join(visible())
                ui.tap("button", "Save changes")
                wait(layout.exists, "Save")
                views = tomllib.loads(layout.read_text())["visual"][source.name][
                    "results"
                ]
                assert views == {
                    "inventory.py:stock": {
                        "shared": {"kind": "table", "decimals": {"units": 2}},
                        "narrow": {"kind": "table", "decimals": {}},
                    }
                }, views
            except Exception:
                print(
                    [
                        (node.get_role_name(), (node.get_name() or "")[:90])
                        for node in ui.nodes()
                        if node.get_name()
                    ][-67:],
                    flush=True,
                )
                raise
            pid = next(ui.nodes()).get_process_id()
            time.sleep(0.85)
            close_window(pid)
            assert child.wait(timeout=10) == 0
        assert set(root.iterdir()) == {source, layout} and source.read_bytes() == data
        saved = layout.read_bytes()

        os.chdir(root)
        with running(launcher.with_name("app-only"), "hug", "ui", source.name) as child:
            os.chdir(tmp)
            ui = controls("org.hugapi.hug_flutter")
            try:

                def rounded():
                    labels = " ".join(visible())
                    rows = (("Hinge", "12.35"), ("Clip", "-1.01"), ("Bolt", "0.00"))
                    if all(
                        f"Label, {item} Units, {units} " in labels
                        for item, units in rows
                    ):
                        return labels
                    return None

                labels = wait(rounded, "Rounded stock")
                assert all(
                    v not in labels
                    for v in ("12.345", "-1.005", "private-example", "_internal")
                )
            except Exception:
                print(visible()[-40:], flush=True)
                raise
            pid = next(ui.nodes()).get_process_id()
            time.sleep(0.85)
            close_window(pid)
            assert child.wait(timeout=10) == 0
        assert layout.read_bytes() == saved


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("launcher", type=Path)
    launcher = parser.parse_args().launcher.resolve(strict=True)
    if sys.platform != "linux" or not __debug__:
        parser.error("Use Linux with Python assertions enabled.")
    if HERE == Path("/trial"):
        desktop(launcher)
    else:
        from rehearse_decimals import MODULE, PARTS
        from rehearse_interrupt_native import sandbox

        with tempfile.TemporaryDirectory(dir=launcher.parent) as folder:
            root = Path(folder)
            source = root / MODULE
            source.write_bytes(PARTS)
            sandbox(launcher, folder, scenario="decimals")
            assert (
                source.read_bytes() == PARTS and (root / "imports").read_bytes() == b"I"
            )
            assert not (root / "written").exists()
        print(
            "Verified decimal display, narrow Original override and independent native app without writes."
        )
