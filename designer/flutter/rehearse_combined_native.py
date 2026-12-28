"""Exercise a two-width design and shared label in a private Linux desktop."""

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


def exercise(ui, root, wait):
    layout = root / "hug.layout.toml"
    settings = root / "activities.hug.toml"
    original = layout.read_bytes()

    def shown(text):
        return any(text in (n.get_name() or "") for n in ui.nodes())

    def tap(label):
        ui.tap("button", label)
        time.sleep(0.35)

    def provenance(owner, caption):
        for index in (1, 2):
            tap(f"Preview {index} style sources")
            wait(lambda: shown("Selected input · activity.title"), "Title selected")
            assert shown(f"Field label · {caption}"), (owner, caption)
            assert shown(f"{owner} · shared"), owner
            if owner != "Automatic":
                assert shown("Inherits Activity · Title from Automatic · shared")
            tap("Close")

    tap("Select Activities result")
    tap("Edit Wide result")
    tap("Table")
    wait(lambda: shown("Table · Wide"), "Wide result")
    tap("Edit Narrow result")
    tap("Cards")
    wait(lambda: shown("Cards · Narrow"), "Narrow result")
    tap("Undo")
    assert shown("Table · Wide") and not shown("Cards · Narrow")
    tap("Redo")
    wait(lambda: shown("Cards · Narrow"), "Narrow redo")
    for index, kind, rule in ((1, "Table", "wide"), (2, "Cards", "narrow")):
        tap(f"Preview {index} style sources")
        wait(lambda kind=kind: shown(f"Result view · {kind}"), "Result mapping")
        assert shown(f"This result · {rule}")
        tap("Close")
    tap("Select Field activity.title")
    provenance("Automatic", "Activity · Title")
    tap("Edit field")
    ui.enter("Field label", "Session title")
    provenance("Draft", "Session title")
    tap("Apply to draft")
    wait(lambda: shown("Session title"), "Draft field")
    provenance("Draft", "Session title")
    tap("Review changes")
    wait(lambda: shown("Review layout and shared fields"), "Grouped review")
    assert shown("Module · activities.py")
    assert shown(settings.name) and shown(layout.name)
    tap("Cancel")
    assert layout.read_bytes() == original and not settings.exists()
    tap("Review changes")
    tap("Save changes")
    wait(lambda: settings.exists() and layout.read_bytes() != original, "Save")
    expected = layout.read_bytes(), settings.read_bytes()
    view = tomllib.loads(layout.read_text())["visual"]["activities.py"]["results"]
    assert view["activities.py:activities"] == {
        "wide": {"kind": "table"},
        "narrow": {"kind": "cards"},
    }, view
    assert tomllib.loads(settings.read_text())["create_activity"]["fields"][
        "activity.title"
    ] == {"label": "Session title"}
    wait(lambda: ui.find("button", "Close canvas"), "Saved canvas")
    tap("Select Field activity.title")
    provenance("Saved", "Session title")
    tap("Undo")
    wait(lambda: shown("Module · activities.py"), "Undo module")
    tap("Undo layout and fields")
    wait(
        lambda: not settings.exists() and layout.read_bytes() == original,
        "Grouped undo",
    )
    wait(lambda: ui.find("button", "Close canvas"), "Original canvas")
    tap("Redo")
    wait(lambda: shown("Module · activities.py"), "Redo module")
    tap("Redo layout and fields")
    wait(lambda: settings.exists() and layout.read_bytes() != original, "Grouped redo")
    assert (layout.read_bytes(), settings.read_bytes()) == expected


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
        (root / "hug.layout.toml").write_bytes(
            b'# Retain this comment\r\n[modules."activities.py"]\r\nhidden = ["activities.py:export_activity"]\r\n'
        )
        os.chdir(root)
        with running(launcher, "hug", "design", ".") as child:
            os.chdir(tmp)
            ui = controls("com.example.hug_studio_flutter")
            wait(lambda: ui.find("button", "Close canvas"), "Open canvas")
            pid = next(ui.nodes()).get_process_id()
            try:
                exercise(ui, root, wait)
            except Exception:
                print(
                    [
                        (n.get_role_name(), (n.get_name() or "")[:75])
                        for n in ui.nodes()
                        if n.get_name()
                    ][-90:],
                    flush=True,
                )
                raise
            time.sleep(0.8)
            close_window(pid)
            assert child.wait(timeout=10) == 0
        assert source.read_bytes() == data and not (root / "imported").exists()
        os.chdir(root)
        with running(
            launcher.with_name("app-only"), "hug", "ui", "activities.py"
        ) as child:
            os.chdir(tmp)
            ui = controls("org.hugapi.hug_flutter")
            wait(lambda: ui.find("text", "Session title"), "Independent field")
            pid = next(ui.nodes()).get_process_id()
            assert (root / "imported").exists()
            ui.enter("Session title", "Folding")
            ui.enter("Activity · Author", "Sam")
            time.sleep(0.8)
            close_window(pid)
            assert child.wait(timeout=10) == 0
    print(
        "Native studio saved two result widths and a shared label. Group undo, redo and independent native inputs passed."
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
            sandbox(launcher, projects, scenario="combined")
