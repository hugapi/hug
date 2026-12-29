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

from projection_fixture import (
    BOUNDED,
    CALLS,
    ERROR,
    FULL,
    HIDDEN,
    MODULE,
    NAMES,
    PAGED,
    RULES,
    SOURCE,
    TRACE,
    settings,
)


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


def paginate(ui, wait, kind, calls):
    def tree():
        text = " ".join(" ".join(n.get_name() or "" for n in ui.nodes()).split())
        assert not any(value in text for value in HIDDEN), text
        return text.lower()

    def page(step, first, total):
        expected = CALLS[: step + 1]
        wait(
            lambda: calls.exists() and calls.read_text().splitlines() == expected,
            f"Read {step}",
        )
        wait(
            lambda: ui.find("button", "Newest" if first >= 2 else "Older"), "Navigation"
        )
        if kind == "summary":
            wait(lambda: f"units total · {total}" in tree(), f"Summary {total}")
            assert not any(name.lower() in tree() for name in NAMES)
            return
        wait(
            lambda: (
                ui.find("text", "Search this page")
                and not ui.find("button", "Clear search")
            ),
            "Page reset",
        )
        name = NAMES[first]
        if kind == "selection":
            ui.tap("button", "Choose a record")
            ui.tap("button", f"1 · {name}")
        wait(lambda: name.lower() in tree(), f"First record {name}")
        if step <= 2:
            ui.enter("Search this page", "priv")
            wait(lambda: "no matches on this page" in tree(), "Private field excluded")
            ui.enter("Search this page", name[:3])
            wait(lambda: "1 of 2 on this page" in tree(), "Local search")
        assert calls.read_text().splitlines() == expected

    page(1, 0, 126)
    ui.tap("button", "Older")
    page(2, 2, 47)
    ui.tap("button", "Newest")
    page(3, 0, 126)
    ui.tap("button", "Station · Stock")
    ui.tap("button", "Bench")
    assert calls.read_text().splitlines() == CALLS[:4]
    ui.tap("button", "Apply filters · Stock")
    page(4, 0, 103)
    ui.tap("button", "Older")
    page(5, 3, 16)
    ui.tap("button", "Newest")
    page(6, 0, 103)


def boundary(ui, wait, root):
    def text():
        return " ".join(" ".join(n.get_name() or "" for n in ui.nodes()).split())

    wait(lambda: FULL in text(), "All 100 records")
    ui.tap("button", "Add One")
    wait(
        lambda: ERROR in text() and "Saved once" in text(),
        "Refuse overflow after write",
    )
    assert "records on this page" not in text()
    (root / "overflow").unlink()
    ui.tap("button", "Refresh")
    wait(lambda: FULL in text() and ERROR not in text(), "Retry read only")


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
        paged = source.exists()
        data = PAGED if paged else SOURCE
        source.write_bytes(data)
        calls = root / "calls"
        layout = root / "hug.layout.toml"
        for kind in [*RULES, *(["boundary"] if paged else [])]:
            print("Checking", kind, flush=True)
            limit = kind == "boundary"
            if limit:
                data = BOUNDED
                source.write_bytes(data)
            design = settings("summary" if limit else kind)
            layout.write_text(design)
            os.chdir(root)
            with running(launcher.with_name("app-only"), "hug", "ui", MODULE) as child:
                os.chdir(tmp)
                ui = controls("org.hugapi.hug_flutter")
                pid = wait(
                    lambda ui=ui: next(ui.nodes(), None), "Window"
                ).get_process_id()
                try:
                    if limit:
                        boundary(ui, wait, root)
                    elif paged:
                        paginate(ui, wait, kind, calls)
                    else:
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
            if paged:
                assert calls.read_text().splitlines() == (TRACE if limit else CALLS)
                calls.unlink()
            assert set(root.iterdir()) == {source, layout}
            assert source.read_bytes() == data and layout.read_text() == design
    print("Verified projected results in all twelve Linux views.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("launcher", type=Path)
    parser.add_argument("--paged", action="store_true")
    args = parser.parse_args()
    launcher = args.launcher.resolve(strict=True)
    if sys.platform != "linux" or not __debug__:
        parser.error("Use Linux with Python assertions enabled.")
    if HERE == Path("/trial"):
        desktop(launcher)
    else:
        from rehearse_interrupt_native import sandbox

        with tempfile.TemporaryDirectory(dir=launcher.parent) as projects:
            if args.paged:
                (Path(projects) / MODULE).write_bytes(PAGED)
            sandbox(launcher, projects, scenario="projection")
