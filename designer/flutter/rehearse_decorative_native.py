"""Inspect decorative layers and shared interaction styles on a private KWin desktop."""

import argparse
import os
import socket
import sys
import tempfile
import time
import tomllib
from contextlib import ExitStack
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

LAYOUT = b"""[appearance.project]
version = 1
rules = {shared = {interaction = "strong"}}

[visual."activities.py"]
version = 1
blocks = [
  {id = "panel", kind = "group", label = "Workshop", children = [
    {id = "tag", kind = "label", text = "Supply list"},
    {id = "note", kind = "help", text = "Bring tools"},
    {id = "symbol", kind = "icon", icon = "star"},
    {id = "split", kind = "divider", label = "End of notes"},
    {id = "space", kind = "spacer", label = "Before details", min_height = 32},
  ]},
  {id = "other", kind = "reuse", target = "panel", label = "Library"},
]
"""


REPEATED = b"""[appearance.project]
version = 1
rules = {shared = {spacing = 23}}

[visual."activities.py"]
version = 1
blocks = [
  {id="outer", kind="group", label="Shelf", style={shared={spacing=21}}, children=[
    {id="inner", kind="group", label="Shelf", style={shared={spacing=21}}, children=[
      {id="name", kind="heading", text="Labels"}
    ]}
  ]}
]
"""


def exercise(ui, wait):
    def text():
        return " ".join(" ".join(n.get_name() or "" for n in ui.nodes()).split())

    def tap(label, role="button"):
        ui.tap(role, label)
        time.sleep(0.35)

    for name in (
        "Workshop",
        "Supply list",
        "Bring tools",
        "Star icon",
        "End of notes",
        "Before details",
        "Library",
    ):
        assert ui.find("button", "Select " + name), name
    assert ui.find("button", "Star icon") and "Before details spacer" in text()
    assert not ui.find("button", "Preview 2 style sources")
    assert "Styles apply to all platforms unless overridden." in text()
    tap("Phone")
    assert "390 × 844" in text()
    tap("Desktop")
    tap("Compare")
    tap("Single canvas")
    assert not ui.find("button", "Preview 2 style sources")
    tap("Compare")
    tap("Expand Preview 1")
    tap("Preview 1 at actual size")
    tap("Select Star icon")
    assert "activities.py › Workshop › Star icon" in text()
    tap("Fit Preview 1 to width")
    tap("Compare")
    wait(lambda: ui.find("button", "Preview 2 style sources"), "Restored comparison")
    tap("Select Star icon")
    assert "activities.py › Workshop › Star icon" in text()
    tap("Preview 2 style sources")
    assert "Interaction outlines · strong" in text()
    assert "project · shared" in text()
    tap("Close")
    ui.enter("Label (optional)", "Favorite")
    wait(lambda: ui.find("button", "Select Favorite"), "Renamed icon")
    assert ui.focused("Label (optional)")
    tap("Undo")
    wait(lambda: ui.find("button", "Select Star icon"), "Original symbol")
    assert not ui.find("button", "Review changes").get_n_actions()
    tap("symbol · All platforms", "panel")

    # Vertical actions name the direction in which the content moves.
    def reveal(role, name, anchor):
        for _ in range(4):
            if ui.find(role, name):
                return
            panel = ui.find(*anchor)
            while panel:
                actions = [
                    panel.get_action_name(i) for i in range(panel.get_n_actions())
                ]
                if "ScrollUp" in actions:
                    break
                panel = panel.get_parent()
            assert panel and panel.do_action(actions.index("ScrollUp")), name
            time.sleep(0.5)

    reveal("panel", "Try outlines", ("button", "Accent"))
    tap("Try outlines", "panel")
    reveal("button", "Show example error", ("panel", "Try outlines"))
    tap("Show example error")
    assert "Example error" in text()
    assert "Style sample only" in text()
    tap("Clear example error")
    assert not ui.find("button", "Review changes").get_n_actions()


