"""Review table events twice, then reopen the stale notice in private KWin."""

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
        (source,) = root.glob("*.py")
        before = source.read_bytes()
        os.chdir(root)
        with running(launcher, "hug", "design", source.name) as child:
            os.chdir(tmp)
            ui = controls("com.example.hug_studio_flutter")

            def notice(label):
                wait(
                    lambda: any(label in (n.get_name() or "") for n in ui.nodes()),
                    label,
                )

            def tap(label):
                def match():
                    for node in ui.nodes():
                        if label in (node.get_name() or ""):
                            for i in range(node.get_n_actions()):
                                if node.get_action_name(i) == "Tap":
                                    return node, i
                    return None

                node, index = wait(match, label)
                assert node.do_action(index), label
                time.sleep(0.32)

            def review(line):
                ui.tap("button", "Review Python")
                notice(line)
                wait(lambda: ui.find("check box", "I reviewed"), "Review")
                assert source.read_bytes() == before and set(root.iterdir()) == {source}
                tap("I reviewed")
                ui.tap("button", "Save changes")
                wait(lambda: source.read_bytes() != before, "Save")
                wait(lambda: ui.find("button", "Table events"), "Reload page")

            try:
                if b"refresh_on=intake.success" in before:
                    ui.tap("button", "Table settings")
                    ui.tap("button", "Move station up")
                    notice("1 · station")
                    ui.enter("Rows per page", "1")
                    ui.tap("button", "Compare page sizes")
                    notice("Example 1")
                    names = [n.get_name() or "" for n in ui.nodes()]
                    assert sum(name.count("Example 1") for name in names) == 4
                    assert not any("Example 2" in name for name in names)
                    ui.tap("button", "Close page preview")
                    wait(lambda: ui.value("Rows per page") == "1", "Draft retained")
                    ui.tap("button", "Back to page")
                    ui.tap("button", "Keep editing")
                    wait(lambda: ui.value("Rows per page") == "1", "Keep draft")
                    notice("1 · station")
                    ui.tap("button", "Back to page")
                    ui.tap("button", "Discard")
                    assert source.read_bytes() == before and set(root.iterdir()) == {
                        source
                    }
                ui.tap("button", "Table events")
                if b"invalidate_on=" in before:
                    notice("Currently marked stale after finish.success")
                    notice("Mark stale after")
                elif b"refresh_on=(" in before:
                    notice("Currently refreshed after intake.success, finish.success")
                    tap("Mark stale")
                    ui.tap("button", "Review Python")
                    notice("Choose one form to mark these rows stale.")
                    assert source.read_bytes() == before
                    tap("Mark stale after")
                    tap("finish.success")
                    review("invalidate_on=finish.success,")
                    notice("Mark stale after finish.success")
                else:
                    notice("Currently refreshed after intake.success")
                    tap("finish.success")
                    review("refresh_on=(intake.success, finish.success),")
                    notice("Refresh after intake.success, finish.success")
            except Exception:
                print(
                    [
                        (n.get_role_name(), (n.get_name() or "")[:110])
                        for n in ui.nodes()
                        if n.get_name()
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
        from rehearse_table_events import INITIAL, MODULE, MULTIPLE, STALE

        with tempfile.TemporaryDirectory(dir=launcher.parent) as folder:
            root = Path(folder)
            source = root / MODULE

            def with_station(data):
                return data.replace(
                    b"    label: str", b'    label: str\n    station: str = "Bench"'
                ).replace(b'columns=["label"]', b'columns=["label", "station"]')

            source.write_bytes(with_station(INITIAL))
            for expected in (MULTIPLE, STALE, STALE):
                sandbox(launcher, folder, scenario="table_events")
                assert source.read_bytes() == with_station(expected) and set(
                    root.iterdir()
                ) == {source}
        print(
            "Verified reviewed multiple writers, stale notice and reopen on Linux without imports."
        )
