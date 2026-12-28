"""Compare authored page drafts in two isolated native Flutter panes."""

import argparse
import ctypes
import os
import re
import socket
import sys
import tempfile
import time
from contextlib import ExitStack
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

LAYOUT = b"""[appearance.project]
version = 1
rules = {shared = {scale = 110, spacing = 37, accent = "#225e98"}}

[appearance."app.py"]
version = 1
rules = {narrow = {scale = 115}}

[appearance."app.py:home"]
version = 1
rules = {narrow = {scale = 120}}
"""

SOURCE = b"""from dataclasses import dataclass
from pathlib import Path

import hug

Path("imported").touch()
hug.site(navigation=[("Workshop index", "/")], accent="#245c90", spacing="compact")


@dataclass
class Part:
    title: str
    _internal: str = "private-canary"


@dataclass
class Task:
    code: str


def store(task: Task) -> str:
    Path("written").touch()
    return "Stored"


def recent(cursor=None, limit=20) -> hug.Page[Part]:
    Path("read").touch()
    return hug.Page([Part("row-canary")])


@hug.page("/")
def home():
    writer = hug.form(store, key="entry", button="Store part")
    return hug.column(
        hug.heading("Parts desk"),
        writer,
        hug.table(recent, columns=["title"], refresh_on=writer.success),
    )
"""


RETIRE = b"""from dataclasses import dataclass
from pathlib import Path
from typing import Annotated

import hug

Path("imported").touch()


@dataclass
class Project:
    title: str
    archived: bool = False


projects = hug.store.sqlite("projects.sqlite3").collection("projects", Project)
ProjectID = Annotated[int, hug.Reference(projects, label="title", archived="archived")]


def retire(project: ProjectID):
    Path("submitted").touch()


@hug.page("/")
def workshop():
    return hug.form(retire, key="archive", button="Archive project", destructive=True)
"""


