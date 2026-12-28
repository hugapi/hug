"""Exercise an installed Hug pair on private Linux displays. See docs/first-minutes.md."""

import argparse
import asyncio
import json
import os
import re
import runpy
import subprocess
import sys
import tempfile
import time
from contextlib import ExitStack
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

SCRIPT = Path(__file__).resolve()
SOURCE = """def greet(name: str, excited: bool = False):
    return f"Hello, {name}" + ("!" if excited else ".")
"""
CASES = [
    ({}, "name is required.", True),
    ({"name": "Timothy", "excited": "yes"}, "excited must be true or false.", True),
    ({"name": "Timothy"}, "Hello, Timothy.", False),
    ({"name": "Timothy", "excited": True}, "Hello, Timothy!", False),
]


def elapsed(stage, start):
    print(f"{stage} {time.monotonic() - start:.3f}s", flush=True)


def check_http():
    start = time.monotonic()
    with subprocess.Popen(
        ["hug", "serve", "greet"], stdout=subprocess.PIPE, text=True
    ) as server:
        try:
            root = next(
                line.strip() for line in server.stdout if line.startswith("http")
            )
            assert re.fullmatch(r"http://127\.0\.0\.1:\d+/", root)
            with urlopen(root + "openapi.json", timeout=5) as schema:
                assert "post" in json.load(schema)["paths"]["/greet"]
            elapsed("serve to OpenAPI", start)
            for args, expected, error in CASES:
                request = Request(
                    root + "greet",
                    data=json.dumps(args).encode(),
                    headers={"Content-Type": "application/json"},
                )
                try:
                    response = urlopen(request, timeout=5)
                except HTTPError as exc:
                    response = exc
                with response:
                    body = json.load(response)
                    print("HTTP", response.status, body)
                    assert response.status == (400 if error else 200)
                    assert (body["errors"][0]["message"] if error else body) == expected
        finally:
            server.terminate()


async def check_mcp():
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    start = time.monotonic()
    server = StdioServerParameters(command="hug", args=["mcp", "greet"])
    async with (
        asyncio.timeout(20),
        stdio_client(server) as streams,
        ClientSession(*streams) as client,
    ):
        await client.initialize()
        tools = (await client.list_tools()).tools
        assert [tool.name for tool in tools] == ["greet"]
        assert tools[0].inputSchema["required"] == ["name"]
        elapsed("mcp to tools/list", start)
        for args, expected, error in CASES:
            result = await client.call_tool("greet", args)
            print("MCP", result.isError, result.content[0].text)
            assert result.isError == error
            assert (
                result.content[0].text if error else result.structuredContent["result"]
            ) == expected


def check_web(output, chrome):
    from playwright.sync_api import expect, sync_playwright

    with (
        sync_playwright() as driver,
        driver.chromium.launch(executable_path=chrome) as browser,
    ):
        page = browser.new_page(viewport={"width": 1100, "height": 760})
        start = time.monotonic()
        with subprocess.Popen(
            ["hug", "web", "--no-open", "greet"], stdout=subprocess.PIPE, text=True
        ) as app:
            try:
                url = app.stdout.readline().strip()
                assert re.fullmatch(r"http://127\.0\.0\.1:\d+/#.+", url)
                page.goto(url)
                field = page.get_by_role("textbox", name="Name")
                expect(field).to_be_attached()
                elapsed("web to Name in open Chromium", start)
                page.keyboard.press("Tab")
                expect(field).to_be_focused()
                page.keyboard.type("Timothy", delay=40)
                expect(field).to_have_value("Timothy")
                page.keyboard.press("Tab")
                page.keyboard.press("Space")
                expect(page.get_by_role("checkbox", name="Excited")).to_be_checked()
                page.keyboard.press("Tab")
                page.keyboard.press("Enter")
                expect(
                    page.locator("flt-semantics").get_by_text(
                        "Hello, Timothy!", exact=True
                    )
                ).to_be_attached()
                expect(field).to_have_value("Timothy")
                print(page.locator("body").aria_snapshot())
                page.screenshot(path=output / "browser.png")
                page.set_viewport_size({"width": 375, "height": 700})
                page.wait_for_timeout(400)
                page.screenshot(path=output / "narrow.png")
            finally:
                app.terminate()


