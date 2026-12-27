"""Rehearse contextual launches from installed Linux studio inside private KWin.

Use a Playwright interpreter with --chromium pointing at chrome-headless-shell.
The mounted interpreter should be a venv backed by a system Python in /usr.
"""

import argparse
import os
import re
import socket
import subprocess
import sys
import tempfile
import threading
import time
from contextlib import ExitStack
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
SOURCE = b"""from dataclasses import dataclass
from pathlib import Path

import hug

Path("imports").open("a").write("1")


@dataclass
class Task:
    title: str
    code: str


def store(task: Task) -> str:
    Path("submitted").touch()
    return task.code


@hug.page("/desk")
def home():
    writer = hug.form(store, key="entry", button="Store part")
    return hug.column(hug.heading("Fictional stock"), writer)
"""
CASES = {
    "heading": (None, None, "Fictional stock"),
    "form": ("Whole form", None, "Store part"),
    "field task.code": ("Field · task.code", "textbox", "Task · Code"),
    "action": ("Submit button", "button", "Store part"),
    "result": ("Result", "heading", "Submit to see a result."),
}


def browser(target):
    from playwright.sync_api import expect, sync_playwright

    actions = []
    blocked = []
    url = sys.stdin.readline().strip()
    assert re.fullmatch(r"http://127\.0\.0\.1:[0-9]+/#[0-9a-f]{64}", url)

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
        if target not in CASES:
            title = "Project" if target == "project" else "pkg / nested"
            expect(page.get_by_role("heading", name=title, exact=True)).to_be_attached()
            expect(
                page.get_by_text("Browse without importing modules.")
            ).to_be_attached()
            expect(page.get_by_role("button", name="Up to parent")).to_have_count(0)
            assert not blocked and not set(actions).intersection({"activate", "submit"})
            return
        expect(page.get_by_text("Fictional stock", exact=False).first).to_be_attached()
        _, role, label = CASES[target]
        if role:
            expect(page.get_by_role(role, name=label)).to_be_focused()
        else:
            expect(page.locator("flt-semantics:focus")).to_contain_text(label)
        assert not blocked and actions == ["open"], (blocked, actions)


def accessibility(stack):
    # Advertise the isolated registry via the private session bus. Managed
    # apps receive XDG_RUNTIME_DIR, never the parent AT_SPI_BUS_ADDRESS.
    from gi.repository import Gio, GLib

    context = GLib.MainContext.new()
    context.push_thread_default()
    connection = Gio.bus_get_sync(Gio.BusType.SESSION, None)
    spec = Gio.DBusNodeInfo.new_for_xml("""
    <node><interface name="org.a11y.Bus">
    <method name="GetAddress"><arg type="s" direction="out"/></method>
    </interface></node>
    """)

    def get_address(conn, sender, path, interface, method, args, reply):
        reply.return_value(GLib.Variant("(s)", (os.environ["AT_SPI_BUS_ADDRESS"],)))

    registration = connection.register_object(
        "/org/a11y/bus", spec.interfaces[0], get_address, None, None
    )
    stack.callback(connection.unregister_object, registration)
    owner = Gio.bus_own_name_on_connection(
        connection, "org.a11y.Bus", Gio.BusNameOwnerFlags.NONE, None, None
    )
    stack.callback(Gio.bus_unown_name, owner)
    context.pop_thread_default()
    loop = GLib.MainLoop.new(context, False)
    t = threading.Thread(target=loop.run, daemon=True)
    t.start()
    stack.callback(t.join, 3)
    stack.callback(loop.quit)


