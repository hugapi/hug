"""Trace a mapping in Linux studio and explicitly replace a standalone app draft.

Requires the post-AP renderer with page-local selection across searches.
"""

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

DESIGN = """[modules."activities.py"]
hidden = ["activities.py:export_activity"]
[visual."activities.py"]
version = 1
results = {"activities.py:activities" = {shared = {kind = "selection", fields = ["title"], title = "title", search = true}}}
prefills = {"activities.py:activities" = {target = "activities.py:create_activity", fields = {"activity.title" = "title"}}}
"""


def exercise(ui, wait):
    def shown(label):
        return any(label in (n.get_name() or "") for n in ui.nodes())

    def draft(title="Keep"):
        wait(lambda: ui.find("text", "Activity · Author"), "Form visible")
        assert ui.value("Activity · Title") == title
        assert ui.value("Activity · Author") == "Aster"

    def select(option):
        ui.tap("button", "Choose a record")
        ui.tap("button", option)
        wait(lambda: ui.find("button", "Prefill form"), "Selected record")
        draft()

    def search(query, count, position=None):
        ui.enter("Search this page", query)
        wait(lambda: shown(count), count)
        selected = position is not None
        if selected:
            wait(
                lambda: shown(f"{position} · Sort") and shown("Title, Sort"),
                "Retain Sort",
            )
        else:
            wait(
                lambda: not ui.find("button", "Prefill form"),
                "Withdraw previous selection",
            )
        assert bool(ui.find("button", "Prefill form")) == selected, query
        assert bool(ui.find("button", "Clear selection")) == selected, query
        assert not shown("Replace draft fields?")
        draft()

    wait(lambda: shown("Choose a record"), "Initial rows")
    ui.enter("Activity · Title", "Keep")
    ui.enter("Activity · Author", "Aster")
    select("2 · Sort")
    # Position within a filtered list changes. The same underlying row
    # remains on the loaded page until hidden or replaced by a fresh page.
    search("o", "2 of 2", 2)
    search("sor", "1 of 2", 1)
    search("o", "2 of 2", 2)
    search("sort", "1 of 2", 1)
    search("box", "1 of 2")
    select("1 · Box")
    search("Linden", "No matches on this page.")
    ui.tap("button", "Clear search")
    wait(lambda: shown("Choose a record"), "Unselected after clearing search")
    assert not shown("Prefill form")
    select("2 · Sort")
    ui.tap("button", "Refresh")
    wait(lambda: shown("Choose a record"), "New snapshot clears selection")
    assert not shown("Prefill form")
    draft()
    select("2 · Sort")
    search("sor", "1 of 2", 1)
    for decision in ("Cancel", "Replace fields"):
        ui.tap("button", "Prefill form")
        wait(lambda: shown("Replace draft fields?"), "Review")
        assert shown('"Sort"') and shown("activity.title")
        assert not shown("activity.author")
        ui.tap("button", decision)
        wait(lambda: not shown("Replace draft fields?"), decision)
        if decision == "Replace fields":
            wait(lambda: ui.value("Activity · Title") == "Sort", decision)
            draft("Sort")
        else:
            draft()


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
        data = (
            (HERE / source.name)
            .read_text()
            .replace(
                "_activities: list[Activity] = []",
                '_activities: list[Activity] = [Activity("Sort","Maple"), Activity("Box","Linden")]',
            )
            .replace(
                "_activities.append(activity)",
                'from pathlib import Path\n    Path("submitted").touch()\n    _activities.append(activity)',
            )
        )
        assert 'Path("submitted").touch()' in data
        data = (
            "from pathlib import Path as _Path\n"
            'with _Path("imports").open("a") as _trace:\n    _trace.write("i")\n' + data
        )
        source.write_text(data)
        layout = root / "hug.layout.toml"
        layout.write_text(DESIGN)
        os.chdir(root)
        with running(launcher, "hug", "design", "activities.py") as child:
            os.chdir(tmp)
            ui = controls("com.example.hug_studio_flutter")
            ui.tap("button", "Select Create Activity")

            def check_mapping():
                names = [n.get_name() or "" for n in ui.nodes()]
                assert any("title → activity.title" in name for name in names)
                assert not any("Linden" in name or "Maple" in name for name in names)
                assert set(root.iterdir()) == {source, layout}
                assert source.read_text() == data and layout.read_text() == DESIGN

            wait(lambda: ui.find("button", "Edit prefill from activities"), "Writer")
            check_mapping()
            ui.tap("button", "Edit prefill from activities")
            wait(lambda: ui.find("button", "Prefill create_activity"), "Reader")
            check_mapping()
            ui.tap("button", "Prefill create_activity")
            wait(lambda: ui.find("button", "Edit prefill from activities"), "Writer")
            check_mapping()
            pid = next(ui.nodes()).get_process_id()
            time.sleep(0.85)
            close_window(pid)
            assert child.wait(timeout=10) == 0
        os.chdir(root)
        with running(
            launcher.with_name("app-only"), "hug", "ui", "activities.py"
        ) as child:
            os.chdir(tmp)
            ui = controls("org.hugapi.hug_flutter")
            try:
                exercise(ui, wait)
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
            pid = next(ui.nodes()).get_process_id()
            time.sleep(0.85)
            close_window(pid)
            assert child.wait(timeout=10) == 0
        assert set(root.iterdir()) == {source, layout, root / "imports"}
        assert (root / "imports").read_text() == "i"
        assert source.read_text() == data and layout.read_text() == DESIGN
    print(
        "Verified native selection, filtered page changes, cancellation and reviewed prefill without submission."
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
            sandbox(launcher, projects, scenario="select")