def check_terminal(smoke, capture):
    socket = str(Path.home() / "tmux")

    def tmux(*args):
        return subprocess.check_output(
            ["tmux", "-S", socket, *args], text=True, timeout=5
        )

    def screen():
        return tmux("capture-pane", "-p")

    start = time.monotonic()
    tmux("new-session", "-d", "-x", "92", "-y", "26", "hug tui greet")
    try:
        smoke["wait"](lambda: "Excited" in screen(), "Terminal form")
        elapsed("tmux launch to form", start)
        with smoke["running"](
            "konsole",
            "--separate",
            "--workdir",
            str(Path.cwd()),
            "-e",
            "tmux",
            "-S",
            socket,
            "attach-session",
        ):
            smoke["wait"](lambda: tmux("list-clients").strip(), "Konsole attachment")
            capture("terminal")
            for key, marker in [
                ("Tab", "▸ Name"),
                ("Enter", "Ctrl+U"),
                ("Timothy", "Timothy"),
                ("Enter", "▸ Excited"),
                ("Enter", "▸ Greet"),
                ("Enter", "Hello, Timothy!"),
            ]:
                tmux("send-keys", key)
                smoke["wait"](lambda marker=marker: marker in screen(), marker)
            print(screen().strip())
            capture("terminal-result")
            tmux("send-keys", "q")
            smoke["wait"](
                lambda: (
                    not Path(socket).exists()
                    or subprocess.run(
                        ["tmux", "-S", socket, "has-session"],
                        check=False,
                        capture_output=True,
                    ).returncode
                ),
                "Terminal quit",
            )
    finally:
        subprocess.run(
            ["tmux", "-S", socket, "kill-server"], check=False, capture_output=True
        )


