"""Check child-specific Run from native studio to private KWin and Chromium apps."""

import argparse
import os
import re
import socket
import subprocess
import sys
import tempfile
import time
from contextlib import ExitStack
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
PRIVATE = r"http://127\.0\.0\.1:([0-9]+)/#[0-9a-f]{64}"
CASES = {"0.1.0": "Gallery desk", "0.1.1": "Refresh", "0.2.0": "Loan desk"}


def browser(path):
    from playwright.sync_api import expect, sync_playwright

    url = sys.stdin.read()
    assert re.fullmatch(PRIVATE, url)
    blocked = []
    actions = []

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
        if path != "0.2.0":
            expect(
                page.get_by_role("group", name="Shelf No entries yet.", exact=True)
            ).to_be_attached(timeout=12000)
        if path == "0.1.1":
            panel = page.locator("flt-semantics:focus")
            expect(
                panel.get_by_role("button", name="Refresh", exact=True)
            ).to_have_count(1)
            expect(panel.get_by_role("heading", name="Gallery desk")).to_have_count(0)
        else:
            expect(
                page.get_by_role("heading", name=CASES[path], exact=True)
            ).to_be_focused()
        assert not blocked and actions == (
            ["open"] if path == "0.2.0" else ["open", "read"]
        ), actions


def check_native(app, path):
    from gi.repository import Atspi
    from native_smoke import wait
    from rehearse_page_run_native import focused_placement

    if path != "0.2.0":
        wait(
            lambda: any("No entries yet." in (n.get_name() or "") for n in app.nodes()),
            "Initial read",
        )
    if path != "0.1.1":
        wait(lambda: focused_placement(app, "heading", CASES[path]), CASES[path])
        return

    def names(node):
        yield node.get_name()
        for i in range(node.get_child_count()):
            yield from names(node.get_child_at_index(i))

    def table():
        for node in app.nodes():
            if node.get_role_name() == "panel" and node.get_state_set().contains(
                Atspi.StateType.FOCUSED
            ):
                descendants = set(names(node))
                if (
                    "Refresh" in descendants
                    and any("No entries yet." in (n or "") for n in descendants)
                    and "Gallery desk" not in descendants
                ):
                    return True
        return False

    wait(table, "Table alone focused")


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
        ui = controls("com.example.hug_studio_flutter")
        app = controls("org.hugapi.hug_flutter")

        def tap(name):
            ui.tap("button", name)
            time.sleep(0.32)

        def labels(host):
            return " ".join(" ".join(n.get_name() or "" for n in host.nodes()).split())

        def run(host, path, file):
            location = f"component {path}"
            tap("Run from " + location)
            tap(host)
            wait(lambda: ui.find("button", "Trust and run"), "Review")
            review = labels(ui)
            assert (
                f"Opens the saved app at {location}. No action is submitted." in review
            )
            assert "app.py / gallery" in review
            target = (
                "table · inventory · in section intro · key shelf"
                if path == "0.1.1"
                else "heading · intro"
            )
            assert target in review, review
            assert set(file.parent.iterdir()) == {file}
            tap("Trust and run")
            wait(lambda: ui.find("button", "Stop app"), "Running app")
            if host == "Browser":
                tap("Copy private link")
                url = subprocess.check_output(
                    ["wl-paste", "--no-newline"], timeout=3, text=True
                )
                assert re.fullmatch(PRIVATE, url)
                subprocess.run(
                    ["/trial/python", "-IB", __file__, "--web", path],
                    input=url,
                    text=True,
                    timeout=20,
                    check=True,
                )
            else:
                check_native(app, path)
            tap("Stop app")
            wait(lambda: "App stopped." in labels(ui), "Stop app")
            if host == "Desktop":
                wait(lambda: not list(app.nodes()), "Closed desktop app")
            tap("Close")

        for host in ("Desktop", "Browser"):
            for path in CASES:
                root = Path("/projects") / host / path
                file = root / "app.py"
                original = file.read_bytes()
                os.chdir(root)
                with running(launcher, "hug", "design", file.name) as child:
                    os.chdir(tmp)
                    try:
                        run(host, path, file)
                    except Exception:
                        print(
                            re.sub(r"#[0-9a-f]{64}", "#…", labels(ui))[-1800:],
                            labels(app)[-650:],
                            flush=True,
                        )
                        raise
                    close_window(next(ui.nodes()).get_process_id())
                    assert child.wait(timeout=10) == 0
                    wait(lambda: not list(ui.nodes()), "Closed studio")
                assert file.read_bytes() == original
                expected = {file, root / "imported"}
                if path != "0.2.0":
                    expected.add(root / "read")
                    assert (root / "read").read_bytes() == b"1"
                assert set(root.iterdir()) == expected
                print(f"{host} · {path} focused, no submission", flush=True)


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
    parser.add_argument("--chromium", type=Path, required=HERE != Path("/trial"))
    args = parser.parse_args()
    launcher = args.launcher.resolve(strict=True)
    if sys.platform != "linux" or not __debug__:
        parser.error("Use Linux with assertions enabled.")
    if HERE == Path("/trial"):
        desktop(launcher)
    else:
        from rehearse_interrupt_native import sandbox
        from rehearse_section_routes_native import DISPLAY, SOURCE, TABLE

        table = SOURCE.replace(b"CONTROL", TABLE).replace(
            b'Path("read").touch()', b'Path("read").open("a").write("1")'
        )
        with tempfile.TemporaryDirectory(dir=launcher.parent) as folder:
            for host in ("Desktop", "Browser"):
                for path in CASES:
                    root = Path(folder) / host / path
                    root.mkdir(parents=True)
                    (root / "app.py").write_bytes(DISPLAY if path == "0.2.0" else table)
            sandbox(
                launcher,
                folder,
                scenario="shared_child",
                chromium=args.chromium.resolve(strict=True),
            )
