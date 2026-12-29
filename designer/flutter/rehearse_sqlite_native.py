"""Build and restart a fictional local journal on a disposable Linux desktop."""

import argparse
import os
import socket
import sqlite3
import sys
import tempfile
import time
from contextlib import ExitStack, closing, contextmanager
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
HEADING = "Workshop journal"
TITLE = "Repaint the toolshed"
MODULE = "activities.py"
DATABASE = "activities.sqlite3"


def labels(ui):
    return "\n".join(n.get_name() or "" for n in ui.nodes())


def sketch(root, ui, wait):
    ui.tap("button", "Blank canvas")
    ui.tap("button", "Add heading")
    ui.enter("Heading text", HEADING)
    ui.tap("button", "Add collection")
    ui.enter("Record name", "Activity")
    wait(lambda: MODULE in labels(ui), "Derived names")
    ui.tap("check box", "Keep records in SQLite")
    wait(lambda: DATABASE in labels(ui), "SQLite disclosure")
    ui.tap("button", "Open canvas")
    wait(lambda: ui.find("button", "Edit collection"), "Preview ready")
    assert not list(root.iterdir())
    for action in ("Cancel", "Save changes"):
        ui.tap("button", "Review changes")
        wait(lambda: ui.find("button", "Save changes"), "Review")
        review = labels(ui)
        for note in (MODULE, DATABASE, "No sign-in or synchronization", "UTC"):
            assert note in review, note
        assert not list(root.iterdir())
        ui.tap("button", action)
        if action == "Cancel":
            wait(lambda: ui.find("button", "Review changes"), "Cancelled")
            assert not list(root.iterdir())
    wait(lambda: ui.find("button", "Run app"), "Saved")
    assert {p.name for p in root.iterdir()} == {MODULE, "hug.layout.toml"}
    source = (root / MODULE).read_text()
    assert "NotImplementedError" not in source
    for expected in (
        "datetime.now(UTC)",
        "_items.add(activity)",
        "_items.recent(",
        "hug.refresh(activities, after=create_activity)",
    ):
        assert expected in source
    assert HEADING in (root / "hug.layout.toml").read_text()


def snapshot(root):
    # Query the trial store only after the independent app has exited.
    uri = (root / DATABASE).as_uri() + "?mode=ro"
    with closing(sqlite3.connect(uri, uri=True)) as database:
        (row,) = database.execute(
            "SELECT id, revision, payload FROM hug_records WHERE collection = ?",
            ("items",),
        ).fetchall()
    assert row[1] == 1 and TITLE in row[2]
    return row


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

        @contextmanager
        def window(*, studio):
            executable = launcher if studio else launcher.with_name("app-only")
            command = ["design", "."] if studio else ["ui", MODULE]
            os.chdir(root)
            with running(executable, "hug", *command) as child:
                os.chdir(tmp)
                ui = controls(
                    "com.example.hug_studio_flutter"
                    if studio
                    else "org.hugapi.hug_flutter"
                )
                try:
                    yield ui
                except Exception:
                    print(labels(ui)[:3500], flush=True)
                    raise
                pid = next(ui.nodes()).get_process_id()
                time.sleep(0.85)
                close_window(pid)
                assert child.wait(timeout=10) == 0

        with window(studio=True) as ui:
            sketch(root, ui, wait)
        before = {p.name: p.read_bytes() for p in root.iterdir()}
        with window(studio=True) as ui:
            ui.tap("button", "Data and sync")
            wait(lambda: "Local SQLite" in labels(ui), "SQLite location")
            facts = labels(ui)
            assert ".add" in facts and ".recent" in facts
            assert DATABASE not in facts
        assert before == {p.name: p.read_bytes() for p in root.iterdir()}
        with window(studio=False) as ui:
            wait(lambda: "No entries yet." in labels(ui), "Empty history")
            assert HEADING in labels(ui)
            ui.enter("Title", TITLE)
            ui.tap("button", "Create Activity")
            wait(lambda: "Title, " + TITLE in labels(ui), "New row")
        row = snapshot(root)
        with window(studio=False) as ui:
            wait(lambda: "Title, " + TITLE in labels(ui), "Reloaded row")
            assert HEADING in labels(ui)
        assert row == snapshot(root)
        assert all((root / name).read_bytes() == data for name, data in before.items())
    print(
        "Verified native SQLite sketch, review, cancellation, storage inspection, insertion and standalone restart with one unchanged row."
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
            sandbox(launcher, projects, scenario="sqlite")
