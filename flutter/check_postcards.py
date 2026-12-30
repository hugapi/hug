"""Render a postcard proof or adjacent quote with installed Hug on private Linux or Chromium."""

import argparse
import io
import json
import os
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
PROOF = "cards.py:proof"
QUOTE = "file.py:quote"
ADD = "Add item to Colors"


def native_proof(ui, wait, case):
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


def native(hug, root, target, case, output):
    smoke = runpy.run_path(str(HERE / "native_smoke.py"))
    wait = smoke["wait"]
    with ExitStack() as stack:
        smoke["isolate"](root, stack, width=1100, height=820)
        ui = smoke["controls"]("org.hugapi.hug_flutter")
        with smoke["running"](hug, "ui", target):
            if target == QUOTE:
                ui.tap("button", "Load example")
                ui.tap("button", "Overseas")
                wait(lambda: ui.value("Weight") == "10", "Loaded weight")
                wait(lambda: ui.find("panel", "No submission yet"), "Draft")
                if ui.find("panel", "45.0"):
                    raise AssertionError("Exposed an answer before submission")
                ui.tap("button", "Quote")
                wait(lambda: ui.find("panel", "45.0"), "Overseas quote")
            else:
                native_proof(ui, wait, case)
            time.sleep(0.5)
            subprocess.run(
                ["spectacle", "-b", "-n", "-f", "-o", output / "native.png"],
                check=True,
                timeout=10,
            )


def web_proof(driver, page, case, output):
    """Enter the strip and correct a rejected swatch using only the keyboard."""
    from playwright.sync_api import expect

    def move(key, count):
        for _ in range(count):
            page.keyboard.press(key)
            driver["frames"](page)

    def field(index):
        return page.get_by_role("textbox", name=re.compile(f"Colors {index}$"))

    def replace(index, text):
        expect(field(index)).to_be_focused()
        driver["frames"](page)
        page.keyboard.press("Control+a")
        page.keyboard.type(text, delay=30)
        expect(field(index)).to_have_value(text)

    def submit():
        # Insert and Remove follow the last editor.
        move("Tab", 3)
        expect(page.get_by_role("button", name="Proof", exact=True)).to_be_focused()
        page.keyboard.press("Enter")

    colors = case["inputs"]["colors"]
    add = page.get_by_role("button", name=ADD, exact=True)
    expect(add).to_be_attached()
    move("Tab", 1)
    for index, value in enumerate(colors, 1):
        if index > 1:
            move("Shift+Tab", 1 + 3 * (index - 2))
        expect(add).to_be_focused()
        page.keyboard.press("Enter")
        replace(index, "x" if index == len(colors) else value)
    submit()
    expect(
        page.get_by_role("group", name=re.compile(f"Check color {len(colors)}[.]"))
    ).to_be_attached()
    expect(field(1)).to_be_focused()
    capture_painted(page, output / "correction.png")
    move("Tab", 3 * (len(colors) - 1))
    replace(len(colors), colors[-1])
    submit()
    expected = json.dumps(case["expect"], indent=2)
    group = page.get_by_role("group", name="Colors", exact=True)
    expect(group.get_by_text(expected, exact=True)).to_be_attached()


def capture_painted(page, path):
    """Wait for paint after accessibility has updated, without another submit."""
    from PIL import Image

    deadline = time.monotonic() + 6
    while True:
        # The semantic tree can arrive before the canvas is composited.
        page.wait_for_timeout(100)
        data = page.screenshot()
        with Image.open(io.BytesIO(data)) as frame:
            gray = frame.convert("L")
            ink = sum(gray.histogram()[:140])
            if ink >= 300 and gray.getextrema()[1] >= 200:
                path.write_bytes(data)
                return
        if time.monotonic() >= deadline:
            path.with_suffix(".failed.png").write_bytes(data)
            raise AssertionError("No legible frame after the result was announced")


def web(hug, root, target, case, output):
    from playwright.sync_api import expect, sync_playwright

    # The Playwright driver can have its own active virtual environment.
    os.environ["HUG_PYTHON"] = str(hug.with_name("python"))
    driver = runpy.run_path(str(HERE / "test_browser.py"))
    with (
        sync_playwright() as playwright,
        playwright.chromium.launch() as browser,
        driver["session"](browser, [hug, "web"], root, target, 375) as (page, actions),
    ):
        if target == QUOTE:
            driver["click"](page, "Load example")
            driver["click"](page, "Overseas")
            expect(page.get_by_role("textbox", name="Weight")).to_have_value("10")
            expect(page.get_by_role("checkbox", name="International")).to_be_checked()
            if actions != ["open"]:
                raise AssertionError(f"Loading a draft made requests: {actions}")
            driver["click"](page, "Quote")
            expect(
                page.locator("flt-semantics").get_by_text("45.0", exact=True)
            ).to_be_attached()
        else:
            web_proof(driver, page, case, output)
        capture_painted(page, output / "web.png")
        if actions != (
            ["open", "quote"] if target == QUOTE else ["open", "proof", "proof"]
        ):
            raise AssertionError(f"Unexpected requests: {actions}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--native", action="store_true")
    parser.add_argument("--quote", action="store_true")
    parser.add_argument("hug", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    hug = args.hug.absolute()
    output = args.output.absolute()
    output.mkdir()
    target = QUOTE if args.quote else PROOF
    filename, name = target.split(":")
    source = SHOP / filename
    fixture = source.with_suffix(f".{name}.hug.json")
    (case,) = json.loads(fixture.read_text())["cases"]
    with tempfile.TemporaryDirectory(dir="/tmp") as folder:
        root = Path(folder)
        shutil.copy(source, root)
        if args.quote:
            shutil.copy(source.with_suffix(".pyi"), root)
        check = native if args.native else web
        check(hug, root, target, case, output)
        print(f"{check.__name__} rendered {target}")


if __name__ == "__main__":
    main()
