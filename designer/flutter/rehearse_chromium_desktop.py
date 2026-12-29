"""Exercise installed web studio's Desktop Run using private KWin and AT-SPI.

Run with the Playwright environment's python -IB and pass a paired launcher.
PLAYWRIGHT_BROWSERS_PATH must point to the installed browser cache.
"""

import os
import socket
import subprocess
import sys
import tempfile
import time
from contextlib import ExitStack
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))


def sandbox(launcher):
    mounts = []
    for path, target in [
        (launcher, launcher),
        (launcher.with_name("start-env"), launcher.with_name("start-env")),
        (Path(sys.prefix), "/driver"),
        (Path(os.environ["PLAYWRIGHT_BROWSERS_PATH"]).resolve(), "/browsers"),
        (HERE.parents[1] / "flutter/native_smoke.py", "/trial/native_smoke.py"),
    ]:
        assert path.exists() and not path.is_symlink() and path != Path("/")
        mounts.extend(["--ro-bind", path, target])
    for name in [
        Path(__file__).name,
        "rehearse.py",
        "rehearse_visual.py",
        "rehearse_page_focus.py",
        "rehearse_project_browser.py",
    ]:
        mounts.extend(["--ro-bind", HERE / name, "/trial/" + name])
    # fmt: off
    subprocess.run([
        "bwrap", "--unshare-all", "--new-session", "--die-with-parent", "--clearenv",
        "--ro-bind", "/usr", "/usr", "--symlink", "usr/bin", "/bin", "--symlink", "usr/sbin", "/sbin",
        "--symlink", "usr/lib64", "/lib64", "--symlink", "usr/lib", "/lib", "--ro-bind", "/etc", "/etc",
        "--proc", "/proc", "--dev", "/dev", "--tmpfs", "/tmp", "--tmpfs", "/run", "--tmpfs", "/var",
        "--tmpfs","/projects", *mounts, "--chdir", "/tmp", "--setenv", "PATH", "/usr/bin:/bin", "--setenv", "HOME", "/tmp",
        "--setenv", "LANG", "C.UTF-8", "--", "/usr/bin/python3", "-IB",
        "/trial/"+Path(__file__).name, launcher,
    ],timeout=160,check=True)
    # fmt: on


def observe(ui, request):
    from gi.repository import Atspi
    from native_smoke import wait

    if request.startswith("picker"):
        package = request.partition(":")[2]
        wait(
            lambda: ui.find("heading", "pkg / nested" if package else "Project"),
            "picker root",
        )
        if not package:
            ui.tap("button", "pkg")
            wait(lambda: ui.find("button", "pkg.nested_extra"), "project siblings")
            ui.tap("button", "pkg.nested")
        wait(lambda: ui.find("button", "pkg.nested.rates"), "module")
        assert not ui.find("button", "pkg.nested_extra")
        ui.tap("button", "pkg.nested.rates")
        ui.tap("button", "Review pkg/nested/rates.py")
        wait(lambda: ui.find("button", "Trust and open"), "second review")
        ui.tap("button", "Cancel")
        wait(lambda: not ui.find("button", "Trust and open"), "cancel picker")
        return
    wait(lambda: ui.find("button", "Record"), "no form")
    if request in ("form", "heading"):
        # The root panel also reports focus. Only the requested child
        # should have another focused container wrapping it.
        def focused_ancestors(heading):
            n = ui.find("heading", heading)
            count = 0
            while n and n.get_role_name() != "frame":
                count += int(n.get_state_set().contains(Atspi.StateType.FOCUSED))
                n = n.get_parent()
            return count

        chosen, other = (
            ("Record", "Work orders")
            if request == "form"
            else ("Work orders", "Record")
        )
        wait(lambda: focused_ancestors(chosen) > focused_ancestors(other), request)
        return
    labels = {
        "field/task.code": "Task · Code",
        "action": "Record",
        "result": "Submit to see a result.",
    }
    if request in labels:
        wait(
            lambda: any(
                labels[request] in (n.get_name() or "")
                and n.get_state_set().contains(Atspi.StateType.FOCUSED)
                for n in ui.nodes()
            ),
            request,
        )


def desktop(launcher):
    from native_smoke import controls, isolate, running, wait

    assert socket.if_nameindex() == [(1, "lo")]
    assert not any(
        k in os.environ
        for k in ("DISPLAY", "WAYLAND_DISPLAY", "DBUS_SESSION_BUS_ADDRESS")
    )
    with tempfile.TemporaryDirectory(dir="/tmp") as tmp, ExitStack() as stack:
        isolate(Path(tmp), stack)
        # Reviewed launches forward display selection but no session bus overrides.
        # Publish the private AT-SPI registry via this display alone.
        stack.enter_context(
            running(
                "Xwayland",
                ":97",
                "-geometry",
                "1440x960",
                "-nolisten",
                "tcp",
                "-noreset",
            )
        )
        wait(Path("/tmp/.X11-unix/X97").is_socket, "private Xwayland")
        subprocess.run(
            [
                "xprop",
                "-display",
                ":97",
                "-root",
                "-f",
                "AT_SPI_BUS",
                "8s",
                "-set",
                "AT_SPI_BUS",
                os.environ["AT_SPI_BUS_ADDRESS"],
            ],
            check=True,
        )
        env = dict(
            os.environ,
            DISPLAY=":97",
            GDK_BACKEND="x11",
            PLAYWRIGHT_BROWSERS_PATH="/browsers",
        )
        del env["WAYLAND_DISPLAY"]
        ui = controls("org.hugapi.hug_flutter")
        with subprocess.Popen(
            ["/driver/bin/python", "-IB", __file__, launcher, "driver"],
            env=env,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            text=True,
        ) as child:
            try:
                process = None
                for line in child.stdout:
                    request = line.strip()
                    if request == "stopped":
                        assert process is not None
                        wait(
                            lambda process=process: (
                                not process.exists() and not list(ui.nodes())
                            ),
                            "desktop process and window stopped",
                        )
                        process = None
                    else:
                        assert process is None
                        window = wait(
                            lambda: next(ui.nodes(), None), "native app registered"
                        )
                        process = Path("/proc") / str(window.get_process_id())
                        assert process.exists()
                        observe(ui, request)
                    print("ok", file=child.stdin, flush=True)
            except Exception:
                print(
                    [(n.get_role_name(), n.get_name()) for n in ui.nodes()],
                    file=sys.stderr,
                )
                raise
            finally:
                child.stdin.close()
            assert child.wait() == 0 and process is None


