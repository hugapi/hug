"""Isolate each host. Compare projection costs, not terminal emulator latency."""

import asyncio
import io
import json
import resource
import runpy
import statistics
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent


async def measure(backend):
    start = time.perf_counter()
    from hug import tui, ui

    folder = HERE.parents[1] / "examples/composed_calculator"
    sys.path.insert(0, str(folder))
    app = runpy.run_path(str(folder / "app.py"))
    view = tui.View(ui.session(app["classic"]))
    child = None
    shell = None
    if backend in ("ratatui", "raw"):
        view.close()
        client = ui.session(app["classic"])
        root = client.respond({"action": "open"})["root"]
        child = subprocess.Popen(  # noqa: ASYNC220 - dedicated one-client process
            [HERE / "target/release/terminal-probe", backend],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            text=True,
        )
    if backend == "rich":
        from rich.console import Console

        from hug.terminal_interop import rich_frame

        console = Console(file=io.StringIO(), width=80)
    if backend == "textual":
        from textual.app import App

        from hug.terminal_interop import textual_view

        class Shell(App):
            def compose(self):
                yield textual_view(ui.session(app["classic"]))

        shell = Shell()
        context = shell.run_test()
        pilot = await context.__aenter__()
        view.close()
        view = shell.focused.view
    if backend == "prompt":
        from prompt_toolkit.layout import FormattedTextControl

        control = FormattedTextControl(
            lambda: "\n".join(s.text for s in view.frame(80, 24))
        )
    samples = []
    for i in range(61):
        then = time.perf_counter()
        shortcut = "7" if i % 2 == 0 else "c"
        if child:
            print(
                json.dumps({"root": root, "shortcut": shortcut}),
                file=child.stdin,
                flush=True,
            )
            event = json.loads(child.stdout.readline())
            root = client.respond(event)["root"]
            assert root["revision"] == i + 1
            assert root["tree"]["children"][1]["label"].strip() == (
                "7" if shortcut == "7" else "0"
            )
        else:
            view.key(shortcut)
        if backend == "rich":
            console.file.seek(0)
            console.print(rich_frame(view, 80, 24))
        elif backend == "textual":
            shell.focused.refresh()
            await pilot.pause(0)
        elif backend == "prompt":
            control.reset()
            control.create_content(80, 24)
        elif not child:
            view.frame(80, 24)
        if i:
            samples.append(1000 * (time.perf_counter() - then))
        else:
            startup = 1000 * (time.perf_counter() - start)
    if child:
        client.close()
        child.stdin.close()
        assert child.wait() == 0
    if shell:
        await context.__aexit__(None, None, None)
    else:
        view.close()
    print(
        backend,
        round(startup, 2),
        resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
        resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss,
        round(statistics.median(samples), 3),
        round(statistics.quantiles(samples, n=100)[94], 3),
    )


if __name__ == "__main__":
    if len(sys.argv) == 1:
        for name in ("cells", "rich", "textual", "prompt", "raw", "ratatui"):
            subprocess.run([sys.executable, "-I", __file__, name], check=True)
    else:
        asyncio.run(measure(sys.argv[1]))
