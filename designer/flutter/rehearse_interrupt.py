"""Interrupt only the installed editor child publishing a disposable sketch.

Linux, a private local filesystem and a paired test launcher are required.
Scheduling can miss the boundary. Every retry starts with a fresh project,
a new review and a new child. Never replay an interrupted save.
"""

import argparse
import hashlib
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from contextlib import contextmanager
from pathlib import Path
from threading import Timer

sys.path.insert(0, str(Path(__file__).resolve().parent))

SOURCE = "activities.py"
LAYOUT = "hug.layout.toml"
DRAFT = {
    "op": "sketch",
    "mode": "review",
    "path": SOURCE,
    "record": "Activity",
    "writer": "create_activity",
    "reader": "activities",
    "parameter": "activity",
    "fields": [{"name": "title", "kind": "str"}],
    "timestamp": "recorded",
    "layout": "stack",
}


def installed(launcher, cwd):
    # Get the actual executable, never try to follow a launcher's children.
    def query(*args):
        return subprocess.check_output(
            [launcher, *args], cwd=cwd, text=True, timeout=10
        ).strip()

    scripts = Path(
        query(
            "python",
            "-IB",
            "-c",
            "import sysconfig; print(sysconfig.get_path('scripts'))",
        )
    )
    assert scripts.is_absolute()
    return scripts / "hug-studio", scripts / "hug", query("hug", "--protocol")


@contextmanager
def editor(command, root):
    binary, hug, protocol = command
    with subprocess.Popen(
        [
            binary,
            "--studio-pipe",
            "--project",
            root,
            "--hug",
            hug,
            "--hug-protocol",
            protocol,
        ],
        cwd=root,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
    ) as child:
        watchdog = Timer(20, child.kill)
        watchdog.start()
        try:
            yield child
        finally:
            child.stdin.close()
            child.wait(timeout=22)
            watchdog.cancel()


def send(child, data):
    child.stdin.write(json.dumps(data).encode() + b"\n")
    child.stdin.flush()


def ask(child, data, *, denied=False):
    send(child, data)
    reply = json.loads(child.stdout.readline())
    if denied:
        assert not reply["ok"] and "interrupted" in reply["error"], reply
    else:
        assert reply["ok"], reply
        return reply["result"]


def reviewed(child):
    review = ask(child, DRAFT)
    assert "raise NotImplementedError" in review["source"]
    assert SOURCE in review["diff"] and LAYOUT in review["diff"]
    return {**DRAFT, "mode": "save", "digest": review["digest"], "acknowledged": True}


def capture(command, base, undo):
    for attempt in range(1, 9):
        root = base / f"attempt-{attempt}"
        root.mkdir()
        with editor(command, root) as child:
            request = reviewed(child)
            if undo:
                assert ask(child, request)["saved"]
                reverse = {"op": "adaptive_undo"}
                request = {**reverse, "digest": ask(child, reverse)["digest"]}
            # Creation publishes Python first. Undo withdraws the layout first.
            edge = root / (LAYOUT if undo else SOURCE)
            assert edge.exists() == undo
            deadline = time.monotonic() + 3
            send(child, request)
            while os.path.exists(edge) == undo:
                if time.monotonic() >= deadline:
                    raise AssertionError("The first file did not change.")
            child.kill()
            assert child.wait(timeout=5) == -signal.SIGKILL
        if (root / SOURCE).exists() and not (root / LAYOUT).exists():
            print("Undo" if undo else "Create", "interrupted on attempt", attempt)
            return root
    raise AssertionError("Missed the publication boundary in eight fresh projects.")


