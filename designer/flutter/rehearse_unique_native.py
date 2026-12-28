"""Test examples/unique_journal/file.py with an installed private Linux pair.

Use the disposable test launcher with an app-only sibling. Pass the trusted
example as the second argument. Only a temporary copy runs inside KWin.
"""

import argparse
import json
import os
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


def preview(launcher, tmp):
    from native_smoke import close_window, controls, running, wait

    os.chdir(ROOT)
    with running(launcher, "hug", "design", "file.py") as child:
        os.chdir(tmp)
        ui = controls("com.example.hug_studio_flutter")

        def check(name):
            def tree():
                return " ".join(n.get_name() or "" for n in ui.nodes())

            wait(lambda: name in tree(), name)
            assert "unique.sqlite3" not in tree()

        def tap(name):
            ui.tap("button", name)
            time.sleep(0.32)

        def choose(name):
            node = wait(
                lambda: next(
                    (
                        n
                        for n in ui.nodes()
                        if n.get_name() == name and n.get_n_actions()
                    ),
                    None,
                ),
                name,
            )
            ui.tap(node.get_role_name(), name)
            time.sleep(0.32)

        tap("Data model")
        pid = next(ui.nodes()).get_process_id()
        check("Record · Activity")
        check("hug.Unique · Ignore case")
        check("via ActivityName")
        tap("Preview uniqueness")
        check("Uniqueness · Activity.name")
        check("Conflict ·")
        choose("reading")
        check("Compare “Reading” and “reading”")
        check("Conflict ·")
        tap("Review migration impact")
        check("Blocked by a duplicate")
        check('collection.plan_migration(unique="name")')
        check("write lock")
        tap("Back to examples")
        choose("Same household")
        check("Conflict ·")
        choose("Different households")
        check("Separate households ·")
        tap("Review migration impact")
        check("synchronized schema is unsupported")
        tap("Back to examples")
        choose("Local collection")
        choose("Empty text")
        check("Empty text counts")
        tap("Close preview")
        tap("Close")
        close_window(pid)
        assert child.wait(timeout=10) == 0


def rows(app):
    """Read stored names, IDs and revisions independently through the fixture."""
    result = subprocess.run(
        [
            app,
            "python",
            "-IB",
            "-c",
            'import json,runpy; print(json.dumps([vars(row) for row in runpy.run_path("file.py")["recent"]()]))',
        ],
        cwd=ROOT,
        check=True,
        timeout=12,
        stdout=subprocess.PIPE,
        text=True,
    )
    return json.loads(result.stdout)


def exercise(app, tmp):
    from native_smoke import close_window, controls, running, wait

    os.chdir(ROOT)
    with running(app, "hug", "ui", "file.py") as child:
        os.chdir(tmp)
        ui = controls("org.hugapi.hug_flutter")

        def text():
            return " ".join(" ".join(n.get_name() or "" for n in ui.nodes()).split())

        def create(name):
            ui.enter("Name", name)
            time.sleep(0.32)
            ui.tap("button", "Create Activity")
            time.sleep(0.32)

        try:
            wait(lambda: "No entries yet" in text(), "Initially empty")
            pid = next(ui.nodes()).get_process_id()
            create("Reading")
            wait(lambda: "Reading" in text(), "Created spelling")
            original = rows(app)
            assert len(original) == 1 and original[0]["name"] == "Reading"
            create("reading")
            wait(lambda: "already in use" in text(), "Folded duplicate rejected")
            assert ui.value("Name") == "reading"
            assert rows(app) == original
            create("Sketch")
            wait(
                lambda: "Sketch" in text() and "already in use" not in text(),
                "Correction accepted",
            )
        except Exception:
            print(text()[-1800:], flush=True)
            raise
        time.sleep(0.8)
        close_window(pid)
        assert child.wait(timeout=10) == 0
    saved = rows(app)
    assert original[0] in saved and sorted(row["name"] for row in saved) == [
        "Reading",
        "Sketch",
    ]
    assert len({row["entry"] for row in saved}) == 2


def desktop(launcher):
    assert socket.if_nameindex() == [(1, "lo")]
    assert (
        not {"DISPLAY", "WAYLAND_DISPLAY", "DBUS_SESSION_BUS_ADDRESS"}
        & os.environ.keys()
    )
    from native_smoke import isolate

    with tempfile.TemporaryDirectory() as tmp, ExitStack() as stack:
        isolate(Path(tmp), stack)
        source = ROOT / "file.py"
        before = source.read_bytes()
        preview(launcher, tmp)
        assert list(ROOT.iterdir()) == [source] and source.read_bytes() == before
        exercise(launcher.with_name("app-only"), tmp)
        assert source.read_bytes() == before
    print(
        "Native alias preview stayed inert. The folded duplicate kept its input and original row. Correction saved exactly one additional record."
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("launcher", type=Path)
    parser.add_argument("fixture", type=Path, nargs="?")
    args = parser.parse_args()
    launcher = args.launcher.resolve(strict=True)
    if sys.platform != "linux" or not __debug__:
        parser.error("Use Linux with assertions enabled.")
    if HERE == Path("/trial"):
        desktop(launcher)
    else:
        from rehearse_interrupt_native import sandbox

        fixture = (
            args.fixture or HERE.parents[1] / "examples" / "unique_journal" / "file.py"
        )
        with tempfile.TemporaryDirectory(dir=launcher.parent) as folder:
            (Path(folder) / "file.py").write_bytes(fixture.read_bytes())
            sandbox(launcher, folder, scenario="unique")