def journey(args, smoke):
    running, wait, controls = (smoke[key] for key in ("running", "wait", "controls"))

    def capture(name):
        time.sleep(1.6 if name in {"modules", "terminal"} else 0.6)
        path = args.output / (name + ".png")
        subprocess.run(
            ["spectacle", "-b", "-n", "-f", "-o", path], timeout=10, check=True
        )
        assert path.read_bytes().startswith(b"\x89PNG")

    def command(*words, expected, error=False):
        start = time.monotonic()
        result = subprocess.run(
            ["hug", *words], check=False, capture_output=True, text=True, timeout=10
        )
        elapsed(" ".join(words), start)
        print(result.stdout, result.stderr, sep="", end="")
        assert (
            result.returncode != 0
        ) == error and expected in result.stdout + result.stderr

    ui = controls("org.hugapi.hug_flutter")
    from gi.repository import Atspi

    def search(label, query):
        # The explorer autofocuses the current search box on navigation.
        wait(lambda: ui.focused(label), f"Focus {label}")
        assert Atspi.EditableText.set_text_contents(ui.find("text", label), query)
        wait(lambda: ui.value(label) == query, f"Search for {query}")

    start = time.monotonic()
    with running("hug", "ui", "stdlib"):
        wait(lambda: ui.find("text", "Search modules"), "Module search")
        elapsed("ui stdlib to search", start)
        capture("modules")
        search("Search modules", "math")
        ui.tap("button", "math\n")
        search("Search symbols", "sqrt")
        ui.tap("button", "sqrt\n")
        ui.enter("x", "81")
        ui.tap("button", "Run")

        wait(
            lambda: any(
                n.get_role_name() == "text"
                and "Result\n9.0" in Atspi.Text.get_text(n, 0, -1)
                for n in ui.nodes()
            ),
            "sqrt result",
        )
        capture("sqrt")
    wait(lambda: not list(ui.nodes()), "Close explorer")

    source = Path("file.py")
    source.write_text(SOURCE)
    command("run", "greet", "Timothy", expected="Hello, Timothy.")
    command("inspect", "greet", expected="excited")
    command("run", "greet", "--help", expected="--excited")
    command("run", "greet", expected="name is required", error=True)
    command("run", "greet", "Timothy", "--exited", expected="--exited", error=True)
    command("run", "greet", "Timothy", "--excited", expected="Hello, Timothy!")
    command("mcp", "greet", "--preview", expected="file.py:greet")
    check_terminal(smoke, capture)
    start = time.monotonic()
    with running("hug", "ui", "greet"):
        wait(lambda: ui.find("text", "Name"), "Name")
        elapsed("ui to Name", start)
        capture("native")
        ui.tap("button", "Greet")
        wait(lambda: ui.find("panel", "Hello, ."), "Explicit empty string")
        capture("empty")
        ui.enter("Name", "Timothy")
        ui.tap("button", "Greet")
        wait(lambda: ui.find("panel", "Hello, Timothy."), "Default greeting")
        ui.tap("check box", "Excited")
        ui.tap("button", "Greet")
        wait(lambda: ui.find("panel", "Hello, Timothy!"), "Excited greeting")
        assert ui.value("Name") == "Timothy"
        capture("native-result")
    wait(lambda: not list(ui.nodes()), "Close form")

    # Keep Playwright and the SDK in their respective Python environments.
    for python, step in [
        (args.browser_python, ["_web", args.output, args.chrome]),
        (args.hug.parent / "python", ["_services"]),
    ]:
        with running(python, "-IB", SCRIPT, *step) as child:
            if child.wait(timeout=45):
                raise RuntimeError(f"{step[0]} failed")

    studio = controls("com.example.hug_studio_flutter")
    start = time.monotonic()
    with running("hug", "design", "greet"):
        wait(lambda: studio.find("text", "Label for name"), "Studio editor")
        elapsed("design to editable label", start)
        capture("studio")
        studio.enter("Label for name", "Your name")
        studio.tap("button", "Review changes")
        wait(lambda: studio.find("button", "Save changes"), "Review")
        capture("review")
        assert not Path("file.hug.toml").exists()
        studio.tap("button", "Save changes")
        wait(Path("file.hug.toml").exists, "Save label")
    wait(lambda: not list(studio.nodes()), "Close Studio")
    assert source.read_text() == SOURCE
    with running("hug", "ui", "greet"):
        ui.enter("Your name", "Timothy")
        ui.tap("button", "Greet")
        wait(lambda: ui.find("panel", "Hello, Timothy."), "Saved label and default")
        capture("reopened")
    source.write_text(
        SOURCE.replace(
            "excited: bool = False", "excited: bool = False, *, prefix: str = 'Hello'"
        ).replace("Hello, ", "{prefix}, ")
    )
    command(
        "run", "greet", "Timothy", "--prefix", "Welcome", expected="Welcome, Timothy."
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("hug", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--browser-python", type=Path, required=True)
    parser.add_argument("--chrome", type=Path, default=Path("/usr/bin/google-chrome"))
    args = parser.parse_args()
    for key in vars(args):
        setattr(args, key, getattr(args, key).absolute())
    if args.hug.name != "hug" or not args.hug.is_file():
        parser.error("pass the installed venv/bin/hug")
    args.output.mkdir()
    smoke = runpy.run_path(str(SCRIPT.parents[1] / "flutter/native_smoke.py"))
    with tempfile.TemporaryDirectory(dir="/tmp") as scratch, ExitStack() as stack:
        smoke["isolate"](scratch, stack, width=1366, height=850)
        os.environ.update(
            PATH=f"{args.hug.parent}:/usr/bin:/bin",
            QT_QPA_PLATFORM="wayland",
            TERM="xterm-256color",
        )
        Path("project").mkdir()
        os.chdir("project")
        journey(args, smoke)


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Run without -O to keep checks enabled")
    if sys.argv[1:2] == ["_web"]:
        check_web(Path(sys.argv[2]), sys.argv[3])
    elif sys.argv[1:] == ["_services"]:
        check_http()
        asyncio.run(check_mcp())
    else:
        main()
