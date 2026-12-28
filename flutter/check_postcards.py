"""Render the postcard proof with installed Hug on private Linux or Chromium."""

import argparse
import json
import re
import runpy
import shutil
import subprocess
import tempfile
import time
from contextlib import ExitStack
from pathlib import Path

HERE = Path(__file__).resolve().parent
SHOP = HERE.parent / "examples/postcards"
TARGET = "cards.py:proof"
ADD = "Add item to Colors"


def native(hug, root, case, output):
    smoke = runpy.run_path(str(HERE / "native_smoke.py"))
    wait = smoke["wait"]
    with ExitStack() as stack:
        smoke["isolate"](root, stack, width=1100, height=820)
        ui = smoke["controls"]("org.hugapi.hug_flutter")
        with smoke["running"](hug, "ui", TARGET):
            colors = case["inputs"]["colors"]
            for index in range(1, len(colors) + 1):
                ui.tap("button", ADD)
                wait(lambda i=index: ui.find("text", f"Colors {i}"), "New swatch")
            for index, value in enumerate(colors, 1):
                ui.enter(f"Colors {index}", value)
            ui.tap("button", "Proof")

            def result():
                for node in ui.nodes():
                    label = node.get_name() or ""
                    if label.startswith("{") and json.loads(label) == case["expect"]:
                        return True
                return False

            wait(result, "Monochrome proof in the accessibility tree")
            time.sleep(0.5)
            subprocess.run(
                ["spectacle", "-b", "-n", "-f", "-o", output / "native.png"],
                check=True,
                timeout=10,
            )


def web(hug, root, case, output):
    from playwright.sync_api import expect, sync_playwright

    driver = runpy.run_path(str(HERE / "test_browser.py"))
    with (
        sync_playwright() as playwright,
        playwright.chromium.launch() as browser,
        driver["session"](browser, [hug, "web"], root, TARGET, 375) as (page, actions),
    ):
        colors = case["inputs"]["colors"]
        for index in range(1, len(colors) + 1):
            driver["click"](page, ADD)
            expect(page.get_by_role("textbox")).to_have_count(index)
        for index, value in enumerate(colors, 1):
            driver["type_in"](page, re.compile(f"Colors {index}$"), value)
        driver["click"](page, "Proof")
        expected = json.dumps(case["expect"], indent=2)
        group = page.get_by_role("group", name="Colors", exact=True)
        expect(group.get_by_text(expected, exact=True)).to_be_attached()
        page.screenshot(path=output / "web.png")
        if actions != ["open", "proof"]:
            raise AssertionError(f"Unexpected requests: {actions}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--native", action="store_true")
    parser.add_argument("hug", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    hug = args.hug.absolute()
    output = args.output.absolute()
    output.mkdir()
    (case,) = json.loads((SHOP / "cards.proof.hug.json").read_text())["cases"]
    with tempfile.TemporaryDirectory(dir="/tmp") as folder:
        root = Path(folder)
        shutil.copyfile(SHOP / "cards.py", root / "cards.py")
        check = native if args.native else web
        check(hug, root, case, output)
        print(f"{check.__name__} rendered {case['name']}")


if __name__ == "__main__":
    main()
