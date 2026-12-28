"""Promote a nested passive record layout on an isolated KWin desktop."""

import argparse
import os
import socket
import sys
import tempfile
import time
import tomllib
from contextlib import ExitStack, contextmanager
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

LAYOUT = b"""[modules."activities.py"]
hidden = ["activities.py:export_activity"]

[visual."activities.py"]
version = 1
blocks = [
  {kind="heading", id="heading", text="Workshop journal"},
  {kind="row", id="pair", children=[
    {kind="column", id="left", children=[{kind="tool", id="entry", target="activities.py:create_activity"}]},
    {kind="tool", id="list", target="activities.py:activities"},
  ]},
]

[visual."activities.py".results."activities.py:activities".wide]
kind = "table"
fields = ["title", "timestamp", "author"]

[visual."activities.py".results."activities.py:activities".narrow]
kind = "cards"
title = "title"
fields = ["title"]
# Preserve this unrelated comment.
""".replace(b"\n", b"\r\n")
REOPEN = "Open page home · app.py"
COPY = "Copy form and table to page"
KEY = "app.py:home/activities"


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
        module = root / "activities.py"
        page = root / "app.py"
        layout = root / "hug.layout.toml"
        source = (HERE / module.name).read_bytes() + (
            b"\nfrom pathlib import Path\nPath(__file__).with_suffix('.imported').touch()\n"
        )
        module.write_bytes(source)
        layout.write_bytes(LAYOUT)
        original = {module: source, layout: LAYOUT}
        ui = controls("com.example.hug_studio_flutter")

        def check(expected):
            assert {p: p.read_bytes() for p in root.iterdir()} == expected

        def labels():
            text = " ".join(" ".join(n.get_name() or "" for n in ui.nodes()).split())
            assert "_internal" not in text and "private-example" not in text
            return text

        def tap(label, role="button"):
            ui.tap(role, label)
            time.sleep(0.35)

        @contextmanager
        def window(target):
            os.chdir(root)
            with running(launcher, "hug", "design", target) as child:
                os.chdir(tmp)
                try:
                    yield
                    pid = next(ui.nodes()).get_process_id()
                    time.sleep(0.85)
                    close_window(pid)
                    assert child.wait(timeout=10) == 0
                except Exception:
                    print(labels()[-3200:], flush=True)
                    raise
            wait(lambda: not list(ui.nodes()), "Closed studio")

        def review(expected):
            wait(lambda: ui.find("check box", "I reviewed"), "Review required")
            text = labels()
            assert KEY in text and "hug.layout.toml" in text, text
            assert "Preserve this unrelated comment" not in text
            assert not ui.find("button", "Save changes").get_n_actions()
            check(expected)
            return text

        def approve(expected):
            review(expected)
            tap("I reviewed", "check box")
            check(expected)
            tap("Save changes")
            wait(lambda: not ui.find("button", "Save changes"), "Closed review")

        with window("."):
            tap(COPY)
            wait(lambda: ui.find("button", "Set up page"), "Consent to copying")
            text = labels()
            assert "passive list display" in text and "hug.layout.toml" in text, text
            check(original)
            tap("Set up page")
            tap("Review Python")
            text = review(original)
            assert (
                "passive snapshot" in text and "beginning of the returned list" in text
            )
            assert "Opening / automatically calls activities.py:activities" in text
            assert "Read again after create_activity_form succeeds" in text
            tap("Back")
            check(original)
            tap("Review Python")
            approve(original)
            wait(lambda: REOPEN in labels(), "Created page")
            saved = {**original, page: page.read_bytes(), layout: layout.read_bytes()}
            check(saved)
            assert b"hug.row(" in saved[page] and saved[page].count(b"hug.column(") == 2
            assert b"refresh_on=create_activity_form.success" in saved[page]
            assert (
                b"export_activity" not in saved[page]
                and b"_internal" not in saved[page]
            )
            assert saved[layout].startswith(LAYOUT)
            assert b"\n" not in saved[layout].replace(b"\r\n", b"")
            settings = tomllib.loads(saved[layout].decode())
            projection = settings["appearance"][KEY]
            assert projection["columns"] == ["title", "author", "timestamp"]
            assert (
                projection["result"]
                == settings["visual"][module.name]["results"][
                    "activities.py:activities"
                ]
            )
            tap("Undo")
            approve(saved)
            wait(lambda: ui.find("button", "Redo"), "Removed page")
            check(original)
            tap("Redo")
            approve(original)
            wait(lambda: REOPEN in labels(), "Restored page")
            check(saved)

        with window(page.name):
            tap("Compare page sizes")
            wait(lambda: ui.find("button", "Close page preview"), "Reopened preview")
            text = labels()
            assert "Simulated · No application code runs." in text
            assert "Wide web size" in text and "iPhone size" in text
            assert text.count("Workshop journal") == 2
            # Both panes show the title, only the wide table shows the timestamp.
            assert text.count("Title, Example 1") == 2, text
            assert text.count("Timestamp, Example 1") == 1, text
            assert not any(
                n.get_name() in ("Create Activity", "Refresh") and n.get_n_actions()
                for n in ui.nodes()
            )
            check(saved)
            tap("Close page preview")
        check(saved)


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
            sandbox(launcher, folder, scenario="promote")
        print(
            "Verified reviewed calls, exact two-file undo and redo, inert responsive reopen."
        )
