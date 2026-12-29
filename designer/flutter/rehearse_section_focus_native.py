"""Run guarded shared forms from native studio in private Linux and Chromium apps.

Use a Playwright interpreter with --chromium pointing at chrome-headless-shell.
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
# Each placement gets a fresh directory and an independent sign-in.
CASES = {
    "desk-form": ("0.1.1", "Loan notes", None, "", "panel", "Save & continue"),
    "returns-result": (
        "0.2.1",
        "Return notes",
        "Result",
        "result",
        "heading",
        "Submit to see a result.",
    ),
    "shelf": ("0.1", "Shelf notes", None, "", "section", "Shelf notes"),
    "desk": ("0.1.1", "Loan notes", "Field · note", "field note", "text", "Note"),
    "returns": (
        "0.2.1",
        "Return notes",
        "Submit button",
        "action",
        "button",
        "Save & continue",
    ),
}


def browser(case):
    from playwright.sync_api import expect, sync_playwright

    _, title, _, _, role, label = CASES[case]
    name = case.partition("-")[0]
    url = sys.stdin.read()
    assert re.fullmatch(PRIVATE, url)
    blocked = []

    def local(route):
        if not route.request.url.startswith(url.partition("#")[0]):
            blocked.append(route.request.method)
            route.abort()
        else:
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
        expect(page.get_by_text(f"Sign in to /{name}", exact=True)).to_be_attached(
            timeout=10000
        )
        snapshot = page.locator("body").aria_snapshot()
        assert title not in snapshot and "Save & continue" not in snapshot
        for code in ("denied", "fictional"):
            entry = page.get_by_role("textbox", name="Authorization")
            entry.click(timeout=5000)
            expect(entry).to_be_focused()
            page.keyboard.type(code, delay=30)
            page.get_by_role("button", name="Sign in", exact=True).click()
            if code == "denied":
                expect(
                    page.get_by_text("Sign-in failed.", exact=False).first
                ).to_be_attached()
                snapshot = page.locator("body").aria_snapshot()
                assert title not in snapshot and "Save & continue" not in snapshot
        expect(page.get_by_role("heading", name=title, exact=True)).to_be_attached()
        if role == "panel":
            panel = page.locator("flt-semantics:focus")
            expect(panel.get_by_role("button", name=label, exact=True)).to_have_count(1)
            expect(
                panel.get_by_role("textbox", name="Note (required)", exact=True)
            ).to_have_count(1)
            expect(panel.get_by_role("heading", name=title, exact=True)).to_have_count(
                0
            )
        elif role == "section":
            panel = page.locator("flt-semantics:focus")
            expect(panel.get_by_role("heading", name=label, exact=True)).to_have_count(
                1
            )
            expect(
                panel.get_by_role("heading", name="Shelf", exact=True)
            ).to_have_count(0)
            expect(panel.get_by_role("button", name="Save & continue")).to_have_count(1)
        else:
            expect(
                page.get_by_role("textbox" if role == "text" else role, name=label)
            ).to_be_focused()
        assert not blocked


def studio(launcher, case):
    from playwright.sync_api import expect, sync_playwright
    from rehearse import button, visit
    from rehearse_section_focus import SOURCE, review
    from rehearse_visual import click, exchange

    name = case.partition("-")[0]
    root = Path("/projects") / "Studio" / case
    file = root / "app.py"
    with (
        sync_playwright() as driver,
        driver.chromium.launch(
            executable_path="/trial/headless/chrome-headless-shell"
        ) as chrome,
        visit(
            chrome, root, [launcher, "hug", "design", "--web", "--no-open", file.name]
        ) as page,
    ):
        page.set_viewport_size({"width": 1500, "height": 1700})
        expect(button(page, "Open page desk · app.py")).to_be_enabled()
        if name != "desk":
            button(page, "Open page desk · app.py").click()
            page.get_by_role("menuitem", name=f"{name} · app.py", exact=True).click()
        review(page, name, CASES[case][3].replace(" ", "/"), host="Desktop")
        assert set(root.iterdir()) == {file}
        with exchange(page, "op", "run") as event:
            click(page, "Trust and run")
        running = event.value.json()["result"]
        assert running["running"] and not running.get("url")
        expect(button(page, "Stop app")).to_be_enabled()
        print("running", flush=True)
        assert sys.stdin.readline().strip() == "stop"
        with exchange(page, "op", "stop") as stopped:
            click(page, "Stop app")
        assert stopped.value.request.post_data_json["id"] == running["id"]
        assert stopped.value.json()["result"] == {"running": False}
    assert set(root.iterdir()) == {file, root / "loaded"}
    assert file.read_text() == SOURCE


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
        ui = controls("com.example.hug_studio_flutter")
        app = controls("org.hugapi.hug_flutter")
        from gi.repository import Atspi

        def tap(label):
            ui.tap("button", label)
            time.sleep(0.32)

        def select(label):
            def find():
                for node in ui.nodes():
                    if " ".join((node.get_name() or "").split()) == label:
                        for i in range(node.get_n_actions()):
                            if node.get_action_name(i) == "Tap":
                                return node, i
                return None

            node, i = wait(find, label)
            assert node.do_action(i)
            time.sleep(0.32)

        def web(name):
            tap("Copy private link")
            link = subprocess.check_output(
                ["wl-paste", "--no-newline"], timeout=3, text=True
            )
            match = re.fullmatch(PRIVATE, link)
            assert match
            subprocess.run(
                ["/trial/python", "-IB", __file__, "--web", name],
                input=link,
                text=True,
                timeout=20,
                check=True,
            )
            return int(match[1])

        def native(name, title, role, label):
            wait(lambda: f"Sign in to /{name}" in labels(app), "Separate sign-in")
            assert title not in labels(app) and "Save & continue" not in labels(app)
            for code in ("denied", "fictional"):
                entry = wait(
                    lambda: next(
                        (
                            n
                            for n in app.nodes()
                            if "Authorization" in (n.get_name() or "")
                            and n.get_state_set().contains(Atspi.StateType.FOCUSED)
                        ),
                        None,
                    ),
                    "Authorization",
                )
                assert Atspi.EditableText.set_text_contents(entry, code)
                time.sleep(0.25)
                app.tap("button", "Sign in")
                if code == "denied":
                    wait(lambda: "Sign-in failed." in labels(app), "Denied")
                    assert title not in labels(app) and "Save & continue" not in labels(
                        app
                    )
            wait(lambda: title in labels(app), title)

            def descendants(node):
                yield " ".join((node.get_name() or "").split())
                for i in range(node.get_child_count()):
                    yield from descendants(node.get_child_at_index(i))

            def focused():
                if role == "panel":
                    for node in app.nodes():
                        if (
                            node.get_role_name() == "panel"
                            and node.get_state_set().contains(Atspi.StateType.FOCUSED)
                        ):
                            names = set(descendants(node))
                            if (
                                label in names
                                and title not in names
                                and any("Note (required)" in n for n in names)
                            ):
                                return True
                    return False
                if role == "section":
                    for node in app.nodes():
                        if node.get_state_set().contains(Atspi.StateType.FOCUSED):
                            names = set(descendants(node))
                            if {
                                title,
                                "Save & continue",
                            } <= names and "Shelf" not in names:
                                return True
                    return False
                target = app.find(role, label)
                return target and target.get_state_set().contains(
                    Atspi.StateType.FOCUSED
                )

            wait(focused, f"Focus {label}")

        def exercise(host, case):
            name = case.partition("-")[0]
            source = Path("/projects") / host / case / "app.py"
            initial = source.read_bytes()
            address, title, choice, part, role, label = CASES[case]
            os.chdir(source.parent)
            with running(launcher, "hug", "design", "app.py") as child:
                os.chdir(tmp)
                tap_page = "Open page desk · app.py"
                wait(lambda: "Open page desk · app.py" in labels(ui), "Desk")
                if name != "desk":
                    select(tap_page)
                    select(f"{name} · app.py")
                location = f"component {address}"
                if choice:
                    tap("Run focus ·")
                    select(choice)
                    location += f" · {part}"
                select("Run from " + location)
                tap(host)
                wait(lambda: ui.find("button", "Trust and run"), "Review")
                text = labels(ui)
                assert (
                    f"Opens the saved app at {location}. No action is submitted."
                    in text
                )
                assert f"Page /{name}" in text and f"app.py / {name}" in text
                assert "Sign-in required. Provider identify in app.py" in text
                if role == "section":
                    assert "form_section · note_form" in text
                elif role == "panel":
                    assert "form · save_note · in section note_form · key note" in text
                else:
                    assert (
                        f"form · save_note · in section note_form · key note · {part}"
                        in text
                    )
                assert "fictional" not in text
                assert set(source.parent.iterdir()) == {source}
                tap("Trust and run")
                wait(lambda: ui.find("button", "Stop app"), "Running")
                port = None
                if host == "Browser":
                    port = web(case)
                else:
                    native(name, title, role, label)
                tap("Stop app")
                wait(lambda: "App stopped." in labels(ui), "Stop")
                if port is None:
                    wait(lambda: not list(app.nodes()), "Closed native app")
                else:
                    with socket.socket() as probe:
                        assert probe.connect_ex(("127.0.0.1", port)) != 0
                tap("Close")
                close_window(next(ui.nodes()).get_process_id())
                assert child.wait(timeout=10) == 0
            assert source.read_bytes() == initial
            assert set(source.parent.iterdir()) == {source, source.with_name("loaded")}
            print(
                f"{host} /{name} {location} focused after denial and sign-in, no submit, stopped",
                flush=True,
            )

        for host in ("Desktop", "Browser"):
            for name in CASES:
                exercise(host, name)

        for case, (address, title, _, part, role, label) in CASES.items():
            name = case.partition("-")[0]
            with subprocess.Popen(
                ["/trial/python", "-IB", __file__, "--studio", launcher, case],
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                text=True,
            ) as driver:
                try:
                    assert driver.stdout.readline().strip() == "running"
                    native(name, title, role, label)
                    driver.stdin.write("stop\n")
                    driver.stdin.flush()
                    assert driver.wait(timeout=12) == 0
                    wait(lambda: not list(app.nodes()), "Closed native app")
                    print(
                        f"Chromium studio to desktop /{name} component {address} · {part or role} focused after denial and sign-in, no submit, stopped",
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
        from rehearse_section_focus import SOURCE

        with tempfile.TemporaryDirectory(dir=launcher.parent) as folder:
            for host in ("Desktop", "Browser", "Studio"):
                for name in CASES:
                    root = Path(folder) / host / name
                    root.mkdir(parents=True)
                    (root / "app.py").write_text(SOURCE)
            sandbox(
                launcher,
                folder,
                scenario="section_focus",
                chromium=args.chromium.resolve(strict=True),
            )
