"""Exercise the installed linked SQLite journal in a private Linux desktop.

Pass a disposable three-wheel test launcher, together with its sibling
app-only launcher. The fixture is the trusted examples/linked_journal.
"""

import argparse
import ctypes
import json
import os
import select
import shutil
import socket
import subprocess
import sys
import tempfile
import time
from contextlib import ExitStack
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
ROOT = Path("/projects")
SOURCES = ("file.py", "rehearse.py", "replica_app.py")


def probe(app, code):
    result = subprocess.run(
        [app, "python", "-IB", "-c", code],
        cwd=ROOT,
        check=True,
        timeout=30,
        stdout=subprocess.PIPE,
        text=True,
    )
    return json.loads(result.stdout)


def seed(app):
    return probe(
        app,
        """
import json, runpy
from pathlib import Path
from hug import sync
_, _, expected = runpy.run_path("rehearse.py")["exercise"](
    Path.cwd(), sync.sqlite("authority.db"), ("ari", "sky"), runpy.run_path("file.py"))
print(json.dumps(expected))
""",
    )


def snapshot(app):
    return probe(
        app,
        """
import json, runpy, sys
sys.path.insert(0, ".")
d = runpy.run_path("replica_app.py")
ops = d["cache"].operations()
rows = d["history"].snapshots().items
print(json.dumps({
    "states": {key: [value["state"],value["operation"]["id"]] for key,value in ops.items()},
    "entries": {row.id:[row.record.activity,row.record.person,row.record.note,row.revision] for row in rows},
}))
""",
    )


def journal(app, tmp, ids, capture):
    from native_smoke import close_window, controls, running, wait

    os.chdir(ROOT)
    with running(app, "hug", "ui", "replica_app.py") as child:
        os.chdir(tmp)
        ui = controls("org.hugapi.hug_flutter")

        def text():
            return " ".join(" ".join(n.get_name() or "" for n in ui.nodes()).split())

        def click(label):
            ui.tap("button", label)
            time.sleep(0.32)

        try:
            wait(
                lambda: "Blue glaze" in text() and "Glazing" in text(),
                "Confirmed entries",
            )
            pid = next(ui.nodes()).get_process_id()
            if capture:
                for field, name, key in (
                    ("Activity", "Blue glaze", ids["ari"][0]),
                    ("Person", "sky", ids["sky"][1]),
                ):
                    click("Choose " + field)
                    click(f"{name} · ID {key}")
                    wait(
                        lambda field=field: ui.find("button", "Change " + field), field
                    )
                ui.enter("Note", "Check kiln")
                time.sleep(0.35)
                click("Capture")
                wait(lambda: "Pending on this device" in text(), "Local receipt")
            for row in (
                "Blue glaze Person ari",
                "Glazing Person sky",
                "Blue glaze Person sky Note Check kiln",
            ):
                wait(lambda row=row: row in text(), row)
        except Exception:
            print(text()[-2600:], flush=True)
            raise
        time.sleep(0.8)
        close_window(pid)
        assert child.wait(timeout=10) == 0


