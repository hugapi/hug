"""Launch adaptive targets from installed Linux studio in a private KWin session."""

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
ROOT = Path("/projects")
CASES = (
    (None, "module", "module", "Activities"),
    ("Select Annex", "block annex", "group", "Annex"),
    ("Select Main", "block main", "group", "Main"),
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
        ROOT / "activities.py": b"from prices import rate\n" + source.encode(),
        ROOT / "prices.py": b"rate = 2\n",
        ROOT / "hug.layout.toml": (HERE / "linked_style.toml").read_bytes(),
        ROOT / "activities.hug.toml": (
            b'[export_activity]\nresult_label = "Exported title"\n'
            b'result_hint = "In uppercase letters"\n'
        ),
    }


def labels(ui):
    return " ".join(" ".join(n.get_name() or "" for n in ui.nodes()).split())


PRIVATE = r"http://127\.0\.0\.1:([0-9]+)/#[0-9a-f]{64}"


def browser(index):
    from playwright.sync_api import expect, sync_playwright

    _, _, role, label = CASES[index]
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
        expect(
            page.get_by_role("group", name="Activities No entries yet.")
        ).to_be_attached(timeout=10000)
        if role == "module":
            for name in ("Export Activity", "Create Activity", "Refresh"):
                expect(
                    page.get_by_role("button", name=name, exact=True)
                ).to_be_attached()
        elif role == "group":
            active = page.locator(":focus")
            expect(active).to_have_accessible_name(label)
            expect(active.get_by_role("heading")).to_have_count(2)
            expect(active.get_by_role("button")).to_have_count(0)
        elif role == "panel":
            active = page.locator(":focus")
            expect(
                active.get_by_role("button", name=label, exact=True)
            ).to_be_attached()
            for other in {"Export Activity", "Create Activity", "Refresh"} - {label}:
                expect(
                    active.get_by_role("button", name=other, exact=True)
                ).to_have_count(0)
        else:
            target = page.get_by_role(
                "textbox" if role == "text" else role, name=label, exact=True
            )
            expect(target).to_be_focused()
            if role == "heading":
                expect(target.get_by_role("button")).to_have_count(0)
                expect(target.get_by_role("textbox")).to_have_count(0)
        assert "private-example" not in page.locator("body").inner_text()
        assert not blocked and actions == ["open", "read"], (blocked, actions)


def desktop(launcher):
    assert socket.if_nameindex() == [(1, "lo")]
    assert (
        not {"DISPLAY", "WAYLAND_DISPLAY", "DBUS_SESSION_BUS_ADDRESS"}
        & os.environ.keys()
    )
    from native_smoke import close_window, controls, isolate, running, wait
    from rehearse_page_run_native import accessibility, focused_placement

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

        def review(location, count, host):
            tap("Run app" if location == "module" else "Run from " + location)
            tap(host)
            wait(lambda: ui.find("button", "Trust and run"), "Review")
            text = labels(ui)
            if location == "module":
                assert "Opens the saved app at " not in text
            else:
                assert (
                    f"Opens the saved app at {location}. No action is submitted."
                    in text
                )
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

        def web(index):
            tap("Copy private link")
            link = subprocess.check_output(
                ["wl-paste", "--no-newline"], timeout=3, text=True
            )
            match = re.fullmatch(PRIVATE, link)
            assert match
            subprocess.run(
                ["/trial/python", "-IB", __file__, "--web", str(index)],
                input=link,
                text=True,
                timeout=22,
                check=True,
            )
            return int(match[1])

        def focused(role, label):
            if role == "module":
                return all(
                    app.find("button", name)
                    for name in ("Create Activity", "Export Activity", "Refresh")
                )
            return focused_placement(app, role, label)

        hosts = (
            ["Desktop", "Browser"] if Path("/trial/python").is_file() else ["Desktop"]
        )
        os.chdir(ROOT)
        with running(launcher, "hug", "design", "activities.py") as child:
            os.chdir(tmp)
            try:
                count = 0
                tap("Activities\nResult")
                tap("Move up")
                tap("Save before Run")
                wait(lambda: ui.find("button", "Close"), "Unsaved module guidance")
                for action in ("Browser", "Desktop", "Trust and run"):
                    assert not ui.find("button", action)
                tap("Close")
                tap("Undo")
                unchanged(count)
                for host in hosts:
                    for index, (target, location, role, label) in enumerate(CASES):
                        if target:
                            tap(target)
                        if index <= 1:
                            review(location, count, host)
                            tap("Cancel")
                            unchanged(count)
                        if role == "module":
                            review(location, count, host)
                            dependency = ROOT / "prices.py"
                            dependency.write_text("rate = 3\n")
                            tap("Trust and run")
                            wait(
                                lambda: ui.find("button", "Check status"),
                                "Changed dependency blocked launch",
                            )
                            assert not ui.find("button", "Trust and run")
                            assert dependency.read_text() == "rate = 3\n"
                            dependency.write_bytes(initial[dependency])
                            tap("Check status")
                            wait(lambda: ui.find("button", "Browser"), "No running app")
                            tap("Close")
                            unchanged(count)
                            print(
                                host,
                                "refused a changed import before launch.",
                                flush=True,
                            )
                        review(location, count, host)
                        tap("Trust and run")
                        wait(
                            lambda: ui.find("button", "Stop app"), "Managed app started"
                        )
                        port = None
                        if host == "Browser":
                            port = web(index)
                        else:
                            wait(
                                lambda: "No entries yet." in labels(app),
                                "Passive table",
                            )
                            wait(
                                lambda role=role, label=label: focused(role, label),
                                f"Focus {location}",
                            )
                            assert "private-example" not in labels(app)
                        unchanged(count + 1)
                        tap("Stop app")
                        wait(lambda: "App stopped." in labels(ui), "App stopped")
                        if port is None:
                            wait(lambda: not list(app.nodes()), "Native window closed")
                        else:
                            with socket.socket() as probe:
                                assert probe.connect_ex(("127.0.0.1", port)) != 0
                        tap("Close")
                        unchanged(count + 1)
                        count += 1
                        print(
                            host,
                            "opened" if role == "module" else "focused",
                            location,
                            "without submitting.",
                            flush=True,
                        )
            except Exception:
                print(re.sub(r"#[0-9a-f]{64}", "#…", labels(ui))[-1600:], flush=True)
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
        unchanged(len(CASES) * len(hosts))


if __name__ == "__main__":
    if HERE == Path("/trial") and sys.argv[1] == "--web":
        from playwright.sync_api import Error

        try:
            browser(int(sys.argv[2]))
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

        with tempfile.TemporaryDirectory(dir=launcher.parent) as folder:
            sandbox(
                launcher,
                folder,
                scenario="adaptive_run",
                chromium=args.chromium.resolve(strict=True) if args.chromium else None,
            )
            expected = len(CASES) * (2 if args.chromium else 1)
            assert (Path(folder) / "imports").read_bytes() == b"i" * expected
