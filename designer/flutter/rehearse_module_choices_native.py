"""Rehearse project module exclusions and a reviewed picker on private KWin.

Use the host Python environment of rehearse_project_browser.py for its fixture.
"""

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
ROOT = Path("/projects")
LAYOUT = ROOT / "hug.layout.toml"
EXCLUDED = "pkg/nested_extra/rates.py"


def labels(ui):
    return " ".join(" ".join(n.get_name() or "" for n in ui.nodes()).split())


def tap(ui, name, role="button"):
    ui.tap(role, name)
    time.sleep(0.35)


def picker(ui, app, unchanged):
    from native_smoke import wait

    tap(ui, "Run project browser")
    tap(ui, "Desktop")
    wait(lambda: ui.find("button", "Open picker"), "Review project picker")
    assert "Review a module separately" in labels(ui)
    unchanged()
    tap(ui, "Open picker")
    wait(lambda: ui.find("button", "Stop app"), "Managed picker started")
    app.enter("Filter this list", "quote")
    time.sleep(0.3)
    if app.find("button", "Search whole project"):
        tap(app, "Search whole project")
    else:
        # A Flutter tooltip alone can leave the AT-SPI name empty.
        # On the project root the filter suffix is the sole trailing button.
        nodes = list(app.nodes())
        field = nodes.index(app.find("text", "Filter this list"))
        search = nodes[field + 1]
        assert search.get_role_name() == "button" and not search.get_name()
        assert search.get_action_name(0) == "Tap" and search.do_action(0)
        print("Search used the unnamed filter suffix button on Linux.")
    match = "pkg.nested.rates.quote"
    wait(lambda: app.find("button", match), "Included module search result")
    assert "nested_extra" not in labels(app)
    tap(app, match)
    for confirm in (False, True):
        tap(app, "Review pkg/nested/rates.py")
        wait(lambda: app.find("button", "Trust and open"), "Review imports")
        review = labels(app)
        assert "pkg/__init__.py" in review and "pkg/nested/__init__.py" in review
        assert "nested_extra" not in review
        unchanged()
        tap(app, "Trust and open" if confirm else "Cancel")

    wait(lambda: app.find("text", "Weight"), "Approved module")
    assert app.find("text", "Distance")
    assert "Calculate postage for nested." in labels(app)
    tap(ui, "Stop app")
    wait(lambda: ui.find("button", "Desktop"), "Picker stopped")
    tap(ui, "Close")


def desktop(launcher):
    assert socket.if_nameindex() == [(1, "lo")]
    assert not Path("/run/user").exists()
    assert (
        not {"DISPLAY", "WAYLAND_DISPLAY", "DBUS_SESSION_BUS_ADDRESS"}
        & os.environ.keys()
    )
    from native_smoke import close_window, controls, isolate, running, wait
    from rehearse_page_run_native import accessibility

    with tempfile.TemporaryDirectory() as tmp, ExitStack() as stack:
        isolate(Path(tmp), stack)
        accessibility(stack)
        original = LAYOUT.read_bytes()
        expected = tomllib.loads(original.decode())
        expected["project"]["excluded_modules"] = [EXCLUDED]
        os.chdir(ROOT)
        with running(launcher, "hug", "design", ".") as child:
            os.chdir(tmp)
            ui = controls("com.example.hug_studio_flutter")
            app = controls("org.hugapi.hug_flutter")

            def unchanged():
                assert not list(ROOT.rglob("*.imported"))
                assert not list(ROOT.rglob("*.called"))
                assert tomllib.loads(LAYOUT.read_text()) == expected

            try:
                tap(ui, "Edit layout")
                pid = next(ui.nodes()).get_process_id()
                tap(ui, "Modules in this interface", "panel")
                tap(ui, EXCLUDED, "check box")
                tap(ui, "Review layout")
                wait(lambda: ui.find("button", "Save layout"), "Review layout diff")
                diff = labels(ui)
                assert EXCLUDED in diff and "excluded_modules" in diff
                assert "Direct launches remain available" in diff
                assert LAYOUT.read_bytes() == original
                tap(ui, "Save layout")
                wait(lambda: ui.find("button", "Review undo"), "Saved layout")
                unchanged()
                picker(ui, app, unchanged)
                tap(ui, "Review undo")
                wait(lambda: ui.find("button", "Undo layout"), "Review undo diff")
                assert EXCLUDED in labels(ui)
                assert tomllib.loads(LAYOUT.read_text()) == expected
                tap(ui, "Undo layout")
                wait(lambda: LAYOUT.read_bytes() == original, "Byte-exact undo")
            except Exception:
                for host in (ui, app):
                    print(
                        [(n.get_role_name(), n.get_name()) for n in host.nodes()][-45:],
                        flush=True,
                    )
                raise
            time.sleep(0.8)
            close_window(pid)
            assert child.wait(timeout=10) == 0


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
        from rehearse_project_browser import approved_files, fixture, snapshot

        with tempfile.TemporaryDirectory(dir=launcher.parent) as folder:
            root = Path(folder)
            original = fixture(root, deferred=False)
            sandbox(launcher, folder, scenario="module_choices")
            assert snapshot(root) == approved_files(original, 1)
            print(
                "Verified module exclusion, scoped search, cancelled and approved imports, no calls and exact undo."
            )
