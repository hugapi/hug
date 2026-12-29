"""Check native studio Run focus with a concrete public integer page parameter.

Supply a Playwright interpreter and --chromium pointing at chrome-headless-shell.
"""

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
CASES = {
    "heading": ("component 0.0", "heading", "Reading notes"),
    "field": ("component 0.1 · field note", "text", "Note"),
    "action": ("component 0.1 · action", "button", "Annotate"),
    "result": ("component 0.1 · result", "heading", "Submit to see a result."),
    "form": ("component 0.1", "panel", "Annotate"),
}
CHOICES = {
    "field": "Field · note",
    "action": "Submit button",
    "result": "Result",
}


def browser(case):
    from playwright.sync_api import expect, sync_playwright

    _, role, label = CASES[case]
    url = sys.stdin.read()
    assert re.fullmatch(PRIVATE, url)
    actions = []
    blocked = []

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
        expect(page.get_by_text("7", exact=True).first).to_be_attached(timeout=12000)
        if role == "panel":
            active = page.locator(":focus")
            expect(active.get_by_role("button", name=label)).to_have_count(1)
            expect(active.get_by_role("textbox", name="Note")).to_have_count(1)
            expect(active.get_by_role("heading", name="Reading notes")).to_have_count(0)
        else:
            target = page.get_by_role("textbox" if role == "text" else role, name=label)
            expect(target).to_be_focused()
        assert not blocked and actions == ["open"], (blocked, actions)


