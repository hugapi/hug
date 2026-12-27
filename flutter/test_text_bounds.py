"""A single manual input's accessible hit target must never include Submit.

Use an installed app-only launcher with Chromium. This disposable module has
no target-specific settings or hidden controls.
"""

import argparse
import runpy
import tempfile
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

helpers = runpy.run_path(str(Path(__file__).with_name("test_browser.py")))
session, frames = helpers["session"], helpers["frames"]

SOURCE = """from pathlib import Path


def stamp(phrase: str) -> str:
    with Path("calls").open("a") as log:
        print(phrase, file=log)
    return phrase.upper()


def total(first: int, second: int) -> int:
    return first + second
"""


def center(field):
    return field.evaluate(
        """element => {
          const box = element.getBoundingClientRect();
          const hit = document.elementFromPoint(
            box.left + box.width / 2, box.top + box.height / 2
          );
          return element.contains(hit);
        }"""
    )


def exercise(browser, launcher, root, target):
    (root / "file.py").write_text(SOURCE, encoding="utf-8")
    calls = root / "calls"
    with session(browser, [launcher, "hug", "web"], root, target, 1040) as (
        page,
        actions,
    ):
        field = page.get_by_role("textbox", name="Phrase (required)", exact=True)
        submit = page.get_by_role("button", name="Stamp", exact=True)
        expect(submit).to_be_enabled()
        expect(field).to_be_enabled()
        frames(page)
        before = field.bounding_box(), submit.bounding_box()
        field.click()
        expect(field).to_be_focused()
        frames(page)
        page.keyboard.type("Make cards", delay=35)
        expect(field).to_have_value("Make cards")
        assert actions == ["open"] and not calls.exists()
        submit.click()
        result = page.locator("flt-semantics").get_by_text("MAKE CARDS", exact=True)
        expect(result).to_be_attached()
        for width in (1040, 390, 600):
            page.set_viewport_size({"width": width, "height": 812})
            frames(page)
            text, button = field.bounding_box(), submit.bounding_box()
            hit = center(field)
            print(target, width, text, button, "center hits input", hit, flush=True)
            assert hit and text["y"] + text["height"] <= button["y"]
            field.click()
            expect(field).to_be_focused()
            expect(field).to_have_value("Make cards")
            expect(result).to_be_attached()
        text, button = before
        assert text["y"] + text["height"] <= button["y"]
        assert actions == ["open", "stamp"]
        assert calls.read_text().splitlines() == ["Make cards"]


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--launcher", type=Path, required=True)
    args = parser.parse_args()
    with sync_playwright() as driver, driver.chromium.launch() as browser:
        for target in ("file.py", "file.py:stamp"):
            with tempfile.TemporaryDirectory() as scratch:
                exercise(browser, args.launcher.resolve(), Path(scratch), target)
    print(
        "Verified single-input bounds, pointer focus and one deliberate submission per application."
    )
