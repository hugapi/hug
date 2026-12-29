"""Run with system Python for AT-SPI or Playwright Python for Chromium."""

import argparse
import json
import os
import shutil
import tempfile
from contextlib import ExitStack
from pathlib import Path

EXAMPLE = Path(__file__).resolve().parents[1] / "examples/managed_effects"


def denied(folder):
    path = folder / "audit.jsonl"
    if not path.exists():
        return False
    return any(
        json.loads(line)["status"] == "denied"
        for line in path.read_text().splitlines()
        if line.endswith("}")
    )


def desktop(cli, folder, stack):
    from native_smoke import controls, isolate, running, wait

    isolate(folder, stack)
    os.environ.update(TMPDIR=str(folder), HUG_PYTHON=str(cli.with_name("python")))
    ui = controls("org.hugapi.hug_flutter")
    with running(cli, "ui", "--flutter", "checkout"):
        ui.enter("Cents", "501")
        ui.tap("button", "Checkout")
        wait(lambda: denied(folder), "deny excessive amount")
        ui.enter("Cents", "125")
        assert not Path("demo.sqlite3").exists()
        ui.tap("button", "Checkout")
        wait(
            lambda: any("Receipt demo-1" in (n.get_name() or "") for n in ui.nodes()),
            "checkout receipt",
        )


def web(cli, folder):
    from playwright.sync_api import expect, sync_playwright
    from test_browser import click, session, type_in

    with sync_playwright() as driver:
        browser = driver.chromium.launch(executable_path=os.environ.get("CHROMIUM"))
        with session(
            browser, [cli, "web", "--flutter"], folder, "checkout", width=900
        ) as (page, _):
            type_in(page, "Cents", "501")
            with page.expect_response(lambda r: r.request.method == "POST"):
                click(page, "Checkout")
            assert denied(folder)
            expect(
                page.locator("flt-semantics").get_by_text(
                    "Permission denied.", exact=False
                )
            ).to_be_visible()
            type_in(page, "Cents", "125")
            assert not (folder / "demo.sqlite3").exists()
            click(page, "Checkout")
            expect(
                page.locator("flt-semantics").get_by_text(
                    "Receipt demo-1 for 125 cents"
                )
            ).to_be_visible()
        browser.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("mode", choices=("desktop", "web"))
    parser.add_argument("cli", type=Path)
    args = parser.parse_args()
    cli = args.cli.absolute()
    with tempfile.TemporaryDirectory() as temp, ExitStack() as stack:
        folder = Path(temp)
        shutil.copytree(EXAMPLE, folder, dirs_exist_ok=True)
        if args.mode == "desktop":
            desktop(cli, folder, stack)
        else:
            web(cli, folder)
        print("Checkout receipt verified", args.mode)