def studio(launcher, case):
    from playwright.sync_api import expect, sync_playwright
    from rehearse import button, visit
    from rehearse_numeric_page import review
    from rehearse_visual import click, exchange, pick

    root = Path("/projects") / "Studio" / case
    file = root / "app.py"
    before = file.read_bytes()
    with (
        sync_playwright() as driver,
        driver.chromium.launch(
            executable_path="/trial/headless/chrome-headless-shell"
        ) as chrome,
        visit(
            chrome, root, [launcher, "hug", "design", "--web", "--no-open", file.name]
        ) as page,
    ):
        page.set_viewport_size({"width": 1440, "height": 1600})
        location = CASES[case][0]
        focus = "0.0" if case == "heading" else "0.1"
        if case in CHOICES:
            pick(page, "Run focus ·", CHOICES[case])
            focus += "/field/note" if case == "field" else "/" + case
        approval = review(page, "Desktop", trigger="Run from " + location, focus=focus)
        assert set(root.iterdir()) == {file}
        with exchange(page, "op", "run") as event:
            click(page, "Trust and run")
        assert event.value.request.post_data_json["approval"] == approval
        running = event.value.json()["result"]
        assert running["running"] and not running.get("url")
        assert running["route"] == "/books/{book_id}" and "page_param" not in running
        expect(button(page, "Stop app")).to_be_enabled()
        print("running", flush=True)
        assert sys.stdin.readline().strip() == "stop"
        with exchange(page, "op", "stop") as stopped:
            click(page, "Stop app")
        assert stopped.value.request.post_data_json["id"] == running["id"]
        assert stopped.value.json()["result"] == {"running": False}
    assert set(root.iterdir()) == {file, root / "loaded"}
    assert file.read_bytes() == before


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
        ui = controls("com.example.hug_studio_flutter")
        app = controls("org.hugapi.hug_flutter")
        from gi.repository import Atspi

        def tap(label):
            ui.tap("button", label)
            time.sleep(0.30)

        def choose(label):
            tap("Run focus · Whole form")

            def match():
                for node in ui.nodes():
                    if " ".join((node.get_name() or "").split()) == label:
                        for i in range(node.get_n_actions()):
                            if node.get_action_name(i) == "Tap":
                                return node, i
                return None

            node, i = wait(match, label)
            assert node.do_action(i)
            time.sleep(0.30)

        def labels():
            return " ".join(" ".join(n.get_name() or "" for n in ui.nodes()).split())

        def web(case):
            tap("Copy private link")
            url = subprocess.check_output(
                ["wl-paste", "--no-newline"], timeout=3, text=True
            )
            match = re.fullmatch(PRIVATE, url)
            assert match
            subprocess.run(
                ["/trial/python", "-IB", __file__, "--web", case],
                input=url,
                text=True,
                timeout=20,
                check=True,
            )
            return int(match[1])

        def native(role, label):
            wait(lambda: any(n.get_name() == "7" for n in app.nodes()), "Book ID")

            def contents(node):
                yield (node.get_role_name(), node.get_name() or "")
                for i in range(node.get_child_count()):
                    yield from contents(node.get_child_at_index(i))

            def focused():
                if role == "panel":
                    for node in app.nodes():
                        if (
                            node.get_role_name() == "panel"
                            and node.get_state_set().contains(Atspi.StateType.FOCUSED)
                        ):
                            names = set(contents(node))
                            if (
                                ("button", label) in names
                                and any(
                                    r == "text" and "Note" in text for r, text in names
                                )
                                and ("heading", "Reading notes") not in names
                            ):
                                return True
                    return False
                node = app.find(role, label)
                return node and node.get_state_set().contains(Atspi.StateType.FOCUSED)

            wait(focused, label)

        def exercise(host, case):
            module = Path("/projects") / host / case / "app.py"
            source = module.read_bytes()
            location, role, label = CASES[case]
            os.chdir(module.parent)
            with running(launcher, "hug", "design", "app.py") as child:
                os.chdir(tmp)
                wait(lambda: ui.find("button", "Run from component 0.0"), "Heading")
                assert not ui.find("button", "Run from component 0.2")
                if case in CHOICES:
                    choose(CHOICES[case])
                tap("Run from " + location)
                field = "Public book_id"
                wait(lambda: ui.find("text", field), field)
                assert not ui.value(field)
                ui.enter(field, "07")
                wait(
                    lambda: "without signs or leading zeros" in labels(), "ID feedback"
                )
                assert not ui.find("button", "Trust and run")
                ui.enter(field, "7")
                tap(host)
                wait(lambda: ui.find("button", "Trust and run"), "Numeric review")
                text = labels()
                for value in (
                    "/books/{book_id} · book_id = 7",
                    "Page /books/7",
                    "app.py / details",
                    "heading"
                    if case == "heading"
                    else "form · annotate · key review"
                    + (" · " + location.split(" · ")[1] if case in CHOICES else ""),
                    f"Opens the saved app at {location}. No action is submitted.",
                ):
                    assert value in text, value
                assert set(module.parent.iterdir()) == {module}
                tap("Trust and run")
                wait(lambda: ui.find("button", "Stop app"), "Running")
                assert "/books/7" not in labels()
                port = None
                if host == "Desktop":
                    native(role, label)
                else:
                    port = web(case)
                tap("Stop app")
                wait(lambda: "App stopped." in labels(), "Stopped")
                if port is None:
                    wait(lambda: not list(app.nodes()), "Closed native app")
                else:
                    with socket.socket() as probe:
                        assert probe.connect_ex(("127.0.0.1", port)) != 0
                tap("Close")
                close_window(next(ui.nodes()).get_process_id())
                assert child.wait(timeout=10) == 0
            assert module.read_bytes() == source
            assert set(module.parent.iterdir()) == {
                module,
                module.with_name("loaded"),
            }
            print(f"{host} /books/7 {location} focused, no submit, stopped", flush=True)

        for host in ("Desktop", "Browser"):
            for case in CASES:
                exercise(host, case)

        for name, (location, role, label) in CASES.items():
            with subprocess.Popen(
                ["/trial/python", "-IB", __file__, "--studio", launcher, name],
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                text=True,
            ) as driver:
                try:
                    assert driver.stdout.readline().strip() == "running"
                    native(role, label)
                    driver.stdin.write("stop\n")
                    driver.stdin.flush()
                    assert driver.wait(timeout=12) == 0
                    wait(lambda: not list(app.nodes()), "Closed native app")
                    print(
                        f"Chromium studio to desktop /books/7 {location} focused, no submit, stopped",
                        flush=True,
                    )
                finally:
                    if driver.poll() is None:
                        driver.terminate()


if __name__ == "__main__":
    if HERE == Path("/trial") and sys.argv[1] in {"--web", "--studio"}:
        from playwright.sync_api import Error

        try:
            if sys.argv[1] == "--web":
                browser(sys.argv[2])
            else:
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
        from rehearse_numeric_focus import SOURCE

        with tempfile.TemporaryDirectory(dir=launcher.parent) as folder:
            for host in ("Desktop", "Browser", "Studio"):
                for case in CASES:
                    root = Path(folder) / host / case
                    root.mkdir(parents=True)
                    (root / "app.py").write_text(SOURCE)
            sandbox(
                launcher,
                folder,
                scenario="numeric_focus",
                chromium=args.chromium.resolve(strict=True),
            )
