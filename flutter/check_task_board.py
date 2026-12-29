"""Operate one durable workflow from isolated web, native and worker processes."""

import argparse
import json
import os
import shutil
import subprocess
import tempfile
from contextlib import ExitStack
from pathlib import Path


def exercise(cli, root):
    from playwright.sync_api import expect, sync_playwright
    from test_browser import click, session, type_in

    def run(*args):
        return subprocess.check_output(args, cwd=root, text=True, timeout=30).strip()

    python = cli.with_name("python")
    jobs = json.loads(run(python, "-I", "jobs.py"))
    with sync_playwright() as driver:
        browser = driver.chromium.launch()
        with session(
            browser, [cli, "web", "--flutter"], root, "board.py:board", width=900
        ) as (page, _):
            type_in(page, "Command", "retry " + jobs["fetch"])
            click(page, "Board")
            expect(
                page.locator("flt-semantics").get_by_text("Retry queued")
            ).to_be_visible()
        with session(
            browser, [cli, "web", "--flutter"], root, "overview.py", width=900
        ) as (page, _):
            semantics = page.locator("flt-semantics")
            expect(semantics.get_by_text("Task status")).to_be_visible()
            expect(semantics.get_by_text("Queued 1")).to_be_visible()
            expect(semantics.get_by_text("Blocked 1")).to_be_visible()
            print("Flutter task widget showed queued and blocked counts")
        browser.close()
    run(cli, "worker", "jobs.py", "--once")
    before = run(cli, "run", "board.py:board", "list")
    if "fetch · done · attempt 2" not in before or "publish · blocked" not in before:
        raise AssertionError(before)
    run("/usr/bin/python", Path(__file__).resolve(), cli, "--desktop", jobs["publish"])
    run(cli, "worker", "jobs.py", "--once")
    logs = run(cli, "run", "board.py:board", "logs " + jobs["publish"])
    result = run(cli, "run", "board.py:board", "result " + jobs["publish"])
    if (
        result != "3"
        or "progress 100%" not in logs
        or "private" in logs
        or logs.count(" running") != 1
    ):
        raise AssertionError((logs, result))
    print(before, logs, "Projected rows " + result, sep="\n")


def desktop(cli, job):
    from native_smoke import controls, isolate, running, wait

    with ExitStack() as stack:
        project = Path.cwd()
        folder = Path(stack.enter_context(tempfile.TemporaryDirectory()))
        isolate(folder, stack)
        os.chdir(project)
        os.environ.update(TMPDIR=str(folder), HUG_PYTHON=str(cli.with_name("python")))
        ui = controls("org.hugapi.hug_flutter")
        with running(cli, "ui", "--flutter", "board.py:board"):
            ui.enter("Command", "resume " + job)
            ui.tap("button", "Board")
            wait(
                lambda: any(
                    "Resume queued" in (n.get_name() or "") for n in ui.nodes()
                ),
                "Resume queued",
            )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cli", type=Path)
    parser.add_argument("--desktop")
    args = parser.parse_args()
    if args.desktop:
        desktop(args.cli.resolve(), args.desktop)
    else:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp) / "project"
            root.mkdir()
            source = (
                Path(__file__).resolve().parents[1]
                / "extensions/tasks/examples/dashboard"
            )
            for name in ("jobs.py", "board.py", "overview.py", "pyproject.toml"):
                shutil.copyfile(source / name, root / name)
            exercise(args.cli.resolve(), root)
