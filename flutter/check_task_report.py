"""Run the task report in headless Chromium or isolated KWin."""

import argparse
import os
import shutil
import tempfile
from contextlib import ExitStack
from pathlib import Path

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("mode", choices=("desktop", "web"))
parser.add_argument("cli", type=Path)
args = parser.parse_args()
cli = args.cli.resolve()
result = "done · 100% · 3 rows"
with tempfile.TemporaryDirectory() as temp, ExitStack() as stack:
    folder = Path(temp)
    shutil.copy(
        Path(__file__).resolve().parents[1] / "extensions/tasks/examples/report.py",
        folder / "app.py",
    )
    if args.mode == "desktop":
        from native_smoke import controls, isolate, running, wait

        isolate(folder, stack)
        os.environ.update(TMPDIR=str(folder), HUG_PYTHON=str(cli.with_name("python")))
        ui = controls("org.hugapi.hug_flutter")
        with running(cli, "ui", "--flutter", "report"):
            ui.enter("Rows", "3")
            ui.tap("button", "Report")
            wait(
                lambda: any(result in (n.get_name() or "") for n in ui.nodes()), result
            )
    else:
        from playwright.sync_api import expect, sync_playwright
        from test_browser import click, session, type_in

        with sync_playwright() as driver:
            browser = driver.chromium.launch()
            with session(
                browser, [cli, "web", "--flutter"], folder, "report", width=900
            ) as (page, _):
                type_in(page, "Rows", "3")
                click(page, "Report")
                expect(
                    page.locator("flt-semantics").get_by_text(result)
                ).to_be_visible()
            browser.close()
    print(result, args.mode)