def check(request):
    print(request, flush=True)
    assert input() == "ok"


def stop(page, running, request):
    from playwright.sync_api import expect
    from rehearse import button
    from rehearse_visual import click, exchange

    expect(button(page, "Stop app")).to_be_enabled()
    try:
        assert (
            running["running"]
            and running["kind"] == "flutter_native"
            and not running.get("url")
        ), running
        assert len(page.context.pages) == 1
        check(request)
    finally:
        with exchange(page, "op", "stop") as stopped:
            click(page, "Stop app")
        assert stopped.value.request.post_data_json["id"] == running["id"]
        assert stopped.value.json()["result"] == {"running": False}
    check("stopped")
    print(f"Verified Desktop Run and Stop for {request}", file=sys.stderr)


def drive(launcher):
    from playwright.sync_api import expect, sync_playwright
    from rehearse import button, visit
    from rehearse_page_focus import SOURCE
    from rehearse_project_browser import fixture, snapshot
    from rehearse_visual import click, exchange, pick

    root = Path("/projects")
    module = root / "desk.py"
    module.write_text(SOURCE)
    with sync_playwright() as client, client.chromium.launch() as browser:
        command = [launcher, "hug", "design", "--web", "--no-open"]
        for part in ["field/task.code", "action", "result", "", "heading"]:
            with visit(browser, root, [*command, module.name]) as page:
                page.set_viewport_size({"width": 1550, "height": 1450})
                click(page, "Compare page sizes")
                node = "0.0" if part == "heading" else "0.1.0"
                suffix = part if node == "0.1.0" else ""
                title = suffix.replace("/", " ")
                layer = (
                    "heading · 0.0"
                    if part == "heading"
                    else (title + " · " if title else "") + "form record · 0.1.0"
                )
                pick(page, "Select layer", layer)
                click(page, "Show in page")
                click(
                    page,
                    "Run from component " + node + (" · " + title if title else ""),
                )
                with exchange(page, "op", "runreview") as event:
                    click(page, "Desktop")
                data = event.value.json()["result"]
                assert (
                    data["focus_node"] == node + ("/" + suffix if suffix else "")
                    and data["route"] == "/"
                )
                if suffix:
                    focus = data["page_context"]["focus"]
                    assert focus["key"] == "log" and focus["part"] == part.split("/")[0]
                    assert focus.get("field") == (
                        "task.code" if part == "field/task.code" else None
                    )
                expect(button(page, "Trust and run")).to_be_enabled()
                assert set(root.iterdir()) == {module}
                with exchange(page, "op", "run") as launched:
                    click(page, "Trust and run")
                stop(page, launched.value.json()["result"], part or "form")
            assert module.read_text() == SOURCE and not (root / "called").exists()
            (root / "loaded").unlink()
        module.unlink()
        original = fixture(root, False)
        with visit(browser, root, [*command, "."]) as page:
            page.set_viewport_size({"width": 1240, "height": 1160})
            for package in ["", "pkg.nested"]:
                if package:
                    click(page, "Packages and modules (1)")
                    for scope in ["pkg", "pkg/nested"]:
                        with exchange(page, "op", "adaptive_scope"):
                            click(page, scope)
                        expect(
                            page.get_by_role(
                                "heading", name=scope.split("/")[-1], exact=True
                            )
                        ).to_be_attached()
                click(page, "Run package browser" if package else "Run project browser")
                with exchange(page, "op", "project_browser_review") as review:
                    click(page, "Desktop")
                data = review.value.json()["result"]
                assert data["package"] == package and data["kind"] == "flutter_native"
                with exchange(page, "op", "project_browser_start") as opened:
                    click(page, "Open picker")
                assert opened.value.request.post_data_json == {
                    "op": "project_browser_start",
                    "package": package,
                    "approval": data["approval"],
                    "trust": True,
                }
                stop(page, opened.value.json()["result"], "picker:" + package)
                expect(button(page, "Desktop")).to_be_enabled()
                click(page, "Close")
                assert snapshot(root) == original


if __name__ == "__main__":
    launcher = Path(sys.argv[1]).resolve()
    if HERE != Path("/trial"):
        start = time.monotonic()
        sandbox(launcher)
        print(f"Completed in {time.monotonic() - start:.1f}s.")
    elif sys.argv[2:] == ["driver"]:
        drive(launcher)
    else:
        desktop(launcher)