def verify(root, clean, undo):
    [marker] = root.glob(".guibuilder-*.recovery")
    assert re.fullmatch(r"\.guibuilder-[0-9a-f]{32}\.recovery", marker.name)
    assert marker.is_dir() and not marker.is_symlink()
    assert set(root.iterdir()) == {marker, root / SOURCE}
    assert (root / SOURCE).read_bytes() == (clean / SOURCE).read_bytes()
    slot = marker / ("0.old" if undo else "1.new")
    review = marker / "review.json"
    assert set(marker.iterdir()) == {slot, review}
    assert all(
        path.is_file() and not path.is_symlink()
        for path in [slot, review, root / SOURCE]
    )
    assert slot.read_bytes() == (clean / LAYOUT).read_bytes()
    # Only compare fixture values. Never follow paths from the manifest.
    changes = json.loads(review.read_bytes())["changes"]
    names = [LAYOUT, SOURCE] if undo else [SOURCE, LAYOUT]
    for item, name in zip(changes, names, strict=True):
        assert item["file"] == name
        assert (
            item["before" if undo else "after"]
            == hashlib.sha256((clean / name).read_bytes()).hexdigest()
        )
        assert item["after" if undo else "before"] is None
    return marker


@contextmanager
def interrupted(command, base, clean, undo, surface):
    base.mkdir()
    root = capture(command, base, undo)
    marker = verify(root, clean, undo)
    backup = shutil.copytree(root, base / "backup")
    with editor(command, root) as child:
        assert ask(child, {"op": "project"})["recovery"] == [marker.name]
        ask(child, DRAFT, denied=True)
        ask(
            child,
            {"op": "adaptive_run_review", "scope": SOURCE, "surface": surface},
            denied=True,
        )
    edited = None

    def restore():
        nonlocal edited
        assert verify(root, clean, undo) == marker
        # Simulate the author's explicit choice to keep the sketch and a
        # concurrent Python edit. Never copy staged files into the project.
        edited = (
            (clean / SOURCE).read_bytes()
            + b'\nfrom pathlib import Path\nPath(__file__).with_name("imported").touch()\n'
        )
        (root / SOURCE).write_bytes(edited)
        with (root / LAYOUT).open("xb") as target:
            target.write((clean / LAYOUT).read_bytes())
        marker.rename(base / marker.name)

    yield root, marker, restore
    assert set(root.iterdir()) == {root / SOURCE, root / LAYOUT}
    assert (root / SOURCE).read_bytes() == edited
    assert (root / LAYOUT).read_bytes() == (clean / LAYOUT).read_bytes()
    for item in (backup / marker.name).iterdir():
        assert item.read_bytes() == (base / marker.name / item.name).read_bytes()


def reopen(browser, launcher, command, base, clean, undo):
    from playwright.sync_api import expect
    from rehearse import button, visit
    from rehearse_visual import exchange

    with (
        interrupted(command, base, clean, undo, "flutter_web") as (
            root,
            marker,
            restore,
        ),
        visit(
            browser, root, [launcher, "hug", "design", "--web", "--no-open", "."]
        ) as page,
    ):
        notice = page.get_by_text("Review interrupted saves", exact=True)
        expect(notice).to_be_attached()
        assert marker.name in page.locator("body").aria_snapshot()
        expect(button(page, "Save changes")).to_have_count(0)
        restore()
        with exchange(page, "op", "rescan") as refresh:
            button(page, "Refresh from disk").click()
        assert refresh.value.json()["result"]["recovery"] == []
        expect(notice).to_have_count(0)


def main():
    from playwright.sync_api import sync_playwright

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("launcher", type=Path)
    launcher = parser.parse_args().launcher.resolve(strict=True)
    if sys.platform != "linux" or not __debug__:
        parser.error("Use Linux with Python assertions enabled.")
    for name in (
        "GUIBUILDER_BIN",
        "GUIBUILDER_HISTORY_DIR",
        "HUG_DESIGNER_HISTORY_DIR",
    ):
        os.environ.pop(name, None)
    with tempfile.TemporaryDirectory() as workspace, sync_playwright() as playwright:
        base = Path(workspace).resolve()
        command = installed(launcher, base)
        clean = base / "clean"
        clean.mkdir()
        with editor(command, clean) as child:
            assert ask(child, reviewed(child))["saved"]
        browser = playwright.chromium.launch()
        try:
            for undo in (False, True):
                reopen(
                    browser,
                    launcher,
                    command,
                    base / ("undo" if undo else "create"),
                    clean,
                    undo,
                )
        finally:
            browser.close()
    print(
        "Installed recovery blocked changes and Run review, retained edits and refreshed cleanly."
    )


if __name__ == "__main__":
    main()
