"""Check exact arithmetic in one installed Flutter client on an isolated display."""

import argparse
import os
import shutil
import tempfile
from contextlib import ExitStack
from pathlib import Path

EXAMPLES = Path(__file__).resolve().parents[1] / "examples/fidelity"
AMOUNT = "12345678901234567890.01"
TOTAL = "12345678901234567890.03"


def desktop(hug, root, stack):
    from native_smoke import controls, isolate, running, wait

    isolate(root, stack)
    os.environ["HUG_PYTHON"] = str(hug.with_name("python"))
    nodes, _, tap, _, _, enter = controls("org.hugapi.hug_flutter")
    with running(hug, "ui", "--flutter", "amount.py:total"):
        enter("Amount", AMOUNT)
        tap("button", "Total")
        wait(lambda: any(TOTAL in (n.get_name() or "") for n in nodes()), TOTAL)


def web(hug, root):
    from playwright.sync_api import expect, sync_playwright
    from test_browser import click, session, type_in

    command = [hug, "web", "--flutter"]
    with sync_playwright() as driver, driver.chromium.launch() as browser:
        with session(browser, command, root, "amount.py:total", 1024) as (
            page,
            actions,
        ):
            type_in(page, "Amount", AMOUNT)
            click(page, "Total")
            expect(page.get_by_text(TOTAL, exact=True)).to_be_attached(timeout=12000)
            if actions != ["open", "total"]:
                raise AssertionError("Unexpected web submission count.")
        with session(browser, command, root, "arithmetic.py:calculate", 1024) as (
            page,
            actions,
        ):
            click(page, "Load example")
            click(page, "Tenths")
            click(page, "Calculate")
            expect(page.get_by_text("0.3", exact=True)).to_be_attached()
            click(page, "Load example")
            click(page, "Zero")
            if page.get_by_role("button", name="Replace draft").count():
                click(page, "Replace draft")
            click(page, "Calculate")
            expect(
                page.get_by_text("Choose a nonzero divisor.", exact=True).first
            ).to_be_attached()
            if actions != ["open", "calculate", "calculate"]:
                raise AssertionError("Example loading must never submit.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("client", choices=("desktop", "web"))
    parser.add_argument("hug", type=Path)
    options = parser.parse_args()
    executable = options.hug.absolute()
    with tempfile.TemporaryDirectory() as directory, ExitStack() as resources:
        work = Path(directory)
        for filename in ("amount.py", "arithmetic.py"):
            shutil.copy(EXAMPLES / filename, work)
        if options.client == "desktop":
            desktop(executable, work, resources)
        else:
            web(executable, work)
    print(f"Verified exact Decimal display in Flutter {options.client}.")
