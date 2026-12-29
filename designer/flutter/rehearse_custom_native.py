"""Build and run grouped custom inventory cards on a private Linux desktop."""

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

CUSTOM = {
    "kind": "custom",
    "title": "label",
    "badge": "units",
    "group": "shelf",
    "format": "uppercase",
    "icon": "task",
    "companion": "table",
    "search": True,
}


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
        source = root / "inventory.py"
        data = source.read_bytes()
        layout = root / "hug.layout.toml"

        def labels():
            names = " ".join((node.get_name() or "") for node in ui.nodes())
            assert "_internal" not in names and "private-example" not in names
            return " ".join(names.split())

        def finish():
            pid = next(ui.nodes()).get_process_id()
            time.sleep(0.85)
            close_window(pid)
            assert child.wait(timeout=10) == 0

        def tap(name):
            def find():
                for node in ui.nodes():
                    label = " ".join((node.get_name() or "").split())
                    if label == name or label.startswith(name + " "):
                        for i in range(node.get_n_actions()):
                            if node.get_action_name(i) == "Tap":
                                return node, i

            node, index = wait(find, name)
            assert node.do_action(index), name
            time.sleep(0.4)

        os.chdir(root)
        with running(launcher, "hug", "design", ".") as child:
            os.chdir(tmp)
            ui = controls("com.example.hug_studio_flutter")
            try:
                ui.tap("button", "Select Stock result")
                panel = wait(lambda: ui.find("button", "JSON"), "Gallery").get_parent()

                def reveal(name):
                    for _ in range(4):
                        if name in labels():
                            return
                        actions = [
                            panel.get_action_name(i)
                            for i in range(panel.get_n_actions())
                        ]
                        assert panel.do_action(actions.index("ScrollUp"))
                        time.sleep(0.5)
                    assert name in labels(), name

                tap("Custom")
                tap("label")
                reveal("Search this page")
                tap("Search this page")
                for role, field in [
                    ("Badge field", "units"),
                    ("Group by", "shelf"),
                    ("Icon", "Task"),
                    ("Title format", "Uppercase"),
                    ("Companion view", "Table"),
                ]:
                    reveal(role)
                    tap(role)
                    tap(field)
                ui.tap("button", "Review changes")
                wait(lambda: ui.find("button", "Save changes"), "Review")
                assert set(root.iterdir()) == {source}
                assert "Hinge" not in labels()
                ui.tap("button", "Save changes")
                wait(layout.exists, "Save")
                rules = tomllib.loads(layout.read_text())["visual"][source.name][
                    "results"
                ]
                assert rules == {"inventory.py:stock": {"shared": CUSTOM}}, rules
            except Exception:
                print(labels()[-1800:], flush=True)
                raise
            finish()
        assert set(root.iterdir()) == {source, layout}
        saved = layout.read_bytes()
        os.chdir(root)
        with running(launcher.with_name("app-only"), "hug", "ui", source.name) as child:
            os.chdir(tmp)
            ui = controls("org.hugapi.hug_flutter")
            try:

                def grouped():
                    tree = labels()
                    return all(
                        value in tree
                        for value in [
                            "Shelf · Cabinet (2)",
                            "Shelf · Bin (1)",
                            "Units: 12",
                            "Units: 4",
                            "HINGE",
                            "BOLT",
                            "CLIP",
                            "Same page · table",
                            "Label, Clip",
                        ]
                    )

                wait(grouped, "Grouped cards and companion table")
                ui.enter("Search this page", "cabi")
                wait(lambda: "2 of 3 on this page" in labels(), "Filter both views")
                tree = labels()
                assert (
                    "Clip" not in tree
                    and "CLIP" not in tree
                    and "Shelf · Bin" not in tree
                )
                assert "Label, Hinge" in tree and "Label, Bolt" in tree
                ui.tap("button", "Clear search")
                wait(grouped, "Restore grouped results")
            except Exception:
                print(labels()[-1500:], flush=True)
                raise
            finish()
        assert source.read_bytes() == data and layout.read_bytes() == saved


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("launcher", type=Path)
    launcher = parser.parse_args().launcher.resolve(strict=True)
    if sys.platform != "linux" or not __debug__:
        parser.error("Use Linux with Python assertions enabled.")
    if HERE == Path("/trial"):
        desktop(launcher)
    else:
        from rehearse_gallery import MODULE, SOURCE
        from rehearse_interrupt_native import sandbox

        with tempfile.TemporaryDirectory(dir=launcher.parent) as folder:
            root = Path(folder)
            source = SOURCE.replace(b"'Box'", b"'Cabinet'").replace(
                b"    return _parts",
                b"    with Path('reads').open('a') as marker:\n        marker.write('R')\n    return _parts",
            )
            source += b"\nimport hug\n\nhug.refresh(stock, after=store)\n"
            (root / MODULE).write_bytes(source)
            sandbox(launcher, folder, scenario="custom")
            assert (root / "imports").read_bytes() == b"I"
            assert (root / "reads").read_bytes() == b"R"
            assert not (root / "written").exists()
        print(
            "Verified grouped cards, badges and companion table with one read and no writes."
        )