def check_save(saved):
    before = tomllib.loads(LAYOUT.decode())
    panel, copy = before["visual"]["activities.py"]["blocks"]
    assert copy["target"] == panel["id"]
    panel["children"][2]["label"] = "Favorite"
    assert tomllib.loads(saved.decode()) == before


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
        source = root / "activities.py"
        data = (
            b'from pathlib import Path as _Path\n_Path("imported").touch()\n'
            + (HERE / source.name).read_bytes()
        )
        source.write_bytes(data)
        layout = root / "hug.layout.toml"
        layout.write_bytes(LAYOUT)
        os.chdir(root)
        with running(launcher, "hug", "design", ".") as child:
            os.chdir(tmp)
            ui = controls("com.example.hug_studio_flutter")
            wait(lambda: ui.find("button", "Close canvas"), "Open canvas")
            pid = next(ui.nodes()).get_process_id()
            try:
                exercise(ui, wait)
                ui.tap("button", "Redo")
                wait(lambda: ui.find("button", "Select Favorite"), "Restored name")
                ui.tap("button", "Review changes")
                wait(lambda: ui.find("button", "Save changes"), "Review")
                assert layout.read_bytes() == LAYOUT
                ui.tap("button", "Save changes")
                wait(lambda: layout.read_bytes() != LAYOUT, "Saved name")
                check_save(layout.read_bytes())
            except Exception:
                print(
                    [
                        (n.get_role_name(), (n.get_name() or "")[:80])
                        for n in ui.nodes()
                        if n.get_name()
                    ][-140:],
                    flush=True,
                )
                raise
            time.sleep(0.8)
            close_window(pid)
            assert child.wait(timeout=10) == 0
        assert set(root.iterdir()) == {source, layout}
        assert source.read_bytes() == data
        project = Path(tmp) / "app"
        project.mkdir()
        (project / source.name).write_bytes(data)
        (project / layout.name).write_bytes(layout.read_bytes())
        os.chdir(project)
        with running(launcher.with_name("app-only"), "hug", "ui", source.name) as child:
            os.chdir(tmp)
            ui = controls("org.hugapi.hug_flutter")

            def spoken():
                return " ".join(
                    " ".join(n.get_name() or "" for n in ui.nodes()).split()
                )

            try:
                wait(
                    lambda: spoken().count("Favorite") == 2,
                    "Named icon in both placements",
                )
                for name in ("Supply list", "Bring tools"):
                    assert spoken().count(name) == 2
                for name in ("End of notes", "Before details", "Star icon"):
                    assert name not in spoken()
            except Exception:
                print(spoken()[:900], flush=True)
                raise
            close_window(next(ui.nodes()).get_process_id())
            assert child.wait(timeout=10) == 0
        assert (project / "imported").exists()
        layout.write_bytes(REPEATED)
        os.chdir(root)
        with running(launcher, "hug", "design", ".") as child:
            os.chdir(tmp)
            ui = controls("com.example.hug_studio_flutter")
            wait(lambda: ui.find("button", "Select Labels"), "Nested heading")
            pid = next(ui.nodes()).get_process_id()
            ui.tap("button", "Compare")
            time.sleep(0.4)
            ui.tap("button", "Select Labels")
            time.sleep(0.35)
            ui.tap("button", "Preview 2 style sources")
            show = "Show all 3 spacing sources"
            wait(lambda: ui.find("button", show), "All sources for repeated labels")
            ui.tap("button", show)

            def names():
                return " ".join(
                    " ".join(n.get_name() or "" for n in ui.nodes()).split()
                )

            wait(lambda: "23 px from project · shared" in names(), "Project source")
            assert "Shelf (layer inner) · shared" in names(), names()
            assert "Inherits 21 px from Shelf (layer outer) · shared" in names(), (
                names()
            )
            ui.tap("button", "Close")
            time.sleep(0.8)
            close_window(pid)
            assert child.wait(timeout=10) == 0
        assert set(root.iterdir()) == {source, layout}
        assert source.read_bytes() == data and layout.read_bytes() == REPEATED

        linked = (HERE / "linked_style.toml").read_bytes()
        layout.write_bytes(linked)
        os.chdir(root)
        with running(launcher, "hug", "design", ".") as child:
            os.chdir(tmp)
            ui = controls("com.example.hug_studio_flutter")
            ui.tap("button", "Compare")
            time.sleep(0.4)
            ui.tap("button", "Select Annex")
            time.sleep(0.4)
            for index, scale, spacing, target in (
                (1, 125, 24, "shared"),
                (2, 150, 8, "narrow"),
            ):
                ui.tap("button", f"Preview {index} style sources")
                wait(
                    lambda: "Copy Annex (layer annex) · shared" in names(),
                    "Copy accent",
                )
                summary = names()
                for phrase in (
                    f"Text size · {scale}%",
                    f"Spacing · {spacing} px",
                    f"Original Main (layer main) · {target}",
                    "Inherits #225E98 from Original Main (layer main) · shared",
                ):
                    assert phrase in summary, (phrase, summary[-1100:])
                ui.tap("button", "Close")
                time.sleep(0.45)
            ui.tap("panel", "annex · All platforms")
            time.sleep(0.4)
            ui.tap("button", "Reset accent")
            wait(
                lambda: ui.find("button", "Review changes").get_n_actions(),
                "Reset copy accent",
            )
            ui.tap("button", "Undo")
            wait(
                lambda: not ui.find("button", "Review changes").get_n_actions(),
                "Restored copy accent",
            )
            time.sleep(0.4)
            close_window(next(ui.nodes()).get_process_id())
            assert child.wait(timeout=10) == 0
        assert set(root.iterdir()) == {source, layout}
        assert source.read_bytes() == data and layout.read_bytes() == linked
        (project / layout.name).write_bytes(linked)
        os.chdir(project)
        with running(launcher.with_name("app-only"), "hug", "ui", source.name) as child:
            os.chdir(tmp)
            ui = controls("org.hugapi.hug_flutter")
            wait(lambda: spoken().count("Returns") == 2, "Two linked columns")
            headings = [
                n.get_name()
                for n in ui.nodes()
                if n.get_role_name() == "heading"
                and n.get_name() in ("Shelves", "Returns")
            ]
            assert headings == ["Shelves", "Returns"] * 2, headings
            close_window(next(ui.nodes()).get_process_id())
            assert child.wait(timeout=10) == 0
        print("Native linked spacing and scale survived a copy accent, reset and undo.")
    print(
        "Native repeated layer labels, decorative handles, shared outline sample, focused label, undo, reviewed redo and two independent app announcements passed."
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

        with tempfile.TemporaryDirectory(dir=launcher.parent) as projects:
            sandbox(launcher, projects, scenario="decorative")
