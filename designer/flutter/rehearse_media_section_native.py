"""Extract a section with a mounted image and page link under private Linux KWin."""

import argparse
import ast
import ctypes
import os
import select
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

hug.assets("/media", directory="art")
Path("imported").touch()


@hug.page("/")
def home():
    return hug.column(
        hug.heading("Workshop"),
        hug.column(
            hug.heading("Tool map", level=2),
            hug.image("/media/plan.png", alt="Floor plan"),
            hug.link("View tools", "/details"),
        ),
    )


@hug.page("/details")
def details():
    return hug.column(hug.heading("Tools"))
""".replace(b"\n", b"\r\n")


def verify(saved):
    assert b"\n" not in saved.replace(b"\r\n", b"")
    original = ast.parse(SOURCE)
    extracted = ast.parse(saved)
    (helper,) = [
        n
        for n in extracted.body
        if isinstance(n, ast.FunctionDef) and n.name == "guide"
    ]
    assert len(helper.body) == 1 and isinstance(helper.body[0], ast.Return)
    extracted.body.remove(helper)
    home = next(
        n for n in original.body if isinstance(n, ast.FunctionDef) and n.name == "home"
    )
    children = home.body[0].value.args
    assert ast.dump(helper.body[0].value) == ast.dump(children[1])
    children[1] = ast.parse("guide()", mode="eval").body
    assert ast.dump(extracted) == ast.dump(original)


def desktop(launcher):
    assert socket.if_nameindex() == [(1, "lo")]
    assert (
        not {"DISPLAY", "WAYLAND_DISPLAY", "DBUS_SESSION_BUS_ADDRESS"}
        & os.environ.keys()
    )
    from native_smoke import close_window, controls, isolate, running, wait

    with tempfile.TemporaryDirectory() as tmp, ExitStack() as stack:
        isolate(Path(tmp), stack)
        source = ROOT / "app.py"
        image = ROOT / "art/plan.png"
        assert image.is_file()
        libc = ctypes.CDLL(None, use_errno=True)
        fd = libc.inotify_init1(os.O_CLOEXEC | os.O_NONBLOCK)
        assert fd >= 0
        stack.callback(os.close, fd)
        # IN_OPEN and IN_ACCESS catch even an attempted preview of this valid image.
        assert libc.inotify_add_watch(fd, os.fsencode(image), 0x20 | 0x01) >= 0

        def check(expected):
            assert not select.select([fd], [], [], 0)[0], "Image opened or read"
            assert set(ROOT.iterdir()) == {source, image.parent}
            assert source.read_bytes() == expected

        os.chdir(ROOT)
        with running(launcher, "hug", "design", source.name) as child:
            os.chdir(tmp)
            ui = controls("com.example.hug_studio_flutter")

            def tap(label, role="button"):
                ui.tap(role, label)
                time.sleep(0.35)

            def approve(before):
                wait(lambda: ui.find("check box", "I reviewed"), "Review required")
                if before == SOURCE:
                    review = names()
                    assert (
                        "The page guard does not protect the asset mount /media"
                        in review
                    )
                    assert (
                        "Link to details at /details. The destination has no page access provider."
                        in review
                    )
                check(before)
                assert not ui.find("button", "Save changes").get_n_actions()
                tap("I reviewed", "check box")
                check(before)
                tap("Save changes")
                wait(lambda: source.read_bytes() != before, "Reviewed change saved")
                wait(lambda: not ui.find("button", "Save changes"), "Review closed")
                return source.read_bytes()

            def names():
                return " ".join(
                    " ".join(n.get_name() or "" for n in ui.nodes()).split()
                )

            try:
                tap("Create shared section")
                pid = next(ui.nodes()).get_process_id()
                ui.enter("Section function name", "guide")
                tap("Review Python")
                saved = approve(SOURCE)
                verify(saved)
                wait(
                    lambda: ui.find("button", "Insert shared section"),
                    "Reusable section",
                )
                tap("Compare page sizes")
                panel = names()
                for detail in (
                    "Tool map",
                    "Image · Floor plan · Not loaded",
                    "View tools",
                ):
                    assert panel.count(detail) >= 2, detail
                tap("Close page preview")
                check(saved)
                tap("Undo")
                assert approve(saved) == SOURCE
                check(SOURCE)
            except Exception:
                print(names()[-2400:], flush=True)
                raise
            close_window(pid)
            assert child.wait(timeout=10) == 0
        check(SOURCE)
    print(
        "Shared media extracted, previewed at both sizes, undone byte-for-byte. No imports or image access."
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("launcher", type=Path)
    launcher = parser.parse_args().launcher.resolve(strict=True)
    if sys.platform != "linux" or not __debug__:
        parser.error("Use Linux with assertions enabled.")
    if HERE == Path("/trial"):
        desktop(launcher)
    else:
        from rehearse_image import PNG
        from rehearse_interrupt_native import sandbox

        with tempfile.TemporaryDirectory(dir=launcher.parent) as folder:
            project = Path(folder)
            (project / "app.py").write_bytes(SOURCE)
            (project / "art").mkdir()
            (project / "art/plan.png").write_bytes(PNG)
            sandbox(launcher, folder, scenario="media_section")
