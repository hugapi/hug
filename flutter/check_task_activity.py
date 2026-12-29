"""Exercise live reads from a copied task distribution on isolated displays."""

import argparse
import os
import select
import shutil
import subprocess
import tempfile
from contextlib import ExitStack, contextmanager
from pathlib import Path
from urllib.parse import urlsplit

from native_smoke import controls, isolate, running, wait


@contextmanager
def workflow(cli, source, worker_script):
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        for name in ("board.py", "live.py", "pyproject.toml"):
            shutil.copyfile(source / "examples/dashboard" / name, root / name)
        with subprocess.Popen(
            [cli.with_name("python"), "-I", worker_script],
            cwd=root,
            stdin=subprocess.PIPE,
            text=True,
        ) as worker:
            try:
                wait((root / ".hug-tasks/scope.json").exists, "Missing job scope")
                yield root, worker
            finally:
                if worker.poll() is None:
                    worker.kill()


def exercise(root, worker, observe):
    def advance():
        worker.stdin.write("\n")
        worker.stdin.flush()

    observe("27%")
    advance()
    observe("63%")
    scope = root / ".hug-tasks/scope.json"
    saved = scope.read_bytes()
    scope.unlink()
    observe("partition", visible=False)
    observe("63%", visible=False)
    advance()
    assert worker.wait(timeout=10) == 0
    scope.write_bytes(saved)
    observe("100%")
    observe("done")


def desktop(cli, source, worker_script):
    with ExitStack() as stack:
        folder = Path(stack.enter_context(tempfile.TemporaryDirectory()))
        isolate(folder, stack)
        os.environ.update(TMPDIR=str(folder), HUG_PYTHON=str(cli.with_name("python")))
        ui = controls("org.hugapi.hug_flutter")

        def observe(text, visible=True):
            def check():
                labels = [n.get_name() or "" for n in ui.nodes()]
                assert not any(
                    "private" in label or "Processing a partition" in label
                    for label in labels
                )
                return any("Workflow activity" in label for label in labels) and (
                    any(text in label for label in labels) == visible
                )

            wait(check, text)

        with workflow(cli, source, worker_script) as (root, worker):
            os.chdir(root)
            with running(cli, "ui", "--flutter", "live.py"):
                exercise(root, worker, observe)
        print("Native activity and revocation passed")


@contextmanager
def html(chrome, cli, root):
    with subprocess.Popen(
        [cli, "web", "--html", "--no-open", "live.py"],
        cwd=root,
        stdout=subprocess.PIPE,
        text=True,
    ) as server:
        try:
            if not select.select([server.stdout], [], [], 10)[0]:
                raise TimeoutError("HTML renderer did not start")
            url = server.stdout.readline().strip()
            origin = urlsplit(url)
            assert origin.scheme == "http" and origin.hostname == "127.0.0.1"
            page = chrome.new_page(service_workers="block")
            page.route(
                "**/*",
                lambda route: (
                    route.continue_()
                    if urlsplit(route.request.url).netloc == origin.netloc
                    else route.abort()
                ),
            )
            page.goto(url)
            yield page, None
            page.close()
        finally:
            server.terminate()


def browser(cli, source, worker_script):
    from playwright.sync_api import expect, sync_playwright
    from test_browser import session

    with sync_playwright() as driver:
        chrome = driver.chromium.launch()
        for renderer in ("Flutter", "HTML"):
            with workflow(cli, source, worker_script) as (root, worker):
                host = (
                    session(
                        chrome, [cli, "web", "--flutter"], root, "live.py", width=900
                    )
                    if renderer == "Flutter"
                    else html(chrome, cli, root)
                )
                with host as (page, _):

                    def observe(text, visible=True, page=page):
                        def check():
                            snapshot = page.locator("body").aria_snapshot()
                            assert (
                                "private" not in snapshot
                                and "Processing a partition" not in snapshot
                            )
                            return (
                                "Workflow activity" in snapshot
                                and (text in snapshot) == visible
                            )

                        wait(check, text)
                        expect(
                            page.get_by_role("heading", name="Workflow activity")
                        ).to_be_visible()

                    exercise(root, worker, observe)
                print(renderer, "browser activity and revocation passed")
        chrome.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cli", type=Path)
    parser.add_argument("source", type=Path, help="Unpacked hug-tasks sdist")
    parser.add_argument("--desktop", action="store_true")
    parser.add_argument(
        "--worker",
        type=Path,
        help="Trusted test worker with the same two progress pauses",
    )
    args = parser.parse_args()
    (desktop if args.desktop else browser)(
        args.cli.absolute(),
        args.source.resolve(),
        (args.worker or args.source / "tests/activity_worker.py").resolve(),
    )