def inspect(launcher, tmp, queued):
    from native_smoke import close_window, controls, running, wait

    before = {p: p.read_bytes() for p in ROOT.iterdir() if p.is_file()}
    os.chdir(ROOT)
    with ExitStack() as stack:
        # Reject even a read-only open of the fictional replica or authority.
        libc = ctypes.CDLL(None)
        watch = libc.inotify_init1(os.O_CLOEXEC)
        assert watch >= 0
        stack.callback(os.close, watch)
        for name in ("ari.db", "sky.db", "authority.db"):
            assert libc.inotify_add_watch(watch, os.fsencode(ROOT / name), 0x20) >= 0
        with running(launcher, "hug", "design", "replica_app.py") as child:
            os.chdir(tmp)
            ui = controls("com.example.hug_studio_flutter")

            def tap(label):
                ui.tap("button", label)
                time.sleep(0.35)

            def check(label):
                def text():
                    return " ".join(
                        " ".join(n.get_name() or "" for n in ui.nodes()).split()
                    )

                wait(lambda: label in text(), label)
                shown = text()
                for private in (
                    "Blue glaze",
                    "Glazing",
                    "Check kiln",
                    "ari.db",
                    "sky.db",
                    "authority.db",
                    *queued["states"],
                    *queued["entries"],
                    *(
                        str(key)
                        for row in queued["entries"].values()
                        for key in row[:2]
                    ),
                ):
                    assert private not in shown, "Leaked fixture data"

            tap("Data model")
            pid = next(ui.nodes()).get_process_id()
            tap("Event")
            check("activity → Activity")
            check("person → Person")
            check("Linked offline copy")
            tap("Inspect activity impact")
            check("Event.activity → Activity")
            check("Activity.title")
            check("Activity.archived")
            check("pending parent")
            check("capture → .add")
            tap("Back to model")
            check("Record · Event")
            check("person → Person")
            tap("Close")
            tap("Data and sync")
            check("Linked SQLite replica")
            check("capture → .add")
            time.sleep(0.8)
            close_window(pid)
            assert child.wait(timeout=10) == 0
        assert not select.select([watch], [], [], 0)[0], "Opened replica or authority"
    assert before == {p: p.read_bytes() for p in ROOT.iterdir() if p.is_file()}
    print(
        "Studio inspected both links, activity impact and offline dependency guidance without opening SQLite."
    )


def desktop(launcher):
    assert socket.if_nameindex() == [(1, "lo")]
    assert (
        not {"DISPLAY", "WAYLAND_DISPLAY", "DBUS_SESSION_BUS_ADDRESS"}
        & os.environ.keys()
    )
    from native_smoke import isolate

    app = launcher.with_name("app-only")
    with tempfile.TemporaryDirectory() as tmp, ExitStack() as stack:
        isolate(Path(tmp), stack)
        ids = seed(app)
        confirmed = snapshot(app)
        assert confirmed["entries"] == {
            str(entry): [activity, person, "", 1]
            for activity, person, entry in ids.values()
        }
        assert all(state == "confirmed" for state, _ in confirmed["states"].values())
        authority = (ROOT / "authority.db").read_bytes()
        journal(app, tmp, ids, True)
        queued = snapshot(app)
        pending = [
            (key, item)
            for key, item in queued["states"].items()
            if key not in confirmed["states"]
        ]
        [(key, (state, event))] = pending
        assert state == "pending" and str(event) not in confirmed["entries"]
        assert queued["states"] == {**confirmed["states"], key: [state, event]}
        assert queued["entries"] == {
            **confirmed["entries"],
            str(event): [ids["ari"][0], ids["sky"][1], "Check kiln", 1],
        }
        if (ROOT / ".check-studio").exists():
            inspect(launcher, tmp, queued)
        journal(app, tmp, ids, False)
        assert snapshot(app) == queued
        assert (ROOT / "authority.db").read_bytes() == authority
    print(
        "Reopened two confirmed links and one pending capture with exact activity, person, event and operation IDs. Local authority unchanged."
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("launcher", type=Path)
    parser.add_argument("--fixture", type=Path)
    parser.add_argument(
        "--studio",
        action="store_true",
        help="Also check inert Data model inspection between app launches.",
    )
    args = parser.parse_args()
    launcher = args.launcher.resolve(strict=True)
    if sys.platform != "linux" or not __debug__:
        parser.error("Use Linux with Python assertions enabled.")
    if HERE == Path("/trial"):
        desktop(launcher)
    else:
        from rehearse_interrupt_native import sandbox

        fixture = args.fixture or HERE.parents[1] / "examples" / "linked_journal"
        with tempfile.TemporaryDirectory(dir=launcher.parent) as folder:
            root = Path(folder)
            for name in SOURCES:
                shutil.copyfile(fixture / name, root / name)
            if args.studio:
                (root / ".check-studio").touch()
            sandbox(launcher, folder, scenario="replica")
            assert all(
                (root / name).read_bytes() == (fixture / name).read_bytes()
                for name in SOURCES
            )
