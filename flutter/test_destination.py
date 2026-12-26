"""Exercise Flutter web against a separately selected private Unix socket."""

import argparse
import re
import runpy
import sys
import tempfile
import time
from contextlib import contextmanager
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

HERE = Path(__file__).resolve().parent
helpers = runpy.run_path(str(HERE / "test_browser.py"))
session, click, type_in = (helpers[name] for name in ("session", "click", "type_in"))
server_process = runpy.run_path(str(HERE.parent / "tests/test_runtime.py"))[
    "server_process"
]


@contextmanager
def operation(browser, cli, command, name):
    with tempfile.TemporaryDirectory(dir="/tmp") as directory:
        root = Path(directory)
        server, client = root / "server", root / "client"
        server.mkdir()
        client.mkdir()
        socket = root / "worker.sock"
        args = [*command, "--on", socket]
        if name == "greeting":
            source = 'def greeting(name):\n    return f"Hello {name}"\n'
            args.append("--remote-only")
        else:
            source = (HERE.parent / "examples/invariants/file.py").read_text()
        marked = (
            'from pathlib import Path\nPath(__file__).with_name("imported").touch()\n'
            + source.replace(
                "    return ",
                '    with Path(__file__).with_name("calls").open("a") as out: print("called", file=out)\n    return ',
            )
        )
        (server / "file.py").write_text(marked)
        if name != "greeting":
            (client / "file.py").write_text(marked)
        out, err = root / "output", root / "error"
        with server_process(
            [*cli, "serve", name, "--socket", socket],
            cwd=server,
            output=out,
            errors=err,
        ) as process:
            deadline = time.monotonic() + 10
            while process.poll() is None and time.monotonic() < deadline:
                if b"\n" in out.read_bytes():
                    break
                time.sleep(0.02)
            assert socket.is_socket(), err.read_text()
            with session(browser, args, client, name, 360) as (page, actions):
                calls = server / "calls"
                expect(page.get_by_role("textbox")).to_be_attached()
                assert not (server / "imported").exists() and not calls.exists()
                yield page, actions, calls, socket
                assert str(root) not in page.locator("body").aria_snapshot()
        assert not (client / "imported").exists() and not (client / "calls").exists()


def exercise(browser, cli, command):
    with operation(browser, cli, command, "greeting") as (page, actions, calls, _):
        type_in(page, "Name", "007")
        click(page, "Greeting")
        expect(
            page.get_by_role("group", name=re.compile(r"Hello 007$"))
        ).to_be_attached()
        assert calls.read_text().splitlines() == ["called"]
        assert actions == ["open", "greeting"]

    with operation(browser, cli, command, "quote_shipping") as (
        page,
        actions,
        calls,
        socket,
    ):
        weight = page.get_by_role("textbox", name="Weight")
        type_in(page, "Weight", "-1")
        click(page, "Quote Shipping")
        expect(page.get_by_text("Check your submission.")).to_be_attached()
        expect(weight).to_be_focused()
        expect(weight).to_have_value("-1")
        assert not calls.exists()
        type_in(page, "Weight", "0")
        click(page, "Quote Shipping")
        expect(page.get_by_role("group", name=re.compile(r"0\.0$"))).to_be_attached()
        type_in(page, "Weight", "10")
        page.get_by_role("checkbox", name="International").dispatch_event("click")
        paused = socket.rename(socket.with_suffix(".away"))
        click(page, "Quote Shipping")
        expect(page.get_by_text("Could not confirm", exact=False)).to_be_attached()
        expect(weight).to_have_value("10")
        assert calls.read_text().splitlines() == ["called"]
        paused.rename(socket)
        click(page, "Quote Shipping")
        expect(page.get_by_role("group", name=re.compile(r"45\.0$"))).to_be_attached()
        assert actions == ["open"] + ["quote_shipping"] * 4
        assert calls.read_text().splitlines() == ["called", "called"]


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--launcher", type=Path)
    launcher = parser.parse_args().launcher
    if launcher:
        cli = [launcher.resolve(), "hug"]
        command = [*cli, "web", "--flutter"]
    else:
        cli = [Path(sys.executable).with_name("hug")]
        command = [sys.executable, "-IB", HERE / "runtime.py", "--web"]
    with sync_playwright() as driver, driver.chromium.launch() as browser:
        exercise(browser, cli, command)
    print(
        "Flutter socket passed at 360 px, including source-free greeting, validation and explicit recovery."
    )
