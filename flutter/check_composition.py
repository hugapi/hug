"""Exercise a composed form in headless Chromium or a private KWin session."""

import argparse
import os
import tempfile
from contextlib import ExitStack
from pathlib import Path

EXAMPLE = Path(__file__).resolve().parents[1] / "examples/composition/articles.py"
RESULT = "Comments for article 42"


def desktop(cli, folder, stack, target):
    from native_smoke import controls, isolate, running, wait

    isolate(folder, stack)
    os.environ.update(TMPDIR=str(folder), HUG_PYTHON=str(cli.with_name("python")))
    ui = controls("org.hugapi.hug_flutter")
    with running(cli, "ui", "--flutter", target):
        ui.enter("Article Id", "42")
        ui.tap("button", "Comments")
        wait(lambda: any(RESULT in (n.get_name() or "") for n in ui.nodes()), RESULT)


def web(cli, folder, target):
    from playwright.sync_api import expect, sync_playwright
    from test_browser import click, session, type_in

    with sync_playwright() as driver:
        browser = driver.chromium.launch(executable_path=os.environ.get("CHROMIUM"))
        with session(browser, [cli, "web", "--flutter"], folder, target, width=900) as (
            page,
            _,
        ):
            type_in(page, "Article Id", "42")
            click(page, "Comments")
            expect(page.locator("flt-semantics").get_by_text(RESULT)).to_be_visible()
        browser.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("mode", choices=("desktop", "web"))
    parser.add_argument("cli", type=Path)
    parser.add_argument("--registered", action="store_true")
    args = parser.parse_args()
    cli = args.cli.absolute()
    with tempfile.TemporaryDirectory() as temp, ExitStack() as stack:
        folder = Path(temp)
        source = EXAMPLE.read_text()
        target = "comments"
        if args.registered:
            target = "app.py"
            source = source.replace(
                "@hug.managed()", "@hug.ui()\n@hug.web()\n@hug.managed()"
            )
        (folder / "app.py").write_text(source)
        if args.mode == "desktop":
            desktop(cli, folder, stack, target)
        else:
            web(cli, folder, target)
        print(RESULT, args.mode, target)
