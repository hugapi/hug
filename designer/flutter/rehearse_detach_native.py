"""Detach the first of two named sections in an installed private Linux studio.

Pass a disposable studio launcher with its own app-only sibling.
"""

import argparse
import ast
import os
import socket
import sys
import tempfile
import time
from contextlib import ExitStack
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
ROOT = Path("/projects")
SOURCE = b"""from pathlib import Path

import hug

Path("imported").touch()


def notice(*, title: str):
    return hug.column(
        hug.heading(title, level=2),
        hug.text("Check in here."),
    )


@hug.page("/")
def workshop():
    return hug.column(
        notice(title="Morning workshop"),
        # This second use stays shared.
        notice(title='Evening workshop'),
    )
""".replace(b"\n", b"\r\n")
FIRST = b'notice(title="Morning workshop")'
EXPECTED = SOURCE.replace(
    FIRST,
    b'hug.column(hug.heading("Morning workshop", level=2), hug.text("Check in here."))',
)


def verify(saved):
    prefix, suffix = SOURCE.split(FIRST)
    assert saved.startswith(prefix) and saved.endswith(suffix)
    assert b"\n" not in saved.replace(b"\r\n", b"")
    assert ast.dump(ast.parse(saved)) == ast.dump(ast.parse(EXPECTED))


def edit(launcher, tmp, source):
    from native_smoke import close_window, controls, running, wait

    os.chdir(ROOT)
    with running(launcher, "hug", "design", source.name) as child:
        os.chdir(tmp)
        ui = controls("com.example.hug_studio_flutter")

        def check(expected):
            assert set(ROOT.iterdir()) == {source}
            assert source.read_bytes() == expected

        def tap(label, role="button"):
            ui.tap(role, label)
            time.sleep(0.35)

        def approve(before):
            wait(lambda: ui.find("check box", "I reviewed"), "Review required")
            check(before)
            assert not ui.find("button", "Save changes").get_n_actions()
            tap("I reviewed", "check box")
            check(before)
            tap("Save changes")
            wait(lambda: source.read_bytes() != before, "Reviewed change saved")
            wait(lambda: not ui.find("button", "Save changes"), "Review closed")
            return source.read_bytes()

        try:
            tap("Detach section")
            pid = next(ui.nodes()).get_process_id()
            panel = " ".join(" ".join(n.get_name() or "" for n in ui.nodes()).split())
            for label in (
                "Only workshop at 0.0 will change.",
                "Independent content",
                "Morning workshop",
                "Shared definition",
                "Still linked",
                "workshop · 0.1",
            ):
                assert label in panel, label
            check(SOURCE)
            tap("Review Python")
            wait(
                lambda: any(
                    "Morning workshop" in (n.get_name() or "") for n in ui.nodes()
                ),
                "First placement review",
            )
            saved = approve(SOURCE)
            verify(saved)
            check(saved)
            tap("Undo")
            assert approve(saved) == SOURCE
            check(SOURCE)
            tap("Redo")
            assert approve(SOURCE) == saved
            check(saved)
        except Exception:
            print(" ".join(n.get_name() or "" for n in ui.nodes())[-2200:], flush=True)
            raise
        time.sleep(0.8)
        close_window(pid)
        assert child.wait(timeout=10) == 0
    check(saved)
    return saved


def run(app, tmp, source, evening):
    from native_smoke import close_window, controls, running, wait

    os.chdir(ROOT)
    with running(app, "hug", "ui", source.name) as child:
        os.chdir(tmp)
        ui = controls("org.hugapi.hug_flutter")

        def text():
            return " ".join(n.get_name() or "" for n in ui.nodes())

        try:
            wait(
                lambda: "Morning workshop" in text() and "Evening workshop" in text(),
                "Both headings",
            )
            shown = text()
            morning, later = shown.split("Evening workshop")
            assert "Check in here." in morning.split("Morning workshop")[1]
            assert evening in later
        except Exception:
            print(text()[-1200:], flush=True)
            raise
        time.sleep(0.8)
        close_window(next(ui.nodes()).get_process_id())
        assert child.wait(timeout=10) == 0
    assert (ROOT / "imported").is_file()


def desktop(launcher):
    assert socket.if_nameindex() == [(1, "lo")]
    assert (
        not {"DISPLAY", "WAYLAND_DISPLAY", "DBUS_SESSION_BUS_ADDRESS"}
        & os.environ.keys()
    )
    from native_smoke import isolate

    with tempfile.TemporaryDirectory() as tmp, ExitStack() as stack:
        isolate(Path(tmp), stack)
        source = ROOT / "app.py"
        source.write_bytes(SOURCE)
        saved = edit(launcher, tmp, source)
        app = launcher.with_name("app-only")
        run(app, tmp, source, "Check in here.")
        assert source.read_bytes() == saved
        # Change only the shared Python definition. The first placement is local.
        edited = saved.replace(b"Check in here.", b"Meet upstairs.", 1)
        source.write_bytes(edited)
        run(app, tmp, source, "Meet upstairs.")
        assert source.read_bytes() == edited
    print(
        "Detached only the morning placement, preserved the helper and second call, checked exact undo and redo without imports, and rendered both sections independently."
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
            sandbox(launcher, folder, scenario="detach")
