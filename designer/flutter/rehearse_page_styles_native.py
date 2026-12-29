"""Review, reset and reopen authored page appearance in a private KWin session."""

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

SOURCE = b"""from pathlib import Path

import hug

Path("imported").touch()


@hug.page("/")
def home():
    return hug.column(hug.heading("Workshop"), hug.link("Older parts", "/archive"))


@hug.page("/archive")
def archive():
    return hug.column(hug.heading("Archived parts"), hug.text("Check previous stock."))
"""
ORIGINAL = b"""[appearance.project]
version = 1
rules = {shared={scale=110}}

[appearance."app.py:home"]
version = 1
# Keep this note.
rules = {  }

[appearance."app.py:archive"]
version = 1
rules = {shared={scale=150}} # Other page.
""".replace(b"\n", b"\r\n")
OVERRIDE = ORIGINAL.replace(b"{  }", b"{ shared = { scale = 125 } }")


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
        module = root / "app.py"
        module.write_bytes(SOURCE)
        layout = root / "hug.layout.toml"
        layout.write_bytes(ORIGINAL)

        def check(expected):
            assert set(root.iterdir()) == {module, layout}
            assert module.read_bytes() == SOURCE and layout.read_bytes() == expected

        def labels():
            return " ".join(" ".join(n.get_name() or "" for n in ui.nodes()).split())

        def click(label, role="button"):
            ui.tap(role, label)
            time.sleep(0.35)

        def choose(value):
            def match():
                for n in ui.nodes():
                    if value in (n.get_name() or ""):
                        for i in range(n.get_n_actions()):
                            if n.get_action_name(i) == "Tap":
                                return n, i
                return None

            node, index = wait(match, value)
            assert node.do_action(index), value
            time.sleep(0.4)

        def compare(page, scale):
            click("Compare page sizes")
            click("Preview 2 style sources")
            text = labels()
            assert f"Text size · {scale}%" in text, text
            if scale == 110:
                assert (
                    "project · shared" in text and f"app.py:{page} · shared" not in text
                )
            else:
                assert f"app.py:{page} · shared" in text
                assert "Inherits 110% from project · shared" in text
            click("Close")
            click("Close page preview")

        def approve(button, before, after):
            click(button)
            wait(lambda: "Review page styles" in labels(), "Review")
            text = labels()
            assert "hug.layout.toml" in text and "scale = 125" in text, text
            assert "Other page." not in text and "scale=150" not in text, text
            assert not ui.find("button", "Save changes").get_n_actions()
            check(before)
            click("I reviewed the page styles and affected previews.", "check box")
            check(before)
            click("Save changes")
            wait(lambda: layout.read_bytes() == after, "Exact updated page settings")
            wait(lambda ui=ui: ui.find("button", "Page styles"), "Page editor")
            check(after)

        def edit():
            click("Page styles")
            assert "Style app.py:home in hug.layout.toml" in labels()
            for name, automatic, explicit in [
                ("Spacing", "By direction", "18 px"),
                ("Corner radius", "By control", "12 px"),
            ]:
                choose(automatic)
                choose(explicit)
                click("Reset " + name.lower())
                wait(lambda automatic=automatic: automatic in labels(), automatic)
                check(ORIGINAL)
            choose("110%")
            choose("125%")
            compare("home", 125)
            approve("Review styles", ORIGINAL, OVERRIDE)
            click("Page styles")
            click("Reset page styles")
            compare("home", 110)
            approve("Review styles", OVERRIDE, ORIGINAL)
            approve("Undo", ORIGINAL, OVERRIDE)
            approve("Redo", OVERRIDE, ORIGINAL)
            approve("Undo", ORIGINAL, OVERRIDE)

        def reopen():
            compare("home", 125)
            click("Design archive · /archive")
            compare("archive", 150)
            check(OVERRIDE)

        for action in (edit, reopen):
            os.chdir(root)
            with running(launcher, "hug", "design", module.name) as child:
                os.chdir(tmp)
                ui = controls("com.example.hug_studio_flutter")
                try:
                    wait(lambda ui=ui: ui.find("button", "Page styles"), "Page editor")
                    action()
                except Exception:
                    print(labels()[-1800:], layout.read_bytes(), flush=True)
                    raise
                pid = next(ui.nodes()).get_process_id()
                time.sleep(0.85)
                close_window(pid)
                assert child.wait(timeout=10) == 0
            check(OVERRIDE)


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
            sandbox(launcher, folder, scenario="page_styles")
            assert (Path(folder) / "hug.layout.toml").read_bytes() == OVERRIDE
        print(
            "Verified isolated page overrides, reset, exact approved history and sibling styles after reopening without Python imports."
        )
