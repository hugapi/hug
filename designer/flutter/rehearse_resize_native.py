"""Measure shared and target widths in native studio and reopen the standalone app."""

import argparse
import os
import re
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

        data = b'from pathlib import Path as _Path\n_Path("imported").touch()\n' + base
        source.write_bytes(data)
        layout = root / "hug.layout.toml"
        design = (HERE / "proportions.toml").read_text()
        layout.write_text(design)
        os.chdir(root)
        with running(launcher, "hug", "design", ".") as child:
            os.chdir(tmp)
            ui = controls("com.example.hug_studio_flutter")
            wait(lambda: ui.find("button", "Close canvas"), "Open canvas")
            pid = next(ui.nodes()).get_process_id()
            try:
                ui.tap("button", "Select column")
                ui.tap("button", "Resize column in preview")
                ui.enter("Shared width", "480")
                ui.tap("button", "Apply size")
                time.sleep(0.4)
                ui.tap("button", "Undo")
                time.sleep(0.3)
                ui.tap("button", "Redo")
                time.sleep(0.4)
                ui.tap("button", "Review changes")
                time.sleep(0.5)
                assert layout.read_text() == design
                ui.tap("button", "Save changes")
                wait(lambda: layout.read_text() != design, "Save")
                expected = tomllib.loads(design)
                expected["visual"]["activities.py"]["blocks"][1].update(
                    min_width=480, max_width=480
                )
                assert tomllib.loads(layout.read_text()) == expected
                wait(lambda: ui.find("button", "Close canvas"), "Reopen saved design")
                time.sleep(0.6)
                ui.tap("button", "Preview 1 display options")
                ui.tap("button", "Reading order & overflow")

                def measure(key):
                    node = wait(lambda: ui.find("button", f"· {key} ·"), key)
                    match = re.search(r"(\d+) × (\d+) px", node.get_name())
                    assert match, node.get_name()
                    return tuple(map(int, match.groups()))

                left, space, right = [
                    measure(key) for key in ("left", "space", "right")
                ]
                assert left[1] == 96
                assert abs(left[0] - 2 * right[0]) <= 2
                assert space[0] == right[0]
                # Two 16 px gaps and 12 px padding on each side.
                occupied = left[0] + space[0] + right[0] + 2 * 16 + 2 * 12
                assert abs(measure("row")[0] - occupied) <= 2
                assert measure("edge")[0] == 480
                assert measure("fixed")[0] == 460
                ui.tap("button", "· edge ·")
                time.sleep(0.5)
                before = layout.read_bytes()
                ui.tap("panel", "Style")
                ui.tap("panel", "Target filters")
                ui.tap("button", "Width")
                ui.tap("button", "Narrow")
                narrow = wait(
                    lambda: ui.find("panel", "Content and layout · Narrow"),
                    "Narrow target",
                )
                time.sleep(0.5)
                if not ui.find("button", "Target width ·"):
                    panel = narrow.get_parent()
                    actions = [
                        panel.get_action_name(i) for i in range(panel.get_n_actions())
                    ]
                    assert panel.do_action(actions.index("ScrollUp")), actions
                    time.sleep(0.5)
                ui.tap("button", "Target width ·")
                ui.tap("button", "Fixed")
                ui.enter("Fixed width", "296")
                ui.tap("button", "Apply")
                time.sleep(0.4)
                ui.tap("button", "Review changes")
                wait(lambda: ui.find("button", "Save changes"), "Review width override")
                assert layout.read_bytes() == before
                ui.tap("button", "Save changes")
                wait(lambda: layout.read_bytes() != before, "Save width override")
                expected["visual"]["activities.py"]["blocks"][1]["variants"] = {
                    "narrow": {"width": 296}
                }
                assert tomllib.loads(layout.read_text()) == expected
                wait(lambda: ui.find("button", "Close canvas"), "Reopen saved width")
                time.sleep(0.6)
                ui.tap("button", "Select row")
                time.sleep(0.45)
                ui.tap("panel", "Style")
                ui.tap("panel", "Target filters")
                ui.tap("button", "Width")
                ui.tap("button", "Narrow")

                def choice(name):
                    def locate():
                        for n in ui.nodes():
                            if " ".join((n.get_name() or "").split()) not in {
                                name,
                                "Arrangement " + name,
                            }:
                                continue
                            for i in range(n.get_n_actions()):
                                if n.get_action_name(i) == "Tap":
                                    return n, i
                        return None

                    node, action = wait(locate, name)
                    assert node.do_action(action)
                    time.sleep(0.45)

                choice("Row")
                choice("Column")
                ui.tap("button", "Reset target Arrangement")
                time.sleep(0.4)
                choice("Row")
                choice("Column")
                ui.tap("button", "Arrange items")
                for _ in range(2):
                    ui.tap("button", "Move Dispatch (right) earlier")
                    time.sleep(0.45)
                ui.tap("button", "Apply order")
                before = layout.read_bytes()
                ui.tap("button", "Review changes")
                wait(lambda: ui.find("button", "Save changes"), "Review arrangement")
                assert layout.read_bytes() == before
                ui.tap("button", "Save changes")
                wait(lambda: layout.read_bytes() != before, "Save arrangement")
                expected["visual"]["activities.py"]["blocks"][0]["variants"] = {
                    "narrow": {"layout": "column", "order": ["right", "left", "space"]}
                }
                assert tomllib.loads(layout.read_text()) == expected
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
        wait(lambda: not list(ui.nodes()), "Close first editor")
        os.chdir(root)
        with running(launcher, "hug", "design", ".") as child:
            os.chdir(tmp)
            wait(lambda: ui.find("button", "Close canvas"), "Reopen width override")
            pid = next(ui.nodes()).get_process_id()
            for pane, width in ((2, 296), (1, 480)):
                ui.tap("button", f"Preview {pane} display options")
                ui.tap("button", "Reading order & overflow")
                first = measure("left")[0]
                last = measure("right")[0]
                sequence = [
                    n.get_name()
                    for n in ui.nodes()
                    if n.get_role_name() == "button"
                    and any(
                        f"· {key} ·" in (n.get_name() or "")
                        for key in ("left", "right")
                    )
                ]
                assert len(sequence) == 2 and ("· right ·" in sequence[0]) == (
                    pane == 2
                ), sequence
                if pane == 2:
                    assert first == last, (first, last)
                else:
                    assert abs(first - 2 * last) <= 2, (first, last)
                assert measure("edge")[0] == width
                assert measure("fixed")[0] == width - 20
                ui.tap("button", "· edge ·")
                time.sleep(0.5)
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

            # Flutter on Wayland advertises AT-SPI Component but geometry
            # requests can time out. Check the live reading order here.
            titles = ["Intake", "Dispatch", "Review"]
            for title in titles:
                wait(lambda title=title: ui.find("heading", title), title)
            headings = [
                n.get_name() for n in ui.nodes() if n.get_role_name() == "heading"
            ]
            assert headings[:3] == titles, headings
            pid = next(ui.nodes()).get_process_id()
            time.sleep(0.85)
            close_window(pid)
            assert child.wait(timeout=10) == 0
        assert source.read_bytes() == data
        assert tomllib.loads(layout.read_text()) == expected
        assert (root / "imported").exists()
    print(
        "Verified reopened narrow and wide native preview dimensions and standalone app heading order."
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

        with tempfile.TemporaryDirectory(dir=launcher.parent) as projects:
            sandbox(launcher, projects, scenario="resize")
