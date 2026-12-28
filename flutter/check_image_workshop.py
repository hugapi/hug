"""Check actual landscape pixels and the form's text disclosure on Linux or Chromium."""

import argparse
import re
import runpy
import shutil
import subprocess
import tempfile
import time
from contextlib import ExitStack
from pathlib import Path

from PIL import Image

HERE = Path(__file__).resolve().parent
SOURCE = HERE.parent / "examples/image_workshop"
TARGET = "workshop.py:compare"
BUTTON = "Compare versions"
PROOF = "Landscape proof and Python"
RECIPE = "from workshop import landscape"


def native(hug, root, output):
    driver = runpy.run_path(str(HERE / "native_smoke.py"))
    wait = driver["wait"]
    with ExitStack() as stack:
        driver["isolate"](root, stack, width=1366, height=920)
        ui = driver["controls"]("org.hugapi.hug_flutter")
        stack.enter_context(driver["running"](hug, "ui", TARGET))
        ui.tap("button", BUTTON)
        wait(lambda: ui.find("image", "Original"), "Original")
        wait(lambda: ui.find("image", "Square · Preview only"), "Square")
        wait(lambda: ui.find("button", PROOF), "Text result action")
        time.sleep(0.5)
        subprocess.run(
            ["spectacle", "-b", "-n", "-f", "-o", output], check=True, timeout=10
        )
        ui.tap("button", PROOF)
        from gi.repository import Atspi

        wait(
            lambda: any(
                RECIPE in Atspi.Text.get_text(node, 0, -1)
                for node in ui.nodes()
                if node.get_role_name() == "text"
            ),
            RECIPE,
        )


def web(hug, root, output):
    from playwright.sync_api import expect, sync_playwright

    driver = runpy.run_path(str(HERE / "test_browser.py"))
    with (
        sync_playwright() as playwright,
        playwright.chromium.launch() as browser,
        driver["session"](browser, [hug, "web"], root, TARGET, 375) as (page, actions),
    ):
        driver["click"](page, BUTTON)
        for label in ("Original", "Square · Preview only"):
            expect(page.get_by_role("img", name=label)).to_be_attached()
        page.wait_for_timeout(500)
        page.screenshot(path=output)
        driver["click"](page, PROOF)
        expect(page.get_by_role("group", name=re.compile(RECIPE))).to_be_attached()
        if actions != ["open", "compare"]:
            raise AssertionError(actions)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--native", action="store_true")
    parser.add_argument("hug", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    check = native if args.native else web
    output = args.output.absolute()
    output.mkdir()
    screenshot = output / f"{check.__name__}.png"
    with tempfile.TemporaryDirectory(dir="/tmp") as folder:
        root = Path(folder)
        for path in SOURCE.glob("workshop.*"):
            shutil.copyfile(path, root / path.name)
        check(args.hug.absolute(), root, screenshot)
        if (root / "landscape.png").exists():
            raise AssertionError("Preview wrote a file")
    # Substantial areas of orange sky and navy foreground, plus their gray
    # equivalents. A caption, placeholder or one missing image cannot pass.
    with Image.open(screenshot) as image:
        counts = {color: n for n, color in image.convert("RGB").getcolors(65536)}
    for color in ((248, 198, 121), (37, 52, 73), (204, 204, 204), (50, 50, 50)):
        if counts.get(color, 0) < 1000:
            raise AssertionError(f"Missing landscape pixels {color}")
    print(f"{check.__name__} rendered both images and disclosed Python without export")


if __name__ == "__main__":
    main()