def picker_desktop(launcher, root, tmp):
    from native_smoke import controls, running, wait

    os.chdir(root)
    with running(launcher, "hug", "design", "retire.py") as child:
        os.chdir(tmp)
        ui = controls("com.example.hug_studio_flutter")
        ui.tap("button", "Compare page sizes")
        wait(lambda: ui.find("button", "Close page preview"), "Compare pickers")
        time.sleep(0.5)
        names = " ".join(" ".join(n.get_name() or "" for n in ui.nodes()).split())
        for name in ("Choose Project", "Archive project", "Destructive action"):
            assert names.count(name) == 2, names
        assert "ID 10" not in names
        for name in ("Choose Project", "Archive project"):
            buttons = [
                n
                for n in ui.nodes()
                if n.get_role_name() == "button" and n.get_name() == name
            ]
            assert len(buttons) == 2 and not any(n.get_n_actions() for n in buttons), (
                names
            )
        assert child.poll() is None
    assert {file.name: file.read_bytes() for file in root.iterdir()} == {
        "retire.py": RETIRE
    }
    print("Native archive picker and destructive action inert in both panes.")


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
        if (root / "retire.py").exists():
            return picker_desktop(launcher, root, tmp)
        module = root / "app.py"
        module.write_bytes(SOURCE)
        layout = root / "hug.layout.toml"
        layout.write_bytes(LAYOUT)

        def unchanged():
            assert set(root.iterdir()) == {module, layout}
            assert module.read_bytes() == SOURCE and layout.read_bytes() == LAYOUT

        os.chdir(root)
        with running(launcher, "hug", "design", module.name) as child:
            os.chdir(tmp)
            ui = controls("com.example.hug_studio_flutter")

            def labels():
                return " ".join(
                    " ".join(n.get_name() or "" for n in ui.nodes()).split()
                )

            def click(label):
                ui.tap("button", label)
                time.sleep(0.32)

            def option(label):
                node = wait(
                    lambda: next(
                        (
                            n
                            for n in ui.nodes()
                            if label in (n.get_name() or "") and n.get_n_actions()
                        ),
                        None,
                    ),
                    label,
                )
                ui.tap(node.get_role_name(), label)
                time.sleep(0.38)

            def inert():
                unchanged()
                text = labels()
                assert all(
                    token not in text
                    for token in ("_internal", "row-canary", "private-canary")
                ), text
                assert "Simulated · No application code runs." in text
                assert not any(
                    n.get_name() in ("Store part", "Refresh") and n.get_n_actions()
                    for n in ui.nodes()
                )
                assert not ui.find("button", "Review Python") and not ui.find(
                    "button", "Run app"
                )

            def sources(index, axes, narrow, spacing=10):
                click(f"Preview {index} style sources")
                text = labels()
                assert axes in text, text
                assert f"Spacing · {spacing} px" in text, text
                if spacing != 37:
                    assert "Inherits 37 px from project · shared" in text, text
                assert "Accent · #245c90" in text and "hug.site · shared" in text, text
                assert "Inherits #225e98 from project · shared" in text, text
                if narrow:
                    assert (
                        "Text size · 120%" in text and "app.py:home · narrow" in text
                    ), text
                    assert "Inherits 115% from app.py · narrow" in text, text
                    assert "110% from project · shared" not in text, text
                    click("Show all 3 text size sources")
                    text = labels()
                    assert "110% from project · shared" in text, text
                    assert "canary" not in text and "_internal" not in text, text
                    unchanged()
                else:
                    assert "Text size · 110%" in text and "project · shared" in text, (
                        text
                    )
                    assert "Inherits automatic" in text and "120%" not in text, text
                    assert (
                        "115%" not in text
                        and "Show all 3 text size sources" not in text
                    ), text
                click("Close")
                wait(lambda: ui.find("button", "Close page preview"), "Back to preview")

            def select(placement):
                click("Select layer")
                option(placement)
                assert f"Selected · {placement}" in labels()
                inert()

            def review_focus(choice, target, surface):
                click("Run focus ·")
                option(choice)
                location = f"component 0.1 · {target}"
                click(f"Run from {location}")
                click(surface)
                wait(lambda: ui.find("button", "Trust and run"), "Trust review")
                text = labels()
                assert (
                    "Desktop window" if surface == "Desktop" else "Private browser app"
                ) in text, text
                assert (
                    f"Opens the saved app at {location}. No action is submitted."
                    in text
                ), text
                assert (
                    f"form · store · binding writer · key entry · {target}" in text
                ), text
                assert "No identity provider is attached to this page." in text
                assert "canary" not in text
                unchanged()
                click("Cancel")
                wait(lambda: ui.find("button", f"Run from {location}"), "Cancel review")
                unchanged()

            def compare(
                title="Parts desk", navigation="Workshop index", *, configure=False
            ):
                click("Compare page sizes")
                wait(lambda: ui.find("button", "Close page preview"), "Close preview")
                text = labels()
                assert (
                    "Page preview" in text
                    and "iPhone size" in text
                    and "Wide web size" in text
                ), text
                assert text.count(title) == 2 and text.count(navigation) == 2, text
                assert text.count("Task · Code") == 2, text
                assert text.count("Store part") == 2 and text.count("Example 1") == 2, (
                    text
                )
                inert()
                sources(1, "Web · Linux · Light", False)
                sources(2, "Native · iOS · Light", True)
                if configure:
                    assert not ui.find("button", "Show in page").get_n_actions()
                    select("form writer · 0.1")
                    click("iOS")
                    option("Android")
                    sources(2, "Native · Android · Light", True)
                    click("Wide web size")
                    option("Narrow web · 480 × 800")
                    sources(1, "Web · Linux · Light", True)
                    click("Narrow web size")
                    option("Desktop · 1280 × 800")
                    for name in ("Dark appearance", "Enlarged text"):
                        click("Preview 2 display options")
                        option(name)
                    click("Preview 2 display options")
                    from gi.repository import Atspi

                    for label in ("Dark appearance", "Enlarged text"):
                        assert any(
                            label in (n.get_name() or "")
                            and n.get_state_set().contains(Atspi.StateType.CHECKED)
                            for n in ui.nodes()
                        ), label
                    option("Enlarged text")
                    click("Preview 2 sample state")
                    option("Empty")
                    text = labels()
                    assert (
                        "390 × 844 · Empty" in text and "1280 × 800 · Many" in text
                    ), text
                    assert text.count("Example 1") == 1 and "No entries yet." in text, (
                        text
                    )
                    assert "Selected · form writer · 0.1" in text
                    select("table recent · 0.2")
                    sources(2, "Native · Android · Dark", True)
                    sources(1, "Web · Linux · Light", False)
                    inert()
                    click("Show in page")

                    def focused():
                        node = ui.find("heading", "table recent · 0.2")
                        return node and node.get_state_set().contains(
                            Atspi.StateType.FOCUSED
                        )

                    wait(focused, "Selected table has keyboard focus")
                    unchanged()
                else:
                    assert "Show in page" not in text and "Select layer" not in text
                    click("Close page preview")
                wait(lambda: ui.find("button", "Compare page sizes"), "Back in editor")

            try:
                compare(configure=True)
                review_focus("Field · task.code", "field task.code", "Desktop")
                review_focus("Submit button", "action", "Browser")
                review_focus("Result", "result", "Desktop")
                click("Edit text")
                ui.enter("Text", "New desk")
                compare(title="New desk")
                assert ui.value("Text") == "New desk"
                click("Cancel")
                click("Discard")
                click("Appearance and navigation")
                ui.enter("Label for /", "Inventory index")
                compare(navigation="Inventory index")
                for label, spacing in (
                    ("Default", 37),
                    ("Comfortable", 18),
                    ("Default", 37),
                ):
                    click("Spacing")
                    option(label)
                    click("Compare page sizes")
                    wait(
                        lambda: ui.find("button", "Close page preview"), "Close preview"
                    )
                    assert labels().count("Inventory index") == 2, labels()
                    sources(2, "Native · iOS · Light", True, spacing)
                    inert()
                    click("Close page preview")
                    wait(
                        lambda: ui.value("Label for /") == "Inventory index",
                        "Restored navigation label",
                    )
                click("Cancel")
                click("Discard")
                wait(lambda: ui.find("button", "Edit text"), "Page restored")
            except Exception:
                print(
                    [
                        (n.get_role_name(), (n.get_name() or "")[:100])
                        for n in ui.nodes()
                        if n.get_name()
                    ][-55:],
                    flush=True,
                )
                raise
            pid = next(ui.nodes()).get_process_id()
            time.sleep(0.85)
            close_window(pid)
            assert child.wait(timeout=10) == 0

        # Check the painted outlines themselves in a second private window.
        # Only inspect the synthetic app on this nested Xwayland display.
        from PIL import ImageChops, ImageGrab

        display = ":97"
        stack.enter_context(
            running("Xwayland", display, "-geometry", "1440x960", "-nolisten", "tcp")
        )
        wait(Path("/tmp/.X11-unix/X97").is_socket, "Private Xwayland")
        os.environ.update(DISPLAY=display, GDK_BACKEND="x11")
        x = ctypes.CDLL("libX11.so.6")
        x.XOpenDisplay.restype = ctypes.c_void_p
        conn = ctypes.c_void_p(
            wait(lambda: x.XOpenDisplay(display.encode()), "Private display")
        )
        stack.callback(x.XCloseDisplay, conn)

        def outlines():
            # The only long, saturated blue runs in this light theme are the
            # top and bottom strokes of each selected component. Group each
            # antialiased stroke by its left edge and first scanline.
            with ImageGrab.grab(xdisplay=display) as frame:
                blue = ImageChops.subtract(frame.getchannel("B"), frame.getchannel("R"))
                pixels = blue.point(lambda c: 255 if c > 35 else 0).tobytes()
                bands = {}
                for line in re.finditer(b"\xff{240,}", pixels):
                    y, left = divmod(line.start(), frame.width)
                    ys = bands.setdefault(left, [])
                    if not ys or y > ys[-1] + 4:
                        ys.append(y)
                return bands

        os.chdir(root)
        with running(launcher, "hug", "design", module.name) as child:
            os.chdir(tmp)
            ui = controls("com.example.hug_studio_flutter")
            click("Compare page sizes")
            assert not outlines(), outlines()
            heights = []
            for address in ["heading · 0.0", "form writer · 0.1"]:
                select(address)
                bands = outlines()
                assert len(bands) == 2 and all(len(ys) == 2 for ys in bands.values()), (
                    bands
                )
                heights.append(
                    [bottom - top for _, (top, bottom) in sorted(bands.items())]
                )
            assert all(form > heading for heading, form in zip(*heights)), heights
            click("Close page preview")
        unchanged()
        print(
            "Verified keyed form input, action and result Run reviews, layer selection and focus, project, module and page style inheritance, independent device simulations and unsaved title and navigation comparisons without imports or application effects."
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
            (Path(folder) / "retire.py").write_bytes(RETIRE)
            sandbox(launcher, folder, scenario="page_compare")
        with tempfile.TemporaryDirectory(dir=launcher.parent) as folder:
            sandbox(launcher, folder, scenario="page_compare")
            assert (Path(folder) / "app.py").read_bytes() == SOURCE
