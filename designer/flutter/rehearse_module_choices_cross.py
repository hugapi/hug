"""Review module exclusions in Chromium and activate one match on private KWin."""

import argparse
import os
import re
import socket
import subprocess
import sys
import tempfile
from contextlib import ExitStack
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
CASES = {"project": "", "package": "pkg"}


def studio(launcher, scope):
    from playwright.sync_api import expect, sync_playwright
    from rehearse import button, visit
    from rehearse_module_choices import EXTRA, edit, save, select_package
    from rehearse_visual import click, exchange

    command = [launcher, "hug", "design", "--web", "--no-open", "."]
    with (
        sync_playwright() as driver,
        driver.chromium.launch(
            executable_path="/trial/headless/chrome-headless-shell"
        ) as chrome,
        visit(chrome, Path("/projects") / scope, command) as page,
    ):
        page.set_viewport_size({"width": 1240, "height": 1160})
        if scope == "package":
            select_package(page)
        edit(page)
        page.get_by_role("checkbox", name=EXTRA).dispatch_event("click")
        save(page, {"included_modules": None, "excluded_modules": [EXTRA]})
        click(page, f"Run {scope} browser")
        with exchange(page, "op", "project_browser_review") as review:
            click(page, "Desktop")
        choice = review.value.json()["result"]
        assert choice["kind"] == "flutter_native" and choice["package"] == CASES[scope]
        expect(button(page, "Open picker")).to_be_enabled()
        assert (
            "Review a module separately"
            in page.get_by_role("alertdialog").aria_snapshot()
        )
        with exchange(page, "op", "project_browser_start") as launched:
            click(page, "Open picker")
        assert launched.value.request.post_data_json == {
            "op": "project_browser_start",
            "package": CASES[scope],
            "approval": choice["approval"],
            "trust": True,
        }
        running = launched.value.json()["result"]
        assert running["running"] and not running.get("url")
        expect(button(page, "Stop app")).to_be_enabled()
        print("running", flush=True)
        try:
            assert sys.stdin.readline().strip() == "stop"
        finally:
            with exchange(page, "op", "stop") as event:
                click(page, "Stop app")
            assert event.value.request.post_data_json["id"] == running["id"]
            assert event.value.json()["result"] == {"running": False}
        click(page, "Close")
        with exchange(page, "op", "adaptive_undo"):
            click(page, "Review undo")
        with exchange(page, "op", "adaptive_undo"):
            click(page, "Undo layout")


def inspect(app, scope):
    from native_smoke import wait

    def labels():
        return " ".join(" ".join(n.get_name() or "" for n in app.nodes()).split())

    def tap(name):
        app.tap("button", name)

    root = Path("/projects") / scope
    search = "Search whole project" if scope == "project" else "Search package pkg"
    app.enter("Filter this list", "quote")
    wait(lambda: app.find("button", search), search)
    assert not app.find("button", "Up to parent")
    tap(search)
    match = "pkg.nested.rates.quote"
    wait(lambda: app.find("button", match), "Included match")
    assert "nested_extra" not in labels()
    tap(match)
    for decision in ("Cancel", "Trust and open"):
        tap("Review pkg/nested/rates.py")
        wait(lambda: app.find("button", "Trust and open"), "Review module")
        summary = labels()
        assert "pkg/__init__.py" in summary and "pkg/nested/__init__.py" in summary
        assert "nested_extra" not in summary
        assert not list(root.rglob("*.imported")) and not list(root.rglob("*.called"))
        tap(decision)
        wait(lambda: not app.find("button", "Trust and open"), decision)
    wait(lambda: app.find("text", "Weight"), "Approved module")
    assert app.find("text", "Distance")
    assert "Calculate postage for nested." in labels()


def desktop(launcher):
    assert socket.if_nameindex() == [(1, "lo")]
    assert not Path("/run/user").exists()
    assert (
        not {"DISPLAY", "WAYLAND_DISPLAY", "DBUS_SESSION_BUS_ADDRESS"}
        & os.environ.keys()
    )
    from native_smoke import controls, isolate, wait
    from rehearse_page_run_native import accessibility

    with tempfile.TemporaryDirectory() as tmp, ExitStack() as stack:
        isolate(Path(tmp), stack)
        accessibility(stack)
        app = controls("org.hugapi.hug_flutter")
        for scope in CASES:
            with subprocess.Popen(
                ["/trial/python", "-IB", __file__, "--studio", launcher, scope],
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                text=True,
            ) as driver:
                assert driver.stdout.readline().strip() == "running"
                try:
                    inspect(app, scope)
                except Exception:
                    print(
                        [(n.get_role_name(), n.get_name()) for n in app.nodes()][-30:],
                        flush=True,
                    )
                    raise
                finally:
                    driver.stdin.write("stop\n")
                    driver.stdin.flush()
                    assert driver.wait(timeout=20) == 0
                wait(lambda: not list(app.nodes()), "Closed native picker")
            print(f"Chromium studio to Linux · {scope} picker passed", flush=True)


if __name__ == "__main__":
    if HERE == Path("/trial") and sys.argv[1] == "--studio":
        from playwright.sync_api import Error

        try:
            studio(Path(sys.argv[2]), sys.argv[3])
        except (Error, AssertionError) as exc:
            raise AssertionError(re.sub(r"#[0-9a-f]{64}", "#…", str(exc))) from None
        sys.exit(0)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("launcher", type=Path)
    parser.add_argument("--chromium", type=Path, required=HERE != Path("/trial"))
    args = parser.parse_args()
    launcher = args.launcher.resolve(strict=True)
    if sys.platform != "linux" or not __debug__:
        parser.error("Use Linux with assertions enabled.")
    if HERE == Path("/trial"):
        desktop(launcher)
    else:
        from rehearse_interrupt_native import sandbox
        from rehearse_project_browser import approved_files, fixture, snapshot

        with tempfile.TemporaryDirectory(dir=launcher.parent) as folder:
            expected = {}
            for scope in CASES:
                root = Path(folder) / scope
                root.mkdir()
                expected[root] = approved_files(fixture(root, False), 1)
            sandbox(
                launcher,
                folder,
                scenario="module_choices_cross",
                chromium=args.chromium.resolve(strict=True),
            )
            for root, approved in expected.items():
                assert snapshot(root) == approved
            print("One approved import per module, no submissions, byte-exact undo.")
