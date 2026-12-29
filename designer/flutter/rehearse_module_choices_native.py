"""Rehearse project module exclusions and a reviewed picker on private KWin.

Use the host Python environment of rehearse_project_browser.py. Pass --chromium
with chrome-headless-shell to check both picker surfaces.
"""

import argparse
import os
import re
import socket
import subprocess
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


PRIVATE = r"http://127\.0\.0\.1:([0-9]+)/#[0-9a-f]{64}"


def browser(package):
    from playwright.sync_api import sync_playwright
    from rehearse_project_browser import inspect, snapshot

    url = sys.stdin.read()
    assert re.fullmatch(PRIVATE, url)
    blocked = []
    actions = []
    expected = snapshot(ROOT)

    def local(route):
        if not route.request.url.startswith(url.partition("#")[0]):
            blocked.append(route.request.method)
            route.abort()
            return
        if route.request.method == "POST":
            actions.append(route.request.post_data_json["action"])
        route.continue_()

    with (
        sync_playwright() as driver,
        driver.chromium.launch(
            executable_path="/trial/headless/chrome-headless-shell"
        ) as chrome,
    ):
        page = chrome.new_page(service_workers="block")
        page.route("**/*", local)
        page.goto(url)
        inspect(page, package, ROOT, expected, restricted=not package)
        assert not blocked and actions.count("search") == actions.count("browse") == 1
        assert actions.count("activate") == 1 and "submit" not in actions, actions


def select(ui, label):
    from native_smoke import wait

    def match():
        for node in ui.nodes():
            if " ".join((node.get_name() or "").split()) == label:
                for index in range(node.get_n_actions()):
                    if node.get_action_name(index) == "Tap":
                        return node, index

    node, index = wait(match, label)
    assert node.do_action(index)
    time.sleep(0.35)


def native(app, package, unchanged):
    from native_smoke import wait

    app.enter("Filter this list", "quote")
    time.sleep(0.3)
    assert not app.find("button", "Up to parent")
    tap(app, "Search package " + package if package else "Search whole project")
    match = "pkg.nested.rates.quote"
    wait(lambda: app.find("button", match), "Included module search result")
    assert ("pkg.nested_extra.rates.quote" in labels(app)) == (package == "pkg")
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


def picker(ui, app, package, host, unchanged):
    from native_smoke import wait

    tap(ui, "Run package browser" if package else "Run project browser")
    tap(ui, host)
    wait(lambda: ui.find("button", "Open picker"), "Review picker")
    review = labels(ui)
    assert "Review a module separately" in review
    assert ("Package · " + package if package else "Entire project") in review
    unchanged()
    tap(ui, "Open picker")
    wait(lambda: ui.find("button", "Stop app"), "Managed picker started")
    unchanged()
    if host == "Browser":
        tap(ui, "Copy private link")
        link = subprocess.check_output(
            ["wl-paste", "--no-newline"], timeout=3, text=True
        )
        found = re.fullmatch(PRIVATE, link)
        assert found
        port = int(found.group(1))
        subprocess.run(
            ["/trial/python", "-IB", __file__, "--web", package],
            input=link,
            text=True,
            timeout=20,
            check=True,
        )
    else:
        native(app, package, unchanged)
    tap(ui, "Stop app")
    wait(lambda: ui.find("button", "Desktop"), "Picker stopped")
    if host == "Browser":
        with socket.socket() as probe:
            assert probe.connect_ex(("127.0.0.1", port)) != 0
    else:
        wait(lambda: not list(app.nodes()), "Closed desktop picker")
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

            launches = 0

            def unchanged():
                imported = {
                    str(p.relative_to(ROOT)): p.read_text()
                    for p in ROOT.rglob("*.imported")
                }
                assert imported == (
                    {
                        "pkg/__init__.imported": "pkg\n" * launches,
                        "pkg/nested/__init__.imported": "pkg.nested\n" * launches,
                        "pkg/nested/rates.imported": "pkg.nested.rates\n" * launches,
                    }
                    if launches
                    else {}
                ), imported
                assert not list(ROOT.rglob("*.called"))
                assert tomllib.loads(LAYOUT.read_text()) == expected

            def exercise(package):
                nonlocal launches
                hosts = (
                    ("Desktop", "Browser")
                    if Path("/trial/headless").is_dir()
                    else ("Desktop",)
                )
                for host in hosts:
                    picker(ui, app, package, host, unchanged)
                    launches += 1
                    unchanged()
                    print(f"{host} · {package or 'project'} approved once", flush=True)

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
                exercise("")
                tap(ui, "Review undo")
                wait(lambda: ui.find("button", "Undo layout"), "Review undo diff")
                assert EXCLUDED in labels(ui)
                assert tomllib.loads(LAYOUT.read_text()) == expected
                tap(ui, "Undo layout")
                wait(lambda: LAYOUT.read_bytes() == original, "Byte-exact undo")
                expected = tomllib.loads(original.decode())
                # Both packages may now be discovered. Entering the nested
                # scope must still exclude its similarly named sibling.
                select(ui, "Packages and modules (1)")
                select(ui, "pkg")
                exercise("pkg")
                select(ui, "pkg/nested")
                exercise("pkg.nested")
            except Exception:
                for host in (ui, app):
                    print(
                        re.sub(r"#[0-9a-f]{64}", "#…", labels(host))[-1250:],
                        flush=True,
                    )
                raise
            time.sleep(0.8)
            close_window(pid)
            assert child.wait(timeout=10) == 0


if __name__ == "__main__":
    if HERE == Path("/trial") and sys.argv[1] == "--web":
        from playwright.sync_api import Error

        try:
            browser(sys.argv[2])
        except (Error, AssertionError) as exc:
            raise AssertionError(re.sub(r"#[0-9a-f]{64}", "#…", str(exc))) from None
        sys.exit(0)

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("launcher", type=Path)
    parser.add_argument("--chromium", type=Path)
    args = parser.parse_args()
    launcher = args.launcher.resolve(strict=True)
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
            sandbox(
                launcher,
                folder,
                scenario="module_choices",
                chromium=args.chromium.resolve(strict=True) if args.chromium else None,
            )
            assert snapshot(root) == approved_files(original, 6 if args.chromium else 3)
            print(
                "Verified module exclusion, scoped search, cancelled and approved imports, no calls and exact undo."
            )
