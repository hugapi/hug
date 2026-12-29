"""Inspect the shared journal without importing it. Use --web for Chromium."""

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

EXTRA = """
from hug import sync
_remote = sync.dynamodb(client, "table-canary").collection("cloud-canary", Activity)
_copy = sync.replica("cache-canary.sqlite3", "cloud-canary", Activity,
    household="household-canary", subject="subject-canary")

def capture(title: str):
    return _copy.add(Activity(title, datetime.now(UTC)))

def exchange():
    return _copy.sync(send)
"""
MARKER = 'from pathlib import Path as _Path\n_Path("imported").touch()\n'
BASIC = [
    "Local SQLite",
    "record → .add",
    "correct → .update",
    "recent → .snapshots",
    "Public result · title, occurred",
    "Access unknown",
]
REMOTE = [
    "AWS DynamoDB sync authority",
    "Offline SQLite replica",
    "Queue locally",
    "Send pending changes",
]
STATES = {
    "Pending": "No receipt yet",
    "Confirmed": "09:10",
    "Conflict": "Newer revision preserved",
    "Failed": "Change rejected",
}


def inspect(expected, tap, tree, check):
    tap("Data and sync")
    check("Local SQLite")
    visible = tree()
    for name in expected:
        assert name in visible, name
    assert "canary" not in visible and "journal.sqlite3" not in visible
    tap("Explore offline sync")
    for state, receipt in STATES.items():
        if state != "Pending":
            tap(state)
        check(receipt)
    tap("record → .add")
    check("Activity · Write records")


def chromium(launcher, root, expected):
    from playwright.sync_api import expect, sync_playwright
    from rehearse import visit

    with (
        sync_playwright() as engine,
        engine.chromium.launch() as browser,
        visit(
            browser, root, [launcher, "hug", "design", "--web", "--no-open", "."]
        ) as page,
    ):
        page.set_viewport_size({"width": 1300, "height": 1500})
        body = page.locator("body")

        def tap(name):
            page.get_by_role(
                "checkbox" if name in STATES else "button",
                name=name,
                exact=name == "Data and sync",
            ).first.dispatch_event("click")

        def check(name):
            expect(page.get_by_text(name, exact=False).first).to_be_attached()

        try:
            check("Data and sync")
            calls = []
            page.on(
                "request",
                lambda r: calls.append(r.method) if r.method == "POST" else None,
            )
            inspect(expected, tap, body.aria_snapshot, check)
            assert not calls
        except Exception:
            print(body.aria_snapshot()[-2300:], flush=True)
            raise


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
        expected = BASIC + (
            REMOTE if "table-canary" in Path("file.py").read_text() else []
        )
        with running(launcher, "hug", "design", ".") as child:
            os.chdir(tmp)
            ui = controls("com.example.hug_studio_flutter")

            def tree():
                return " ".join(n.get_name() or "" for n in ui.nodes())

            def tap(name):
                node = wait(
                    lambda: next(
                        (
                            n
                            for n in ui.nodes()
                            if name in (n.get_name() or "") and n.get_n_actions()
                        ),
                        None,
                    ),
                    name,
                )
                ui.tap(node.get_role_name(), name)

            try:
                inspect(
                    expected, tap, tree, lambda name: wait(lambda: name in tree(), name)
                )
            except Exception:
                print(
                    [
                        (n.get_role_name(), n.get_name())
                        for n in ui.nodes()
                        if n.get_name()
                    ][-55:],
                    flush=True,
                )
                raise
            pid = next(ui.nodes()).get_process_id()
            time.sleep(0.8)
            close_window(pid)
            assert child.wait(timeout=10) == 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("launcher", type=Path)
    parser.add_argument("--web", action="store_true")
    parser.add_argument("--fixture", type=Path)
    args = parser.parse_args()
    launcher = args.launcher.resolve(strict=True)
    if not __debug__:
        parser.error("Assertions required.")
    if HERE == Path("/trial"):
        native(launcher)
    else:
        fixture = args.fixture or HERE.parents[1] / "examples/shared_journal/file.py"
        for extra in ("", EXTRA):
            with tempfile.TemporaryDirectory(dir=launcher.parent) as folder:
                root = Path(folder)
                source = root / "file.py"
                text = MARKER + fixture.read_text() + extra
                source.write_text(text)
                if args.web:
                    chromium(launcher, root, BASIC + (REMOTE if extra else []))
                else:
                    from rehearse_interrupt_native import sandbox

                    sandbox(launcher, folder, scenario="storage")
                assert list(root.iterdir()) == [source] and source.read_text() == text
        print(
            "Verified static SQLite, replica and DynamoDB inspection, simulated states and local writer selection."
        )
