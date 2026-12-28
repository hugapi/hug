"""Review shared-child launches in Chromium studio and check focus in private KWin."""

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
from rehearse_shared_child_native import CASES, check_native


def studio(launcher, address):
    from playwright.sync_api import expect, sync_playwright
    from rehearse import button, visit
    from rehearse_visual import click, exchange

    root = Path("/projects") / address
    source = root / "app.py"
    command = [launcher, "hug", "design", "--web", "--no-open", source.name]
    with (
        sync_playwright() as driver,
        driver.chromium.launch(
            executable_path="/trial/headless/chrome-headless-shell"
        ) as chrome,
        visit(chrome, root, command) as page,
    ):
        page.set_viewport_size({"width": 1530, "height": 1800})
        click(page, "Run from component " + address)
        with exchange(page, "op", "runreview") as event:
            click(page, "Desktop")
        review = event.value.json()["result"]
        assert review["kind"] == "flutter_native" and review["focus_node"] == address
        focus = review["page_context"]["focus"]
        assert focus["section"] == "intro"
        if address == "0.1.1":
            assert focus["kind"] == "table"
            assert focus["target"] == "inventory" and focus["key"] == "shelf"
        else:
            assert focus["kind"] == "heading"
        expect(button(page, "Trust and run")).to_be_enabled()
        assert set(root.iterdir()) == {source}
        with exchange(page, "op", "run") as event:
            click(page, "Trust and run")
        request = event.value.request.post_data_json
        assert request["trust"] is True and request["approval"] == review["approval"]
        running = event.value.json()["result"]
        assert running["running"] and not running.get("url")
        expect(button(page, "Stop app")).to_be_enabled()
        print("running", flush=True)
        try:
            assert sys.stdin.readline().strip() == "stop"
        finally:
            with exchange(page, "op", "stop") as stopped:
                click(page, "Stop app")
            assert stopped.value.request.post_data_json["id"] == running["id"]
            assert stopped.value.json()["result"] == {"running": False}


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
        for address in CASES:
            with subprocess.Popen(
                ["/trial/python", "-IB", __file__, "--studio", launcher, address],
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                text=True,
            ) as driver:
                assert driver.stdout.readline().strip() == "running"
                try:
                    check_native(app, address)
                finally:
                    driver.stdin.write("stop\n")
                    driver.stdin.flush()
                    assert driver.wait(timeout=15) == 0
                wait(lambda: not list(app.nodes()), "Closed native app")
            print(
                f"Chromium studio to Linux · {address} focused and stopped", flush=True
            )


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
        from rehearse_section_routes_native import DISPLAY, SOURCE, TABLE

        table = SOURCE.replace(b"CONTROL", TABLE).replace(
            b'Path("read").touch()', b'Path("read").open("a").write("1")'
        )
        with tempfile.TemporaryDirectory(dir=launcher.parent) as folder:
            expected = {}
            for address in CASES:
                root = Path(folder) / address
                root.mkdir()
                source = root / "app.py"
                source.write_bytes(DISPLAY if address == "0.2.0" else table)
                expected[source] = source.read_bytes()
                expected[root / "imported"] = b""
                if address != "0.2.0":
                    expected[root / "read"] = b"1"
            sandbox(
                launcher,
                folder,
                scenario="shared_cross",
                chromium=args.chromium.resolve(strict=True),
            )
            assert {
                p: p.read_bytes() for p in Path(folder).rglob("*") if p.is_file()
            } == expected
            print("One read per table page, none for display only, no writes.")