def desktop(launcher):
    assert socket.if_nameindex() == [(1, "lo")]
    assert not Path("/run/user").exists()
    assert (
        not {"DISPLAY", "WAYLAND_DISPLAY", "DBUS_SESSION_BUS_ADDRESS"}
        & os.environ.keys()
    )
    from native_smoke import close_window, controls, isolate, running, wait

    with tempfile.TemporaryDirectory() as tmp, ExitStack() as stack:
        isolate(Path(tmp), stack)
        accessibility(stack)
        root = Path("/projects")
        module = root / "app.py"
        module.write_bytes(SOURCE)
        trace = root / "imports"
        starts = 0

        def check():
            assert module.read_bytes() == SOURCE
            if starts == 0:
                assert set(root.iterdir()) == {module}
            else:
                assert set(root.iterdir()) == {module, trace}, list(root.iterdir())
                assert trace.read_bytes() == b"1" * starts

        ui = controls("com.example.hug_studio_flutter")
        app = controls("org.hugapi.hug_flutter")
        from gi.repository import Atspi

        def labels(surface):
            return " ".join(
                " ".join(n.get_name() or "" for n in surface.nodes()).split()
            )

        def click(label):
            ui.tap("button", label)
            time.sleep(0.32)

        def select(label):
            def match():
                for n in ui.nodes():
                    if n.get_name() == label:
                        for i in range(n.get_n_actions()):
                            if n.get_action_name(i) == "Tap":
                                return n, i
                return None

            n, index = wait(match, label)
            assert n.do_action(index)
            time.sleep(0.35)

        def web(target):
            click("Copy private link")
            link = subprocess.check_output(
                ["wl-paste", "--no-newline"], timeout=3, text=True
            )
            assert re.fullmatch(r"http://127\.0\.0\.1:[0-9]+/#[0-9a-f]{64}", link)
            port = int(link.split(":")[-1].split("/")[0])
            subprocess.run(
                ["/trial/python", "-IB", __file__, "--web", target],
                input=link,
                text=True,
                timeout=18,
                check=True,
            )
            return port

        def stop(port):
            click("Stop app")
            wait(lambda: "App stopped." in labels(ui), "Stop")
            if port is None:
                wait(lambda: not list(app.nodes()), "Closed native app")
            else:
                with socket.socket() as probe:
                    assert probe.connect_ex(("127.0.0.1", port)) != 0
            click("Close")

        def picker(target, host):
            started = time.monotonic()
            click(f"Run {target} browser")
            click(host)
            wait(lambda: ui.find("button", "Open picker"), "Picker confirmation")
            text = labels(ui)
            scope = "Entire project" if target == "project" else "Package · pkg.nested"
            assert scope in text and "Review a module separately" in text, text
            click("Open picker")
            wait(lambda: ui.find("button", "Stop app"), "Picker started")
            if host == "Desktop":
                wait(
                    lambda: "Browse without importing modules." in labels(app),
                    "Browse",
                )
                title = "Project" if target == "project" else "pkg / nested"
                assert title in labels(app) and "nested_extra" not in labels(app), (
                    labels(app)
                )
                port = None
            else:
                port = web(target)
            stop(port)
            print(
                f"{host} {target}: {time.monotonic() - started:.2f}s through Stop",
                flush=True,
            )

        def launch(target, host):
            nonlocal starts
            started = time.monotonic()
            choice, _, label = CASES[target]
            if choice:
                click("Run focus ·")
                select(choice)
            location = {"heading": "component 0.0", "form": "component 0.1"}.get(
                target, f"component 0.1 · {target}"
            )
            click(f"Run from {location}")
            click(host)
            wait(lambda: ui.find("button", "Trust and run"), "Review")
            text = labels(ui)
            assert (
                f"Opens the saved app at {location}. No action is submitted." in text
            ), text
            if target == "heading":
                assert "heading" in text and "binding writer" not in text
            else:
                suffix = "" if target == "form" else f" · {target}"
                assert f"form · store · binding writer · key entry{suffix}" in text, (
                    text
                )
            assert "Page /desk" in text and "app.py / home" in text, text
            check()
            click("Trust and run")
            wait(lambda: ui.find("button", "Stop app"), "Running")
            starts += 1
            if host == "Desktop":

                def focused():
                    for n in app.nodes():
                        if label not in (n.get_name() or ""):
                            continue
                        # Flutter exposes the whole-form focus as a container.
                        for _ in range({"form": 6, "heading": 3}.get(target, 1)):
                            if n.get_state_set().contains(Atspi.StateType.FOCUSED):
                                return True
                            n = n.get_parent()
                            if not n:
                                break
                    return False

                port = None
                wait(focused, label)
                assert "Fictional stock" in labels(app)
            else:
                port = web(target)
            check()
            stop(port)
            check()
            print(
                f"{host} {target}: {time.monotonic() - started:.2f}s through Stop",
                flush=True,
            )

        os.chdir(root)
        with running(launcher, "hug", "design", module.name) as child:
            os.chdir(tmp)
            try:
                for host in ("Desktop", "Browser"):
                    for target in CASES:
                        launch(target, host)
            except Exception:
                print(
                    labels(ui)[-600:],
                    labels(app)[-300:],
                    list(root.iterdir()),
                    flush=True,
                )
                raise
            close_window(next(ui.nodes()).get_process_id())
            assert child.wait(timeout=10) == 0
            check()

        # A separate project for import-free project and nested package Run.
        project = root / "picker"
        sentinel = (
            'from pathlib import Path\nPath(__file__).with_suffix(".called").touch()\n'
        )
        for package in ("pkg", "pkg/nested", "pkg/nested_extra"):
            folder = project / package
            folder.mkdir(parents=True)
            (folder / "__init__.py").write_text(sentinel)
            if package != "pkg":
                (folder / "rates.py").write_text(
                    sentinel + "def quote(weight:int)->int: return weight*2\n"
                )

        def snapshot():
            return {p: p.read_bytes() for p in root.rglob("*") if p.is_file()}

        before = snapshot()
        os.chdir(project)
        with running(launcher, "hug", "design", ".") as child:
            os.chdir(tmp)
            try:
                for target in ("project", "package"):
                    if target == "package":
                        select("Packages and modules (1)")
                        select("pkg")
                        select("pkg/nested")
                    for host in ("Desktop", "Browser"):
                        picker(target, host)
                        assert snapshot() == before
            except Exception:
                print(labels(ui)[-600:], labels(app)[-300:], flush=True)
                raise
            close_window(next(ui.nodes()).get_process_id())
            assert child.wait(timeout=10) == 0
            assert snapshot() == before


if __name__ == "__main__":
    if HERE == Path("/trial") and sys.argv[1] == "--web":
        from playwright.sync_api import Error

        try:
            browser(sys.argv[2])
        except (Error, AssertionError) as exc:
            # Do not log a private fragment from a navigation failure.
            raise AssertionError(re.sub(r"#[0-9a-f]{64}", "#…", str(exc))) from None
    else:
        parser = argparse.ArgumentParser(description=__doc__)
        parser.add_argument("launcher", type=Path)
        parser.add_argument("--chromium", type=Path, required=HERE != Path("/trial"))
        args = parser.parse_args()
        if sys.platform != "linux" or not __debug__:
            parser.error("Use Linux with Python assertions enabled.")
        launcher = args.launcher.resolve(strict=True)
        if HERE == Path("/trial"):
            desktop(launcher)
        else:
            from rehearse_interrupt_native import sandbox

            with tempfile.TemporaryDirectory(dir=launcher.parent) as folder:
                sandbox(
                    launcher,
                    folder,
                    scenario="page_run",
                    chromium=args.chromium.resolve(strict=True),
                )
