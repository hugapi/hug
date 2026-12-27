"""Verify projected results and search on a disposable Linux desktop."""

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

from projection_fixture import MODULE, RULES, SOURCE, settings


def exercise(ui, wait, kind):
    def labels():
        tree = " ".join(n.get_name() or "" for n in ui.nodes())
        assert all(x not in tree for x in ("Cabinet", "Locker", "private-example")), (
            tree
        )
        return tree

    if kind == "summary":
        wait(lambda: "126" in labels(), "Loaded summary")
        assert not any(x in labels() for x in ("Search this page", "Hinge", "Bolt"))
        return
    wait(lambda: ui.find("text", "Search this page"), "Loaded search")
    for query in ["cabi", "priv"] + (["2031"] if kind == "chart" else []):
        ui.enter("Search this page", query)
        wait(lambda: "No matches on this page." in labels(), "Excluded " + query)
    ui.enter("Search this page", "hIn")
    wait(lambda: "1 of 2 on this page" in labels(), "Matched Hinge")
    if kind == "selection":
        ui.tap("button", "Choose a record")
        ui.tap("button", "1 · Hinge")
    if kind == "calendar":
        ui.tap("button", "Friday, May 2, 2031")
    wait(lambda: "hinge" in labels().lower() and "72" in labels(), "Record details")
    assert "Bolt" not in labels()
    ui.tap("button", "Clear search")
    wait(lambda: not ui.find("button", "Clear search"), "Cleared")
    ui.enter("Search this page", "Bol")
    wait(lambda: "1 of 2 on this page" in labels(), "Matched Bolt")
    if kind == "selection":
        ui.tap("button", "Choose a record")
        ui.tap("button", "1 · Bolt")
    if kind == "calendar":
        ui.tap("button", "Saturday, May 3, 2031")
    wait(lambda: "bolt" in labels().lower() and "54" in labels(), "Second record")
    assert "hinge" not in labels().lower()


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
        source = root / MODULE
        source.write_bytes(SOURCE)
        layout = root / "hug.layout.toml"
        for kind in RULES:
            print("Checking", kind, flush=True)
            design = settings(kind)
            layout.write_text(design)
            os.chdir(root)
            with running(launcher.with_name("app-only"), "hug", "ui", MODULE) as child:
                os.chdir(tmp)
                ui = controls("org.hugapi.hug_flutter")
                pid = wait(
                    lambda ui=ui: next(ui.nodes(), None), "Window"
                ).get_process_id()
                try:
                    exercise(ui, wait, kind)
                except Exception:
                    print(
                        [
                            (n.get_role_name(), n.get_name())
                            for n in ui.nodes()
                            if n.get_name()
                        ],
                        flush=True,
                    )
                    raise
                time.sleep(0.85)
                close_window(pid)
                assert child.wait(timeout=10) == 0
            assert set(root.iterdir()) == {source, layout}
            assert source.read_bytes() == SOURCE and layout.read_text() == design
    print("Verified projected results in all twelve Linux views.")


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
            sandbox(launcher, projects, scenario="projection")
