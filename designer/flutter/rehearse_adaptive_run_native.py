"""Launch adaptive targets from installed Linux studio in a private KWin session."""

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
ROOT = Path("/projects")
CASES = (
    (
        "Select Field activity.author",
        "field create_activity.activity.author",
        "text",
        "Activity · Author (required)",
    ),
    ("Export Activity\nForm", "tool export_activity", "panel", "Export Activity"),
    ("Export Activity\nForm", "action export_activity", "button", "Export Activity"),
    ("Activities\nResult", "result activities", "panel", "Refresh"),
    (
        "Select Export Activity result",
        "result export_activity",
        "heading",
        "Exported title Submit to see a result.",
    ),
)


def prepare():
    source = (HERE / "activities.py").read_text()
    source = source.replace(
        "from datetime import datetime",
        """from datetime import datetime
from pathlib import Path as _Path

with _Path("imports").open("a") as _log:
    _log.write("i")""",
    )
    for definition in (
        "def create_activity(activity: Activity):",
        "def export_activity(title: str) -> str:",
    ):
        assert source.count(definition) == 1
        source = source.replace(
            definition, definition + '\n    _Path("submitted").touch()'
        )
    return {
        ROOT / "activities.py": source.encode(),
        ROOT / "activities.hug.toml": (
            b'[export_activity]\nresult_label = "Exported title"\n'
            b'result_hint = "In uppercase letters"\n'
        ),
    }


def labels(ui):
    return " ".join(" ".join(n.get_name() or "" for n in ui.nodes()).split())


def desktop(launcher):
    assert socket.if_nameindex() == [(1, "lo")]
    assert (
        not {"DISPLAY", "WAYLAND_DISPLAY", "DBUS_SESSION_BUS_ADDRESS"}
        & os.environ.keys()
    )
    from native_smoke import close_window, controls, isolate, running, wait
    from rehearse_page_run_native import accessibility

    with tempfile.TemporaryDirectory() as tmp, ExitStack() as stack:
        isolate(Path(tmp), stack)
        accessibility(stack)
        initial = prepare()
        for p, data in initial.items():
            p.write_bytes(data)
        ui = controls("com.example.hug_studio_flutter")
        app = controls("org.hugapi.hug_flutter")
        from gi.repository import Atspi

        def unchanged(count):
            expected = dict(initial)
            if count:
                expected[ROOT / "imports"] = b"i" * count
            assert set(ROOT.iterdir()) == set(expected), list(ROOT.iterdir())
            assert all(p.read_bytes() == data for p, data in expected.items())

        def tap(label):
            ui.tap("button", label)
            time.sleep(0.32)

        def review(location, count):
            tap("Run from " + location)
            tap("Desktop")
            wait(lambda: ui.find("button", "Trust and run"), "Review")
            text = labels(ui)
            assert f"Opens the saved app at {location}. No action is submitted." in text
            assert all(
                name in text
                for name in (
                    "activities.py",
                    "export_activity",
                    "activities",
                    "create_activity",
                )
            )
            assert "private-example" not in text
            unchanged(count)

        def buttons(node):
            if node.get_role_name() == "button":
                yield node.get_name()
            for i in range(node.get_child_count()):
                yield from buttons(node.get_child_at_index(i))

        def focused(role, label):
            for node in app.nodes():
                if node.get_role_name() != role or not node.get_state_set().contains(
                    Atspi.StateType.FOCUSED
                ):
                    continue
                if role == "panel":
                    # Whole tools own their controls. Reject broad focus on the app.
                    controls = set(buttons(node))
                    if controls.intersection(
                        {"Export Activity", "Create Activity", "Refresh"}
                    ) == {label}:
                        return True
                elif " ".join((node.get_name() or "").split()) == label:
                    return role != "heading" or not list(buttons(node))
            return False

        os.chdir(ROOT)
        with running(launcher, "hug", "design", "activities.py") as child:
            os.chdir(tmp)
            try:
                for count, (target, location, role, label) in enumerate(CASES):
                    tap(target)
                    if count == 0:
                        review(location, count)
                        tap("Cancel")
                        unchanged(count)
                    review(location, count)
                    tap("Trust and run")
                    wait(lambda: ui.find("button", "Stop app"), "Managed app started")
                    wait(lambda: "No entries yet." in labels(app), "Passive table")
                    wait(
                        lambda role=role, label=label: focused(role, label),
                        f"Focus {location}",
                    )
                    assert "private-example" not in labels(app)
                    unchanged(count + 1)
                    tap("Stop app")
                    wait(lambda: "App stopped." in labels(ui), "App stopped")
                    wait(lambda: not list(app.nodes()), "Native window closed")
                    tap("Close")
                    unchanged(count + 1)
                    print(f"Focused {location}, no submit.", flush=True)
            except Exception:
                print(labels(ui)[-1600:], flush=True)
                print(
                    [
                        (
                            n.get_role_name(),
                            n.get_name(),
                            n.get_state_set().contains(Atspi.StateType.FOCUSED),
                        )
                        for n in app.nodes()
                    ][-60:],
                    flush=True,
                )
                raise
            close_window(next(ui.nodes()).get_process_id())
            assert child.wait(timeout=10) == 0
        unchanged(len(CASES))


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
            sandbox(launcher, folder, scenario="adaptive_run")
