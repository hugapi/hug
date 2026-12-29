"""Exercise the Data model in installed Linux studio or --web.

The project contains a real but disposable SQLite file. On Linux an inotify
watch rejects even a read-only open, independently of the import sentinel.
"""

import argparse
import ctypes
import os
import select
import socket
import sqlite3
import sys
import tempfile
import time
from contextlib import ExitStack, closing
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

SOURCE = """from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path as _Path
from typing import Annotated

import hug

_Path("imported").touch()


@dataclass
class Activity:
    title: str
    nickname: str
    archived: bool = False
    created: datetime = field(init=False, default_factory=lambda: datetime.now(UTC))


_db = hug.store.sqlite("store_canary.sqlite3")
_activities = _db.collection("activity_canary", Activity)
ActivityID = Annotated[int, hug.Reference(_activities, label="title", archived="archived")]


@dataclass
class Event:
    activity: ActivityID
    note: str = "default_canary"


_events = _db.collection("event_canary", Event)


def record(activity: Activity):
    _activities.add(activity)


def recent() -> list[Activity]:
    return list(_activities.recent().items)


def log(event: Event):
    _events.add(event)


hug.refresh(recent, after=record)
"""


def clean(text):
    assert "canary" not in text and "sqlite3" not in text, (
        "Disclosed private fixture details"
    )


def inspect(tap, check):
    tap("Data model")
    check("Record · Activity")
    tap("Event")
    check("Record · Event")
    check("activity → Activity")
    tap("Preview activity picker")
    check("Sample title · example A")
    check("Sample title · example B")
    tap("Sample title · example B")
    check("Simulated selection · example B")
    tap("activity → Activity")
    check("Record · Activity")


def chromium(launcher, root):
    from playwright.sync_api import expect, sync_playwright
    from rehearse import visit

    with (
        sync_playwright() as engine,
        engine.chromium.launch() as browser,
        visit(
            browser, root, [launcher, "hug", "design", "--web", "--no-open", "."]
        ) as page,
    ):
        page.set_viewport_size({"width": 1300, "height": 1260})
        responses = []
        page.on(
            "response",
            lambda r: responses.append(r) if r.request.method == "POST" else None,
        )
        body = page.locator("body")

        def check(name):
            expect(page.get_by_text(name, exact=False).first).to_be_attached()
            clean(body.aria_snapshot())

        def tap(name):
            page.get_by_role("button", name=name, exact=True).click()

        check("Data model")
        assert [r.request.post_data_json["op"] for r in responses] == ["project"]
        clean(responses[0].text())
        calls = []
        page.on(
            "request", lambda r: calls.append(r.method) if r.method == "POST" else None
        )
        try:
            inspect(tap, check)
        except Exception:
            print(body.aria_snapshot()[-2000:], flush=True)
            raise
        assert not calls


def native(launcher):
    assert socket.if_nameindex() == [(1, "lo")]
    assert (
        not {"DISPLAY", "WAYLAND_DISPLAY", "DBUS_SESSION_BUS_ADDRESS"}
        & os.environ.keys()
    )
    from native_smoke import close_window, controls, isolate, running, wait

    with tempfile.TemporaryDirectory() as tmp, ExitStack() as stack:
        isolate(Path(tmp), stack)
        os.chdir("/projects")
        with running(launcher, "hug", "design", ".") as child:
            os.chdir(tmp)
            ui = controls("com.example.hug_studio_flutter")

            def tree():
                return " ".join(n.get_name() or "" for n in ui.nodes())

            def tap(name):
                ui.tap("button", name)
                time.sleep(0.35)

            def check(name):
                wait(lambda: name in tree(), name)
                clean(tree())

            source = Path("/projects/file.py")
            original = SOURCE.encode()
            revised = original.replace(b'label="title"', b'label="nickname"')
            assert revised != original

            def approve(action, old, new, before, after):
                check("Review picker label")
                check(f'- "{old}"')
                check(f'+ "{new}"')
                assert source.read_bytes() == before
                assert not ui.find("button", action).get_n_actions()
                ui.tap("check box", "I reviewed who may see the new label")
                wait(lambda: ui.find("button", action).get_n_actions(), action)
                assert source.read_bytes() == before
                tap(action)
                wait(lambda: source.read_bytes() == after, "Exact label change")
                wait(lambda: not ui.find("button", action), "Closed label review")

            try:
                check("Data model")
                inspect(tap, check)
                tap("Event")
                tap("Review nickname as activity label")
                approve("Save picker label", "title", "nickname", original, revised)
                tap("Data model")
                tap("Event")
                check("Linked ID · label nickname")
                tap("Preview activity picker")
                check("Sample nickname · example B")
                tap("Cancel")
                tap("Close")
                tap("Undo")
                approve("Undo label change", "nickname", "title", revised, original)
                tap("Data model")
                tap("Event")
                check("Linked ID · label title")
                tap("Close")
                print("Verified consent, exact picker label edit and reviewed undo.")
            except Exception:
                print(tree()[-2000:], flush=True)
                raise
            close_window(next(ui.nodes()).get_process_id())
            assert child.wait(timeout=10) == 0


def trial(root, launcher, web):
    source = root / "file.py"
    source.write_text(SOURCE)
    db = root / "store_canary.sqlite3"
    with closing(sqlite3.connect(db)) as connection:
        connection.executescript(
            "CREATE TABLE fixture (title TEXT); INSERT INTO fixture VALUES ('private_canary');"
        )
    original = db.read_bytes()
    with ExitStack() as stack:
        if sys.platform == "linux":
            libc = ctypes.CDLL(None)
            watch = libc.inotify_init1(os.O_CLOEXEC)
            assert watch >= 0
            stack.callback(os.close, watch)
            assert libc.inotify_add_watch(watch, os.fsencode(db), 0x20) >= 0  # IN_OPEN
        if web:
            chromium(launcher, root)
        else:
            from rehearse_interrupt_native import sandbox

            sandbox(launcher, str(root), scenario="data")
        if sys.platform == "linux":
            assert not select.select([watch], [], [], 0)[0], (
                "Studio opened the SQLite file"
            )
    assert set(root.iterdir()) == {source, db} and source.read_text() == SOURCE
    assert db.read_bytes() == original


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("launcher", type=Path)
    parser.add_argument("--web", action="store_true")
    args = parser.parse_args()
    launcher = args.launcher.resolve(strict=True)
    if not __debug__:
        parser.error("Use Python with assertions enabled.")
    if HERE == Path("/trial"):
        native(launcher)
    else:
        with tempfile.TemporaryDirectory(dir=launcher.parent) as folder:
            trial(Path(folder), launcher, args.web)
        print(
            "Verified record navigation and collision-safe simulated selection without importing Python or opening SQLite."
        )
