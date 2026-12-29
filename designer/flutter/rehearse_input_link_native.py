"""Approve, save and undo a record input reference in isolated Linux studio."""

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

SOURCE = b"""from dataclasses import dataclass
from typing import Annotated
import hug

@dataclass
class Activity:
    title: str
    archived: bool = False

db = hug.store.sqlite("draft.sqlite3")
activities = db.collection("activities", Activity)
ActivityID = Annotated[int, hug.Reference(activities, label='title', archived="archived")]

@dataclass
class Draft:
    activity: int  # Keep this comment.

def choose(draft: Draft) -> int:
    return draft.activity
""".replace(b"\n", b"\r\n")
LINKED = SOURCE.replace(b"activity: int", b"activity: ActivityID")
CONSENT = "I reviewed access and confirmed this input record is not stored"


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
        source = root / "draft.py"
        source.write_bytes(SOURCE)
        os.chdir(root)
        with running(launcher, "hug", "design", source.name) as child:
            os.chdir(tmp)
            ui = controls("com.example.hug_studio_flutter")

            def labels():
                return " ".join(
                    " ".join(n.get_name() or "" for n in ui.nodes()).split()
                )

            def tap(label):
                ui.tap("button", label)
                time.sleep(0.35)

            def check(before):
                assert set(root.iterdir()) == {source}
                assert source.read_bytes() == before

            def review(action, old, new, before, after):
                wait(lambda: ui.find("button", action), action)
                visible = labels()
                for disclosure in (
                    "Review input reference",
                    "choose(draft.activity)",
                    "Activity.title",
                    "No data is migrated",
                    "field annotation only",
                    f"- {old} + {new}",
                ):
                    assert disclosure in visible, disclosure
                assert "draft.sqlite3" not in visible
                check(before)
                assert not ui.find("button", action).get_n_actions()
                ui.tap("check box", CONSENT)
                wait(lambda: ui.find("button", action).get_n_actions(), action)
                check(before)
                tap(action)
                wait(lambda: source.read_bytes() == after, "Change only the annotation")
                wait(lambda: not ui.find("button", action), "Close review")
                check(after)

            try:
                tap("Data model")
                pid = next(ui.nodes()).get_process_id()
                tap("Draft")
                tap("Link activity")
                wait(lambda: "Link Draft.activity" in labels(), "Reference choices")
                assert "Archive flag archived" in labels()
                tap("Activity · title")
                review("Save input link", "int", "ActivityID", SOURCE, LINKED)
                tap("Data model")
                tap("Draft")
                wait(lambda: "activity → Activity" in labels(), "New reference")
                assert "archive flag archived" in labels()
                tap("Close")
                tap("Undo")
                review("Undo link", "ActivityID", "int", LINKED, SOURCE)
                tap("Data model")
                tap("Draft")
                wait(lambda: ui.find("button", "Link activity"), "Unlinked draft")
                assert "activity → Activity" not in labels()
                tap("Close")
            except Exception:
                print(labels()[-2200:], flush=True)
                raise
            time.sleep(0.8)
            close_window(pid)
            assert child.wait(timeout=10) == 0
        check(SOURCE)
    print(
        "Verified picker choices, disclosure and consent twice, exact CRLF input annotation change and undo. No database created."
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
            sandbox(launcher, folder, scenario="input_link")
