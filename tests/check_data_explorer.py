"""Check real rendered rows, ordering and exclusive export on disposable sales."""

import argparse
import os
import re
import runpy
import shutil
import subprocess
import tempfile
import time
from contextlib import ExitStack
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "examples/data_explorer"
TARGET = "explorer.py:report"
SAVE = "Save selection.csv beside the app"
BUTTON = "Build report"
TOTAL = "3 lines · $388 sales"
COLUMNS = ["studio", "item", "sales"]
ROWS = [["Linden", "Mug", "96"], ["Linden", "Bowl", "138"], ["Cedar", "Mug", "154"]]


def native(hug, root, output):
    driver = runpy.run_path(str(ROOT / "flutter/native_smoke.py"))
    wait = driver["wait"]
    with ExitStack() as stack:
        driver["isolate"](root, stack, width=1366, height=920)
        ui = driver["controls"]("org.hugapi.hug_flutter")
        stack.enter_context(driver["running"](hug, "ui", TARGET))
        ui.tap("button", "Load example")
        ui.tap("button", "Market")
        wait(lambda: ui.value("Minimum units sold") == "6", "Market draft")
        ui.tap("check box", "Reverse order")
        ui.tap("button", BUTTON)
        wait(lambda: ui.find("panel", TOTAL), "Market summary")
        expected = [
            f"{key}, {cell}"
            for row in ROWS
            for key, cell in zip(COLUMNS, row, strict=True)
        ]

        def cells():
            return [
                node.get_name()
                for node in ui.nodes()
                if node.get_name().startswith(("studio, ", "item, ", "sales, "))
            ]

        wait(lambda: cells() == expected, "Reversed market cells")
        time.sleep(0.5)
        subprocess.run(
            ["spectacle", "-b", "-n", "-f", "-o", output / "native.png"],
            check=True,
            timeout=10,
        )
        if (root / "selection.csv").exists():
            raise AssertionError("Preview wrote a file")
        ui.tap("check box", SAVE)
        ui.tap("button", BUTTON)
        wait(lambda: ui.find("panel", "Saved selection.csv"), "Export")
        ui.tap("button", BUTTON)
        wait(lambda: ui.find("check box", "Move selection.csv"), "Overwrite refusal")


def web(hug, root, output):
    from playwright.sync_api import expect, sync_playwright

    driver = runpy.run_path(str(ROOT / "flutter/test_browser.py"))
    with sync_playwright() as playwright, playwright.chromium.launch() as browser:
        os.environ.update(HOME=str(root), HUG_PYTHON=str(hug.with_name("python")))
        with driver["session"](browser, [hug, "web"], root, TARGET, 1100) as (
            page,
            actions,
        ):
            driver["click"](page, "Load example")
            driver["click"](page, "Market")
            expect(page.get_by_role("button", name="Columns Revenue")).to_be_attached()
            minimum = page.get_by_role("textbox", name="Minimum units sold")
            minimum.dispatch_event("click")
            expect(minimum).to_have_value("6")
            page.get_by_role("checkbox", name="Reverse order").dispatch_event("click")
            driver["click"](page, BUTTON)
            expect(
                page.get_by_role("group", name=re.compile(re.escape(TOTAL)))
            ).to_be_attached()
            rows = page.get_by_role("table").get_by_role("row")
            expect(rows).to_have_count(4)
            expect(rows.nth(0)).to_have_accessible_name(" ".join(COLUMNS))
            for i, row in enumerate(ROWS, 1):
                label = " ".join(
                    f"{key}, {value}" for key, value in zip(COLUMNS, row, strict=True)
                )
                expect(rows.nth(i)).to_have_accessible_name(label)
            if (root / "selection.csv").exists():
                raise AssertionError("Preview wrote a file")
            page.wait_for_timeout(500)
            page.screenshot(path=output / "web.png")
            page.get_by_role("checkbox", name=SAVE).dispatch_event("click")
            driver["click"](page, BUTTON)
            expect(
                page.get_by_role("group", name=re.compile("Saved selection.csv"))
            ).to_be_attached()
            driver["click"](page, BUTTON)
            expect(
                page.get_by_role("checkbox", name=re.compile("Move selection.csv"))
            ).to_be_attached()
            if actions != ["open", "report", "report", "report"]:
                raise AssertionError(actions)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--native", action="store_true")
    parser.add_argument("hug", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    output = args.output.absolute()
    output.mkdir()
    check = native if args.native else web
    with tempfile.TemporaryDirectory(dir="/tmp") as folder:
        root = Path(folder)
        for name in (
            "explorer.py",
            "explorer.hug.toml",
            "explorer.report.examples.json",
            "sales.csv",
        ):
            shutil.copyfile(SOURCE / name, root / name)
        check(args.hug.absolute(), root, output)
        expected = [",".join(row) for row in [COLUMNS, *ROWS]]
        if (root / "selection.csv").read_text().splitlines() != expected:
            raise AssertionError("CSV does not match the rendered rows")
    print(
        f"{check.__name__} rendered three reversed rows, exported once and refused overwrite"
    )


if __name__ == "__main__":
    main()
